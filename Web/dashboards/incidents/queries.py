"""Read incidents for the dispatch board, incident log and analytics. Never changes data.

Callers pass a station the user belongs to (see core/access.user_station).
"""
from datetime import timedelta
from statistics import median

from django.db.models import Count, Prefetch, Q
from django.utils import timezone

from ..core import audit
from ..core.display import add_bar_widths, display_name
from ..core.geo import distance_km
from ..models import AuditEvent, Hazard, Incident, IncidentUpdate, ResponseTeam
from ..sites.queries import floor_plan_url

SEVERITY_ORDER = {"High": 0, "Medium": 1, "Low": 2}
# How many recent messages each incident shows.
RECENT_UPDATES = 5


def station_summary(station):
    """The station fields the dispatch page and its script need."""
    return {"id": station.pk, "name": station.name, "code": station.code, "lat": station.lat, "lng": station.lng}


def _update_row(update, user, *, iso_time):
    acknowledgements = list(update.acknowledgements.all())
    created = timezone.localtime(update.created_at)
    return {
        "id": update.pk,
        "author": display_name(update.author),
        "message": update.message,
        "created_at": created.isoformat() if iso_time else created,
        "acknowledged": any(ack.user_id == getattr(user, "pk", None) for ack in acknowledgements),
        "ack_count": len(acknowledgements),
    }


def active_incidents(station_id, user):
    """Active incidents at a station for the dispatch board, most urgent and closest first."""
    now = timezone.now()
    query = (
        Incident.objects.filter(status=Incident.Status.ACTIVE, station_id=station_id)
        .select_related("site", "station")
        .prefetch_related("hazards", "teams", "updates__author", "updates__acknowledgements")
    )
    result = []
    for incident in query:
        hazards = [
            {"material": h.material, "hazard_class": h.hazard_class, "quantity": h.quantity, "zone": h.zone_name}
            for h in incident.hazards.all()
        ]
        result.append({
            "id": incident.pk,
            "site": incident.site_name,
            "address": incident.site.address if incident.site_id else "",
            "type": incident.incident_type,
            "zone": incident.zone_name,
            "lat": incident.lat,
            "lng": incident.lng,
            "severity": incident.severity,
            "spreading": incident.spreading,
            "minutes_since": max(0, int((now - incident.created_at).total_seconds() // 60)),
            "source": incident.source,
            "hazards": hazards,
            "badges": sorted({h["hazard_class"] for h in hazards}),
            "teams": [team.name for team in incident.teams.all()],
            "updates": [
                _update_row(update, user, iso_time=False)
                for update in list(incident.updates.all())[:RECENT_UPDATES]
            ],
            "created_at": timezone.localtime(incident.created_at),
            "exits": incident.exits,
            "floor_plan_url": floor_plan_url(incident.site) if incident.site_id else "",
            "floor_plan_is_pdf": bool(incident.site_id and incident.site.floor_plan
                                      and incident.site.floor_plan.name.lower().endswith(".pdf")),
            "distance_km": distance_km(incident.station.lat, incident.station.lng, incident.lat, incident.lng),
        })
    return sorted(result, key=lambda item: (SEVERITY_ORDER[item["severity"]], item["distance_km"]))


def update_feed(station_id, user):
    """Latest messages and read receipts for every active incident at a station (polled as JSON)."""
    recent = IncidentUpdate.objects.select_related("author").prefetch_related("acknowledgements")
    incidents = Incident.objects.filter(
        station_id=station_id, status=Incident.Status.ACTIVE,
    ).prefetch_related(Prefetch("updates", queryset=recent, to_attr="recent_updates"))
    return [
        {
            "incident_id": incident.pk,
            "updates": [_update_row(update, user, iso_time=True) for update in incident.recent_updates[:RECENT_UPDATES]],
        }
        for incident in incidents
    ]


def station_teams(station_id):
    """Every team at a station and whether it is free."""
    return [
        {"id": team.pk, "name": team.name, "members": team.members, "incident": team.incident_id,
         "status": "Assigned" if team.incident_id else "Available"}
        for team in ResponseTeam.objects.filter(station_id=station_id).order_by("name")
    ]


def incident_log(station_id, search=""):
    """Every incident at a station (newest first) with its timeline, for the incident log."""
    query = Incident.objects.filter(station_id=station_id).select_related("closed_by").prefetch_related(
        Prefetch("audit_events", queryset=AuditEvent.objects.order_by("created_at")), "teams",
    )
    if search:
        query = query.filter(
            Q(site_name__icontains=search)
            | Q(zone_name__icontains=search)
            | Q(incident_type__icontains=search)
            | Q(source__icontains=search)
            | Q(closeout_outcome__icontains=search)
            | Q(closeout_summary__icontains=search)
            | Q(after_action_notes__icontains=search)
        )
    result = []
    for incident in query.order_by("-created_at"):
        events = list(incident.audit_events.all())
        timeline = [
            (
                timezone.localtime(event.created_at).strftime("%H:%M:%S"),
                audit.label_for(event),
                audit.description_for(event, default=event.to_status or event.from_status),
            )
            for event in events
        ]
        close_event = next((event for event in reversed(events) if event.action == "incident_closed"), None)
        team_names = [team.name for team in incident.teams.all()]
        if not team_names and close_event:
            team_names = close_event.details.get("teams", [])
        duration_end = incident.closed_at or timezone.now()
        result.append({
            "id": incident.pk,
            "site": incident.site_name,
            "zone": incident.zone_name,
            "status": incident.get_status_display(),
            "severity": incident.severity,
            "teams": ", ".join(team_names),
            "timeline": timeline,
            "outcome": incident.get_closeout_outcome_display() if incident.closeout_outcome else "",
            "summary": incident.closeout_summary,
            "after_action_notes": incident.after_action_notes,
            "closed_by": display_name(incident.closed_by),
            "elapsed_minutes": max(0, int((duration_end - incident.created_at).total_seconds())) // 60,
        })
    return result


def recent_activity(station_id, limit=8):
    """The latest audit events of a station's incidents, for the dispatch sidebar."""
    events = (
        AuditEvent.objects.filter(incident__station_id=station_id)
        .order_by("-created_at")[:limit]
    )
    return [
        {
            "time": timezone.localtime(event.created_at).strftime("%H:%M"),
            "text": audit.description_for(event) or audit.label_for(event),
        }
        for event in events
    ]


def station_analytics(station_id):
    """Figures for the last 30 days shown above the incident log."""
    cutoff = timezone.now() - timedelta(days=30)
    incidents = list(
        Incident.objects.filter(created_at__gte=cutoff, station_id=station_id)
        .select_related("alert").annotate(hazard_count=Count("hazards"))
    )
    total = len(incidents)
    incident_ids = [incident.pk for incident in incidents]

    by_hazard = [
        {"label": row["hazard_class__name"], "value": row["value"]}
        for row in Hazard.objects.filter(site__incidents__in=incident_ids)
        .values("hazard_class__name").annotate(value=Count("id", distinct=True)).order_by("-value")
    ]
    by_hour = []
    for lower in range(0, 24, 6):
        upper = lower + 6
        count = sum(1 for incident in incidents if lower <= timezone.localtime(incident.created_at).hour < upper)
        by_hour.append({"label": f"{lower:02d}–{upper:02d}", "value": count})

    dispatch_times = [
        (incident.created_at - incident.alert.detected_at).total_seconds()
        for incident in incidents if incident.alert_id
    ]
    created_at = {incident.pk: incident.created_at for incident in incidents}
    first_assignment = {}
    for event in AuditEvent.objects.filter(incident_id__in=incident_ids, action="team_assigned").order_by("created_at"):
        if event.incident_id not in first_assignment:
            first_assignment[event.incident_id] = max(0, (event.created_at - created_at[event.incident_id]).total_seconds())

    with_hazards = sum(1 for incident in incidents if incident.hazard_count)
    return {
        "escalations": total,
        "median_to_dispatch": f"{int(median(dispatch_times)) if dispatch_times else 0} s",
        "median_assign": f"{int(median(first_assignment.values()))} s" if first_assignment else "—",
        # Share of incidents that arrived with a hazardous-materials briefing.
        "with_hazard_profile": f"{round(with_hazards * 100 / total) if total else 0}%",
        "by_hazard": add_bar_widths(by_hazard),
        "by_hour": add_bar_widths(by_hour),
    }
