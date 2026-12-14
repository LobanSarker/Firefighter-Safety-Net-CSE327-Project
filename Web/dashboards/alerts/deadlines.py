"""Automatic escalation when nobody acts in time.

Two timers exist:
    operator  a camera + heat alert waits for the duty operator until verification_deadline
    guard     a confirmed fire waits for the guard to cancel until guard_deadline

Run by (any of these; running more than one is safe):
    the `process_alert_deadlines` management command, repeated every few seconds
    GET /api/v1/tasks/process-deadlines/, called every minute by a free scheduler
    alerts/middleware.py, at most every few seconds while people use the site or app
(see Web/README.md, "Deadline processing").
"""
import logging

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from ..core import audit
from ..incidents.actions import open_incident_for_alert
from ..models import Alert
from ..sites.actions import refresh_site_status

logger = logging.getLogger(__name__)


def process_alert_deadlines(now=None):
    """Escalate every alert whose deadline has passed; return how many were escalated.

    Safe to run again and again: an alert that was already handled is skipped. Each
    alert gets its own transaction, so one broken alert (for example when no fire
    station exists) is logged without undoing the others.
    """
    now = now or timezone.now()
    expired = (
        ("operator", Alert.objects.filter(
            status=Alert.Status.PENDING, detection="camera_heat", verification_deadline__lte=now,
        ).order_by("verification_deadline").values_list("pk", flat=True)),
        ("guard", Alert.objects.filter(
            status=Alert.Status.GUARD, guard_deadline__lte=now,
        ).order_by("guard_deadline").values_list("pk", flat=True)),
    )
    processed = 0
    for deadline_kind, alert_ids in expired:
        for alert_id in alert_ids:
            try:
                processed += _escalate_expired_alert(alert_id, deadline_kind=deadline_kind, now=now)
            except ValidationError as exc:
                logger.warning("Could not process %s deadline for alert %s: %s", deadline_kind, alert_id, exc)
    return processed


# process_alert_deadlines_if_due() runs at most once per this many seconds (per server process).
CHECK_EVERY_SECONDS = 5


def process_alert_deadlines_if_due():
    """Run process_alert_deadlines() unless it already ran in the last CHECK_EVERY_SECONDS.

    cache.add() only succeeds when the key is missing, so of many requests arriving
    together only the first one does the work.
    """
    if not cache.add("alert-deadlines-checked", True, timeout=CHECK_EVERY_SECONDS):
        return 0
    return process_alert_deadlines()


def process_expired_guard_alerts(now=None):
    """Old name kept for existing callers; it now handles both timers."""
    return process_alert_deadlines(now=now)


def _escalate_expired_alert(alert_id, *, deadline_kind, now):
    """Escalate one alert if its deadline is still expired; False if someone acted first."""
    with transaction.atomic():
        # of=("self",) locks only the alert row (PostgreSQL needs this with select_related).
        alert = Alert.objects.select_for_update(of=("self",)).select_related("site").get(pk=alert_id)
        if deadline_kind == "operator":
            still_expired = (
                alert.status == Alert.Status.PENDING and alert.detection == "camera_heat"
                and alert.verification_deadline and alert.verification_deadline <= now
            )
            action, reason = "operator_timeout", "Operator verification deadline expired."
        elif deadline_kind == "guard":
            still_expired = (
                alert.status == Alert.Status.GUARD and alert.guard_deadline and alert.guard_deadline <= now
            )
            action, reason = "guard_timeout", "No cancellation was received before the deadline."
        else:
            raise ValueError(f"Unknown alert deadline kind: {deadline_kind}")
        if not still_expired:
            return False

        previous = alert.status
        incident = open_incident_for_alert(alert, action)
        alert.status = Alert.Status.ESCALATED
        update_fields = ["status", "updated_at"]
        if deadline_kind == "operator":
            alert.verdict_by = None
            alert.verdict_label = "System (operator timeout)"
            alert.note = "Automatically escalated after the verification deadline."
            alert.verification_deadline = None
            update_fields += ["verdict_by", "verdict_label", "note", "verification_deadline"]
        else:
            alert.guard_deadline = None
            update_fields.append("guard_deadline")
        alert.save(update_fields=update_fields)
        refresh_site_status(alert.site)
        audit.record(
            action, site=alert.site, alert=alert, incident=incident,
            from_status=previous, to_status=alert.status,
            label="Automatic escalation", details={"reason": reason},
        )
    return True
