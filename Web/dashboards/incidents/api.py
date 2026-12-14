"""JSON endpoints for the dispatch board (called by static/dashboards/js/app.js).

    assign_teams         POST /api/incidents/<id>/teams/                  officer saves the team list
    acknowledge_update   POST /api/incident-updates/<id>/acknowledge/     "I read it" without reloading
    update_feed          GET  /dispatch/stations/<id>/updates/            polled message feed
    post_update          POST /api/incidents/<id>/updates/                {"message": "..."} (mobile app)
    close                POST /api/incidents/<id>/close/                  {"outcome": "contained", "summary": "..."}
"""
from django.core.exceptions import PermissionDenied
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from ..core.access import api_post, can_access_incident, is_station_member, role_required
from ..core.http import form_error_text, json_body, json_error
from ..core.roles import Role
from ..models import Incident, IncidentUpdate
from . import actions, queries
from .forms import IncidentCloseoutForm, IncidentUpdateForm

# Upper limit on teams in one request, to keep the request small.
MAX_TEAMS_PER_REQUEST = 30


@api_post(Role.STATION_OFFICER)
def assign_teams(request, incident_id):
    team_ids = json_body(request).get("team_ids")
    if (
        not isinstance(team_ids, list) or len(team_ids) > MAX_TEAMS_PER_REQUEST
        or any(type(value) is not int or value <= 0 for value in team_ids)
    ):
        return json_error("team_ids must be a list of positive integer IDs.")
    incident = get_object_or_404(Incident, pk=incident_id)
    if not can_access_incident(request.user, incident, officer_only=True):
        raise PermissionDenied
    teams = actions.assign_teams(incident.pk, team_ids, request.user)
    return JsonResponse({"team_ids": [team.pk for team in teams], "message": "Team assignments saved."})


@api_post(Role.STATION_OFFICER, Role.FIREFIGHTER)
def acknowledge_update(request, update_id):
    """Acknowledge an update without leaving the live dispatch board."""
    update = get_object_or_404(
        IncidentUpdate.objects.select_related("incident", "incident__site", "incident__alert"), pk=update_id,
    )
    if not can_access_incident(request.user, update.incident):
        raise PermissionDenied  # another station's update: 403 (a missing one is 404)
    created = actions.acknowledge_update(update, request.user)
    return JsonResponse({"acknowledged": True, "created": created})


@role_required(Role.STATION_OFFICER, Role.FIREFIGHTER)
@require_http_methods(["GET"])
def update_feed(request, station_id):
    """Poll the active incident message feed for a station the user belongs to."""
    if not is_station_member(request.user, station_id):
        raise Http404("Station not found")
    incidents = queries.update_feed(station_id, request.user)
    for incident in incidents:
        for update in incident["updates"]:
            update["ack_form_url"] = reverse("dashboards:acknowledge_incident_update", args=[update["id"]])
            update["ack_api_url"] = reverse("dashboards:api_acknowledge_incident_update", args=[update["id"]])
    return JsonResponse({
        "incidents": incidents,
        "active_incident_ids": [item["incident_id"] for item in incidents],
    })


@api_post(Role.STATION_OFFICER, Role.FIREFIGHTER)
def post_update(request, incident_id):
    """Add a message to an active incident at the user's station (same rules as the dispatch page)."""
    incident = get_object_or_404(Incident, pk=incident_id)
    if not can_access_incident(request.user, incident):
        raise Http404("Incident not found")
    form = IncidentUpdateForm(json_body(request))
    if not form.is_valid():
        return json_error("Please enter an incident update of 1,000 characters or fewer.")
    update = actions.post_update(incident, request.user, form.cleaned_data["message"])
    return JsonResponse({"id": update.pk, "message": "Incident update posted."})


@api_post(Role.STATION_OFFICER)
def close(request, incident_id):
    """Close an incident. The app sends only the outcome, so a short summary is filled in."""
    incident = get_object_or_404(Incident, pk=incident_id)
    if not can_access_incident(request.user, incident, officer_only=True):
        raise Http404("Incident not found")
    body = json_body(request)
    outcome = body.get("outcome")
    if not body.get("summary") and isinstance(outcome, str) and outcome in Incident.Outcome.values:
        body["summary"] = f"Closed from the mobile app: {Incident.Outcome(outcome).label}."
    form = IncidentCloseoutForm(body)
    if not form.is_valid():
        return json_error(form_error_text(form))
    actions.close_incident(incident.pk, actor=request.user, **form.cleaned_data)
    return JsonResponse({"id": incident.pk, "status": "closed", "message": f"Incident #{incident.pk} closed."})
