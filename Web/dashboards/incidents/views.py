"""Fire station pages (station officers and firefighters).

    dispatch                      /dispatch/                               the live dispatch board
    incident_log                  /dispatch/log/                           past incidents + analytics
    post_incident_update          /dispatch/incidents/<id>/updates/        form post: add a message
    acknowledge_incident_update   /dispatch/updates/<id>/acknowledge/      form post: "I read it"
    close_incident_view           /dispatch/incidents/<id>/close/          form post: close + outcome

Flow: role check -> station check (core/access.py) -> incidents/actions.py or queries.py.
"""
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from ..accounts.forms import AddFirefighterForm
from ..core.access import can_access_incident, is_station_member, role_required, user_station
from ..core.http import first_error
from ..core.roles import Role
from ..models import Incident, IncidentUpdate
from . import actions, queries
from .forms import IncidentCloseoutForm, IncidentUpdateForm


@role_required(Role.STATION_OFFICER, Role.FIREFIGHTER)
def dispatch(request):
    station = user_station(request.user)
    is_officer = is_station_member(request.user, station.pk, officer_only=True)
    return render(request, "dashboards/dispatch.html", {
        "active": "dispatch",
        "station": queries.station_summary(station),
        "incidents": queries.active_incidents(station.pk, request.user),
        "teams": queries.station_teams(station.pk),
        "activity": queries.recent_activity(station.pk),
        # Only the station's officer assigns teams and adds firefighter accounts.
        "can_assign": is_officer,
        "can_add_firefighters": is_officer,
        "firefighter_form": AddFirefighterForm() if is_officer else None,
        "can_communicate": is_station_member(request.user, station.pk),
        "incident_outcomes": Incident.Outcome.choices,
    })


@role_required(Role.STATION_OFFICER, Role.FIREFIGHTER)
def incident_log(request):
    station = user_station(request.user)
    search = request.GET.get("q", "").strip()[:120]
    return render(request, "dashboards/incident_log.html", {
        "active": "incident_log",
        "station": queries.station_summary(station),
        "log": queries.incident_log(station.pk, search=search),
        "stats": queries.station_analytics(station.pk),
        "search": search,
    })


@role_required(Role.STATION_OFFICER, Role.FIREFIGHTER)
@require_POST
def post_incident_update(request, incident_id):
    """Add a timestamped message to an active incident at the user's station."""
    incident = get_object_or_404(Incident, pk=incident_id)
    if not can_access_incident(request.user, incident):
        raise Http404("Incident not found")
    form = IncidentUpdateForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Please enter an incident update of 1,000 characters or fewer.")
        return redirect("dashboards:dispatch")
    try:
        actions.post_update(incident, request.user, form.cleaned_data["message"])
    except ValidationError as exc:
        messages.error(request, first_error(exc))
        return redirect("dashboards:dispatch")
    messages.success(request, "Incident update posted.")
    return redirect("dashboards:dispatch")


def get_visible_update_or_404(user, update_id):
    """Load an incident update the user's station may see; others get 404."""
    update = get_object_or_404(
        IncidentUpdate.objects.select_related("incident", "incident__site", "incident__alert"), pk=update_id,
    )
    if not can_access_incident(user, update.incident):
        raise Http404("Update not found")
    return update


@role_required(Role.STATION_OFFICER, Role.FIREFIGHTER)
@require_POST
def acknowledge_incident_update(request, update_id):
    """Record a read receipt (no-JavaScript fallback of the API version)."""
    actions.acknowledge_update(get_visible_update_or_404(request.user, update_id), request.user)
    return redirect("dashboards:dispatch")


@role_required(Role.STATION_OFFICER)
@require_POST
def close_incident_view(request, incident_id):
    """Collect a closeout summary and release the response teams at this station."""
    incident = get_object_or_404(Incident, pk=incident_id)
    if not can_access_incident(request.user, incident, officer_only=True):
        raise Http404("Incident not found")
    form = IncidentCloseoutForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Complete the closeout outcome and summary before closing the incident.")
        return redirect("dashboards:dispatch")
    try:
        actions.close_incident(incident.pk, actor=request.user, **form.cleaned_data)
    except ValidationError as exc:
        messages.error(request, first_error(exc))
        return redirect("dashboards:dispatch")
    messages.success(request, f"Incident #{incident.pk} closed and added to the review log.")
    return redirect("dashboards:incident_log")
