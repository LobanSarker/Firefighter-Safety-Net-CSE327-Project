"""Changes to incidents. Each public function is one transaction and writes the audit log.

    open_incident_for_alert   called by alerts/ when an alert is escalated
    assign_teams              station officer picks the teams for an incident
    post_update               officer/firefighter posts a message on an incident
    acknowledge_update        a responder confirms they read a message
    close_incident            officer records the outcome and releases the teams
"""
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from ..core import audit
from ..core.display import display_name
from ..core.geo import nearest_station
from ..models import (
    Alert,
    FireStation,
    Incident,
    IncidentHazard,
    IncidentUpdate,
    IncidentUpdateAcknowledgement,
    ResponseTeam,
    Site,
)
from ..sites.actions import refresh_site_status


def open_incident_for_alert(alert, source):
    """Open the incident for an escalated alert, or return the one it already has.

    The incident goes to the fire station nearest the site, and keeps a snapshot of the
    site's hazardous materials so later edits cannot change what responders were told.
    Must run inside the caller's transaction (alerts/actions.py or alerts/deadlines.py).
    """
    existing = Incident.objects.filter(alert=alert).first()
    if existing:
        return existing

    site = alert.site
    if site:
        station = nearest_station(site.lat, site.lng)
    else:
        station = FireStation.objects.order_by("id").first()
    if station is None:
        raise ValidationError("No fire station is configured for dispatch.")

    incident = Incident.objects.create(
        alert=alert,
        site=site,
        station=station,
        site_name=alert.site_name,
        incident_type=site.site_type if site else "Unregistered premises",
        zone_name=alert.zone_name,
        lat=site.lat if site else station.lat,
        lng=site.lng if site else station.lng,
        severity=alert.severity,
        spreading=alert.spreading,
        source=source,
        exits="",
    )
    if site:
        IncidentHazard.objects.bulk_create([
            IncidentHazard(
                incident=incident,
                material=hazard.material,
                hazard_class=hazard.hazard_class.name,
                quantity=hazard.quantity,
                zone_name=hazard.zone.name if hazard.zone_id else alert.zone_name,
            )
            for hazard in site.hazards.select_related("zone", "hazard_class").all()
        ])
        site.status = Site.Status.ESCALATED
        site.save(update_fields=["status", "updated_at"])
    return incident


@transaction.atomic
def assign_teams(incident_id, team_ids, actor):
    """Make `team_ids` exactly the teams on this incident, releasing or moving others.

    Every selected team must belong to the incident's station. Incident and team rows
    are locked so two officers saving at once cannot double-book a team.
    """
    incident = Incident.objects.select_for_update().get(pk=incident_id)
    if incident.status != Incident.Status.ACTIVE:
        raise ValidationError("Teams can only be assigned to an active incident.")

    selected_ids = set(team_ids)
    selected = list(ResponseTeam.objects.select_for_update().filter(station=incident.station, pk__in=selected_ids))
    if {team.pk for team in selected} != selected_ids:
        raise PermissionDenied("One or more selected teams are outside your station.")

    currently_here = list(ResponseTeam.objects.select_for_update().filter(incident=incident))
    affected = {team.pk: team for team in currently_here + selected}
    for team in affected.values():
        previous_incident_id = team.incident_id
        should_be_here = team.pk in selected_ids
        if should_be_here and team.incident_id != incident.pk:
            team.incident = incident
            team.save(update_fields=["incident"])
            audit.record(
                "team_assigned", actor=actor, site=incident.site, incident=incident,
                label="Team assigned", description=f"{team.name} assigned to {incident.site_name}.",
                details={"team": team.name, "from_incident": previous_incident_id},
            )
        elif not should_be_here and team.incident_id == incident.pk:
            team.incident = None
            team.save(update_fields=["incident"])
            audit.record(
                "team_released", actor=actor, site=incident.site, incident=incident,
                label="Team released", description=f"{team.name} released from {incident.site_name}.",
                details={"team": team.name},
            )
    return list(ResponseTeam.objects.filter(incident=incident).order_by("name"))


@transaction.atomic
def post_update(incident, author, message):
    """Add a timestamped message to an active incident."""
    if incident.status != Incident.Status.ACTIVE:
        raise ValidationError("Updates can only be added to an active incident.")
    update = IncidentUpdate.objects.create(incident=incident, author=author, message=message)
    audit.record(
        "incident_update_posted", actor=author, site=incident.site, alert=incident.alert, incident=incident,
        label="Incident update", description=f"{display_name(author)}: {update.message}",
        details={"update_id": update.pk},
    )
    return update


@transaction.atomic
def acknowledge_update(update, user):
    """Record one read receipt per user; returns True only the first time."""
    _, created = IncidentUpdateAcknowledgement.objects.get_or_create(update=update, user=user)
    if created:
        incident = update.incident
        audit.record(
            "incident_update_acknowledged", actor=user, site=incident.site, alert=incident.alert,
            incident=incident, label="Update acknowledged",
            description=f"{display_name(user)} acknowledged an incident update.",
            details={"update_id": update.pk},
        )
    return created


@transaction.atomic
def close_incident(incident_id, *, outcome, summary, after_action_notes, actor):
    """Close an active incident, release its teams, and close its alert."""
    # of=("self",) locks only the incident row. PostgreSQL refuses to lock rows on the
    # nullable side of the join that select_related() adds.
    incident = Incident.objects.select_for_update(of=("self",)).select_related("site", "alert").get(pk=incident_id)
    if incident.status != Incident.Status.ACTIVE:
        raise ValidationError("This incident is already closed.")

    teams = list(ResponseTeam.objects.select_for_update().filter(incident=incident).order_by("name"))
    now = timezone.now()
    incident.status = Incident.Status.CLOSED
    incident.closed_at = now
    incident.closed_by = actor
    incident.closeout_outcome = outcome
    incident.closeout_summary = summary
    incident.after_action_notes = after_action_notes
    incident.save(update_fields=[
        "status", "closed_at", "closed_by", "closeout_outcome", "closeout_summary", "after_action_notes",
    ])

    for team in teams:
        team.incident = None
        team.save(update_fields=["incident"])
        audit.record(
            "team_released", actor=actor, site=incident.site, incident=incident, at=now,
            label="Team released", description=f"{team.name} released after incident closeout.",
            details={"team": team.name},
        )

    if incident.alert_id and incident.alert.status == Alert.Status.ESCALATED:
        incident.alert.status = Alert.Status.CLOSED
        incident.alert.save(update_fields=["status", "updated_at"])
    refresh_site_status(incident.site)
    audit.record(
        "incident_closed", actor=actor, site=incident.site, alert=incident.alert, incident=incident, at=now,
        from_status=Incident.Status.ACTIVE, to_status=Incident.Status.CLOSED,
        label="Incident closed", description=summary,
        details={
            "outcome": outcome, "summary": summary, "after_action_notes": after_action_notes,
            "teams": [team.name for team in teams],
        },
    )
    return incident
