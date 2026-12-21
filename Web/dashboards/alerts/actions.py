"""Apply an operator, guard or owner decision to an alert.

Called by: alerts/api.py (after it has checked who is asking), and devices/fire_ai.py
(raise_camera_alert, when the AI sees fire on a camera).
Uses: alerts/rules.py for what is allowed, incidents/actions.py to open an incident,
sites/actions.py to update the site badge, core/audit.py for the log.
"""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from ..core import audit
from ..core.display import display_name
from ..incidents.actions import open_incident_for_alert
from ..models import Alert, Device, Incident
from ..sites.actions import refresh_site_status
from .rules import (
    ACTIONS, AI_OPEN_STATUSES, AI_REPEAT_AFTER, GUARD_COUNTDOWN, MAX_NOTE_LENGTH, action_label, ai_severity,
)


@transaction.atomic
def apply_alert_action(alert_id, action, actor, note=""):
    """Move an alert to its next status and log it, all in one transaction.

    note  optional reason a guard gives when cancelling (shown to the owner and operator)

    Locking the alert row means two operators pressing buttons at the same moment
    cannot both win; the second one gets a ValidationError.
    """
    rule = ACTIONS.get(action) if isinstance(action, str) else None
    if rule is None:
        raise ValidationError(f"Unknown alert action '{action}'.")

    # of=("self",) locks only the alert row. PostgreSQL refuses to lock rows on the
    # nullable side of the join that select_related() adds.
    alert = Alert.objects.select_for_update(of=("self",)).select_related("site").get(pk=alert_id)
    old_status = alert.status
    if old_status not in rule.from_statuses:
        raise ValidationError(f"Cannot {action.replace('_', ' ')} an alert in state '{old_status}'.")

    alert.status = rule.to_status
    # The guard's deadline only makes sense while the guard countdown lasts.
    alert.guard_deadline = None
    if action == "confirm":
        alert.guard_deadline = timezone.now() + GUARD_COUNTDOWN
    elif action == "monitor":
        alert.note = "Operator requested monitoring."
    elif action == "cancel" and note:
        alert.note = note[:MAX_NOTE_LENGTH]
    elif action == "guard_confirm":
        alert.note = "Guard confirmed fire."
    if rule.opens_incident:
        open_incident_for_alert(alert, action)

    alert.verdict_by = actor
    alert.verdict_label = display_name(actor, default="System")
    alert.save()
    refresh_site_status(alert.site)
    audit.record(
        action, actor=actor, site=alert.site, alert=alert,
        incident=Incident.objects.filter(alert=alert).first(),
        from_status=old_status, to_status=alert.status, label=action_label(action),
    )
    return alert


@transaction.atomic
def raise_camera_alert(device_identifier, *, fire_confidence, smoke_confidence, summary, now=None):
    """Open a new alert because the AI saw fire or smoke on a camera (devices/fire_ai.py).

    The alert starts as PENDING and waits for the duty operator (there is no timer), so a
    person checks the live picture before anyone is dispatched. Returns the new Alert, or
    None when this camera already has an open alert or had one in the last few minutes.
    """
    now = now or timezone.now()
    device = Device.objects.select_related("site", "zone").get(identifier=device_identifier)
    already_known = Alert.objects.filter(camera=device.identifier).filter(
        Q(status__in=AI_OPEN_STATUSES) | Q(detected_at__gte=now - AI_REPEAT_AFTER)
    ).exists()
    if already_known:
        return None

    site, zone = device.site, device.zone
    alert = Alert.objects.create(
        site=site,
        site_name=site.name,
        zone_name=zone.name if zone else "Unassigned zone",
        confidence=round(max(fire_confidence, smoke_confidence), 2),
        severity=ai_severity(fire_confidence, smoke_confidence),
        status=Alert.Status.PENDING,
        detected_at=now,
        camera=device.identifier,
        note=summary[:MAX_NOTE_LENGTH],
    )
    refresh_site_status(site)
    audit.record(
        "ai_detection", site=site, alert=alert, to_status=alert.status, label="AI fire detection",
        details={"camera": device.identifier, "fire": round(fire_confidence, 2), "smoke": round(smoke_confidence, 2)},
    )
    return alert


@transaction.atomic
def trigger_local_alarm(alert_id, actor):
    """Record the operator's command to sound the site's local alarm (proposal FR5).

    The command is logged with the site's relay address, so the relay module can act
    on it. The alert's status does not change: the alarm warns the people on site,
    it is not a verdict.
    """
    alert = Alert.objects.select_for_update(of=("self",)).select_related("site").get(pk=alert_id)
    if not alert.site_id:
        raise ValidationError("This alert is not linked to a registered site.")
    if alert.status in (Alert.Status.FALSE_ALARM, Alert.Status.CANCELLED):
        raise ValidationError("This alert was marked as a false alarm, so the alarm was not sounded.")
    audit.record(
        "alarm_triggered", actor=actor, site=alert.site, alert=alert,
        from_status=alert.status, to_status=alert.status, label="Local alarm triggered",
        description=f"{display_name(actor)} sounded the local alarm.",
        details={"relay": alert.site.relay_address},
    )
    return alert
