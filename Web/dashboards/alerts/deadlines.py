"""Automatic escalation when the guard does not act in time.

One timer exists: after the duty operator confirms a fire, the site's guard has until
guard_deadline to cancel it; otherwise it is escalated to the fire station. (New alerts
have no timer: they wait for the duty operator to decide.)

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
    """Escalate every alert whose guard deadline has passed; return how many were escalated.

    Safe to run again and again: an alert that was already handled is skipped. Each
    alert gets its own transaction, so one broken alert (for example when no fire
    station exists) is logged without undoing the others.
    """
    now = now or timezone.now()
    expired = Alert.objects.filter(
        status=Alert.Status.GUARD, guard_deadline__lte=now,
    ).order_by("guard_deadline").values_list("pk", flat=True)
    processed = 0
    for alert_id in expired:
        try:
            processed += _escalate_expired_alert(alert_id, now=now)
        except ValidationError as exc:
            logger.warning("Could not process the guard deadline for alert %s: %s", alert_id, exc)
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
    """Old name kept for existing callers; same as process_alert_deadlines()."""
    return process_alert_deadlines(now=now)


def _escalate_expired_alert(alert_id, *, now):
    """Escalate one alert if its guard deadline is still expired; False if someone acted first."""
    with transaction.atomic():
        # of=("self",) locks only the alert row (PostgreSQL needs this with select_related).
        alert = Alert.objects.select_for_update(of=("self",)).select_related("site").get(pk=alert_id)
        still_expired = (
            alert.status == Alert.Status.GUARD and alert.guard_deadline and alert.guard_deadline <= now
        )
        if not still_expired:
            return False

        previous = alert.status
        incident = open_incident_for_alert(alert, "guard_timeout")
        alert.status = Alert.Status.ESCALATED
        alert.guard_deadline = None
        alert.save(update_fields=["status", "updated_at", "guard_deadline"])
        refresh_site_status(alert.site)
        audit.record(
            "guard_timeout", site=alert.site, alert=alert, incident=incident,
            from_status=previous, to_status=alert.status,
            label="Automatic escalation", details={"reason": "No cancellation was received before the deadline."},
        )
    return True
