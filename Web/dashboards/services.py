"""Transactional write paths for site, alert, verification, and dispatch workflows."""
import logging
from datetime import timedelta

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from .models import (
    Alert,
    AuditEvent,
    FireStation,
    HazardClass,
    Incident,
    IncidentHazard,
    ResponseTeam,
    Site,
    SiteVerification,
    Zone,
    Device,
)

logger = logging.getLogger(__name__)


def _distance_km(lat1, lng1, lat2, lng2):
    import math

    radius = 6371
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * radius * math.asin(math.sqrt(a)), 1)


def _nearest_station(site):
    stations = list(FireStation.objects.all())
    if not stations:
        raise ValidationError("No fire station is configured for dispatch.")
    return min(stations, key=lambda item: _distance_km(site.lat, site.lng, item.lat, item.lng))


def _refresh_site_status(site):
    """Derive the site badge from live alerts so one resolution cannot hide another."""
    if site is None:
        return
    statuses = set(site.alerts.values_list("status", flat=True))
    if Alert.Status.ESCALATED in statuses:
        status = Site.Status.ESCALATED
    elif Alert.Status.GUARD in statuses:
        status = Site.Status.GUARD
    elif Alert.Status.PENDING in statuses:
        status = Site.Status.REVIEW
    else:
        status = Site.Status.NORMAL
    if site.status != status:
        site.status = status
        site.save(update_fields=["status", "updated_at"])


def _dispatch_alert(alert, action):
    existing_incident = Incident.objects.filter(alert=alert).first()
    if existing_incident:
        return existing_incident

    site = alert.site
    station = _nearest_station(site) if site else FireStation.objects.order_by("id").first()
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
        source=action,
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
def apply_alert_action(alert_id, action, actor):
    """Apply one valid alert transition and its audit row as a single transaction.

    Locking the alert prevents two operators from winning the same transition at
    once. The incident row is created in the same transaction as the escalation.
    """
    alert = Alert.objects.select_for_update().select_related("site").get(pk=alert_id)
    old_status = alert.status
    now = timezone.now()

    if action == "confirm" and old_status == Alert.Status.PENDING:
        alert.status = Alert.Status.GUARD
        alert.guard_deadline = now + timedelta(seconds=60)
        alert.verification_deadline = None
    elif action == "monitor" and old_status == Alert.Status.PENDING:
        alert.status = Alert.Status.MONITORING
        alert.note = "Operator requested monitoring."
        alert.verification_deadline = None
    elif action == "false_alarm" and old_status == Alert.Status.PENDING:
        alert.status = Alert.Status.FALSE_ALARM
        alert.verification_deadline = None
    elif action == "cancel" and old_status == Alert.Status.GUARD:
        alert.status = Alert.Status.CANCELLED
        alert.guard_deadline = None
    elif action in ("escalate", "owner_escalate", "override"):
        allowed = {
            "escalate": {Alert.Status.PENDING, Alert.Status.GUARD, Alert.Status.MONITORING},
            "owner_escalate": {Alert.Status.PENDING, Alert.Status.GUARD, Alert.Status.MONITORING, Alert.Status.CANCELLED},
            "override": {Alert.Status.CANCELLED},
        }[action]
        if old_status not in allowed:
            raise ValidationError(f"Cannot {action.replace('_', ' ')} an alert in state '{old_status}'.")
        alert.status = Alert.Status.ESCALATED
        alert.guard_deadline = None
        alert.verification_deadline = None
        _dispatch_alert(alert, action)
    else:
        raise ValidationError(f"Action '{action}' is not allowed for alert state '{old_status}'.")

    alert.verdict_by = actor
    alert.verdict_label = (actor.get_full_name() or actor.get_username()) if actor else "System"
    alert.save()
    _refresh_site_status(alert.site)
    AuditEvent.objects.create(
        actor=actor,
        site=alert.site,
        alert=alert,
        incident=Incident.objects.filter(alert=alert).first(),
        action=action,
        from_status=old_status,
        to_status=alert.status,
        details={"label": action.replace("_", " ").title()},
    )
    return alert


@transaction.atomic
def trigger_local_alarm(alert_id, actor):
    """Record an operator's command to sound the site's local alarm (proposal FR5).

    The command is logged with the relay address so the hardware module can act
    on it. The alert's status does not change: the alarm warns people on site,
    it is not a verdict.
    """
    alert = Alert.objects.select_for_update().select_related("site").get(pk=alert_id)
    if not alert.site_id:
        raise ValidationError("This alert is not linked to a registered site.")
    if alert.status in (Alert.Status.FALSE_ALARM, Alert.Status.CANCELLED):
        raise ValidationError("This alert was marked as a false alarm, so the alarm was not sounded.")
    AuditEvent.objects.create(
        actor=actor,
        site=alert.site,
        alert=alert,
        action="alarm_triggered",
        from_status=alert.status,
        to_status=alert.status,
        details={"label": "Local alarm triggered", "relay": alert.site.relay_address},
    )
    return alert


@transaction.atomic
def submit_site(owner, *, name, site_type, camera_setup, address, guard_post, lat, lng, zones,
                floor_plan=None, relay_address="", alarm_location=""):
    site = Site.objects.create(
        relay_address=relay_address,
        alarm_location=alarm_location,
        owner=owner,
        name=name,
        site_type=site_type,
        camera_setup=camera_setup,
        address=address,
        guard_post=guard_post,
        lat=lat,
        lng=lng,
        status=Site.Status.REVIEW,
        verification_status=Site.VerificationStatus.PENDING,
        hazards_reviewed=timezone.localdate(),
    )
    if floor_plan:
        site.floor_plan.save(floor_plan.name, floor_plan, save=True)
    for zone_data in zones:
        zone = Zone.objects.create(site=site, **zone_data)
        Device.objects.create(site=site, zone=zone, identifier=f"HS-{site.pk}-{zone.pk}", kind=Device.Kind.HEAT_SENSOR)
        if site.camera_setup == "kit" and (zone.ignition + zone.fuel + zone.people + zone.value >= 9 or zone.fuel == 3):
            Device.objects.create(site=site, zone=zone, identifier=f"CAM-{site.pk}-{zone.pk}", kind=Device.Kind.CAMERA)
    SiteVerification.objects.create(
        site=site,
        kind="Premises",
        name=site.name,
        detail=f"{site.address} · owner: {owner.get_full_name() or owner.get_username()} · {len(zones)} zones",
    )
    AuditEvent.objects.create(actor=owner, site=site, action="site_submitted", to_status=Site.VerificationStatus.PENDING)
    return site


@transaction.atomic
def review_site(verification_id, decision, actor, note=""):
    if decision not in (SiteVerification.Status.APPROVED, SiteVerification.Status.REJECTED):
        raise ValidationError("Decision must be approved or rejected.")
    if decision == SiteVerification.Status.REJECTED and not note.strip():
        raise ValidationError("Add a short reason when rejecting a verification request.")
    request = SiteVerification.objects.select_for_update().select_related("site").get(pk=verification_id)
    if request.status != SiteVerification.Status.PENDING:
        raise ValidationError("This verification request has already been decided.")
    old_status = request.status
    request.status = decision
    request.reviewed_by = actor
    request.decided_at = timezone.now()
    request.review_note = note[:255]
    request.save()
    if request.site_id:
        request.site.verification_status = decision
        request.site.save(update_fields=["verification_status", "updated_at"])
        _refresh_site_status(request.site)
    AuditEvent.objects.create(
        actor=actor,
        site=request.site,
        action="verification_reviewed",
        from_status=old_status,
        to_status=decision,
        details={"request_id": request.pk, "note": request.review_note},
    )
    return request


@transaction.atomic
def assign_teams(incident_id, team_ids, actor):
    """Replace an incident's assigned teams, releasing or moving selected teams.

    Every selected team must belong to the incident's station. Both incident and
    team rows are locked so parallel assignment requests cannot double-book a team.
    """
    incident = Incident.objects.select_for_update().get(pk=incident_id)
    if incident.status != Incident.Status.ACTIVE:
        raise ValidationError("Teams can only be assigned to an active incident.")

    selected_ids = set(team_ids)
    teams = list(
        ResponseTeam.objects.select_for_update()
        .filter(station=incident.station, pk__in=selected_ids)
    )
    if {team.pk for team in teams} != selected_ids:
        raise PermissionDenied("One or more selected teams are outside your station.")

    currently_here = list(ResponseTeam.objects.select_for_update().filter(incident=incident))
    affected = {team.pk: team for team in currently_here + teams}
    for team in affected.values():
        prior_incident_id = team.incident_id
        should_assign = team.pk in selected_ids
        if should_assign and team.incident_id != incident.pk:
            team.incident = incident
            team.save(update_fields=["incident"])
            AuditEvent.objects.create(
                actor=actor,
                site=incident.site,
                incident=incident,
                action="team_assigned",
                details={
                    "team": team.name,
                    "from_incident": prior_incident_id,
                    "label": "Team assigned",
                    "description": f"{team.name} assigned to {incident.site_name}.",
                },
            )
        elif not should_assign and team.incident_id == incident.pk:
            team.incident = None
            team.save(update_fields=["incident"])
            AuditEvent.objects.create(
                actor=actor,
                site=incident.site,
                incident=incident,
                action="team_released",
                details={"team": team.name, "label": "Team released", "description": f"{team.name} released from {incident.site_name}."},
            )
    return list(ResponseTeam.objects.filter(incident=incident).order_by("name"))


@transaction.atomic
def close_incident(incident_id, *, outcome, summary, after_action_notes, actor):
    """Close an active incident, release its teams, and preserve a reviewable record."""
    incident = Incident.objects.select_for_update().select_related("site", "alert").get(pk=incident_id)
    if incident.status != Incident.Status.ACTIVE:
        raise ValidationError("This incident is already closed.")

    teams = list(ResponseTeam.objects.select_for_update().filter(incident=incident).order_by("name"))
    team_names = [team.name for team in teams]
    now = timezone.now()
    incident.status = Incident.Status.CLOSED
    incident.closed_at = now
    incident.closed_by = actor
    incident.closeout_outcome = outcome
    incident.closeout_summary = summary
    incident.after_action_notes = after_action_notes
    incident.save(update_fields=[
        "status", "closed_at", "closed_by", "closeout_outcome", "closeout_summary",
        "after_action_notes",
    ])

    for team in teams:
        team.incident = None
        team.save(update_fields=["incident"])
        AuditEvent.objects.create(
            actor=actor,
            site=incident.site,
            incident=incident,
            action="team_released",
            details={"team": team.name, "label": "Team released", "description": f"{team.name} released after incident closeout."},
            created_at=now,
        )

    if incident.alert_id and incident.alert.status == Alert.Status.ESCALATED:
        incident.alert.status = Alert.Status.CLOSED
        incident.alert.save(update_fields=["status", "updated_at"])
    _refresh_site_status(incident.site)
    AuditEvent.objects.create(
        actor=actor,
        site=incident.site,
        alert=incident.alert,
        incident=incident,
        action="incident_closed",
        from_status=Incident.Status.ACTIVE,
        to_status=Incident.Status.CLOSED,
        details={
            "outcome": outcome,
            "summary": summary,
            "after_action_notes": after_action_notes,
            "teams": team_names,
            "label": "Incident closed",
            "description": summary,
        },
        created_at=now,
    )
    return incident


@transaction.atomic
def add_hazard(site, *, material, hazard_class, quantity, zone_name, actor):
    zone = Zone.objects.filter(site=site, name=zone_name).first()
    if zone is None:
        raise ValidationError("Choose a zone belonging to this site.")
    hazard_class_record = HazardClass.objects.filter(name=hazard_class, active=True).first()
    if hazard_class_record is None:
        raise ValidationError("Choose an active hazard class.")
    hazard = site.hazards.create(
        zone=zone,
        material=material,
        hazard_class=hazard_class_record,
        quantity=quantity,
    )
    AuditEvent.objects.create(actor=actor, site=site, action="hazard_added", details={"material": material})
    return hazard


@transaction.atomic
def mark_hazards_reviewed(site, actor):
    site.hazards_reviewed = timezone.localdate()
    site.save(update_fields=["hazards_reviewed", "updated_at"])
    AuditEvent.objects.create(actor=actor, site=site, action="hazards_reviewed")


def _process_expired_alert(alert_id, *, deadline_kind, now):
    """Apply one expired deadline atomically; return false if another worker won."""
    with transaction.atomic():
        alert = Alert.objects.select_for_update().select_related("site").get(pk=alert_id)
        if deadline_kind == "operator":
            if (
                alert.status != Alert.Status.PENDING
                or alert.detection != "camera_heat"
                or not alert.verification_deadline
                or alert.verification_deadline > now
            ):
                return False
            action = "operator_timeout"
            reason = "Operator verification deadline expired."
        elif deadline_kind == "guard":
            if (
                alert.status != Alert.Status.GUARD
                or not alert.guard_deadline
                or alert.guard_deadline > now
            ):
                return False
            action = "guard_timeout"
            reason = "No cancellation was received before the deadline."
        else:
            raise ValueError(f"Unknown alert deadline kind: {deadline_kind}")

        previous = alert.status
        incident = _dispatch_alert(alert, action)
        alert.status = Alert.Status.ESCALATED
        update_fields = ["status", "updated_at"]
        if deadline_kind == "operator":
            alert.verdict_by = None
            alert.verdict_label = "System (operator timeout)"
            alert.note = "Automatically escalated after the verification deadline."
            alert.verification_deadline = None
            update_fields.extend(("verdict_by", "verdict_label", "note", "verification_deadline"))
        else:
            alert.guard_deadline = None
            update_fields.append("guard_deadline")
        alert.save(update_fields=update_fields)
        _refresh_site_status(alert.site)
        AuditEvent.objects.create(
            actor=None, site=alert.site, alert=alert, incident=incident,
            action=action, from_status=previous, to_status=alert.status,
            details={"label": "Automatic escalation", "reason": reason},
        )
    return True


def process_alert_deadlines(now=None):
    """Idempotently apply due timers, committing each alert independently.

    Independent transactions let one misconfigured alert (for example, no
    station available) be logged without rolling back other due alerts.
    """
    now = now or timezone.now()
    expired = (
        ("operator", Alert.objects.filter(
            status=Alert.Status.PENDING,
            detection="camera_heat",
            verification_deadline__lte=now,
        ).order_by("verification_deadline").values_list("pk", flat=True)),
        ("guard", Alert.objects.filter(
            status=Alert.Status.GUARD,
            guard_deadline__lte=now,
        ).order_by("guard_deadline").values_list("pk", flat=True)),
    )
    processed = 0
    for deadline_kind, alert_ids in expired:
        for alert_id in alert_ids:
            try:
                processed += _process_expired_alert(
                    alert_id, deadline_kind=deadline_kind, now=now,
                )
            except ValidationError as exc:
                logger.warning(
                    "Could not process %s deadline for alert %s: %s",
                    deadline_kind, alert_id, exc,
                )
    return processed


def process_expired_guard_alerts(now=None):
    """Backward-compatible alias; deadline processing now handles both timers."""
    return process_alert_deadlines(now=now)
