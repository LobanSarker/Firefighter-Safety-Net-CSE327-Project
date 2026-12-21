"""Read alerts for the control room, guard and owner pages. Never changes data.

An "alert card" is a dict with the field names the templates and scripts expect.
"""
from datetime import timedelta
from statistics import median

from django.utils import timezone

from ..core.access import guarded_site_ids
from ..core.display import display_name
from ..models import Alert, AuditEvent


def _seconds_left(deadline, now):
    return max(0, int((deadline - now).total_seconds())) if deadline else 0


def alert_card(alert, now):
    """Turn one Alert row into the dict the dashboard templates use."""
    return {
        "id": alert.pk,
        "site_id": alert.site_id,
        "site": alert.site_name,
        "zone": alert.zone_name,
        "confidence": alert.confidence,
        "severity": alert.severity,
        "spreading": alert.spreading,
        "status": alert.status,
        "status_label": alert.get_status_display(),
        "guard_seconds_left": _seconds_left(alert.guard_deadline, now),
        "detected": timezone.localtime(alert.detected_at).strftime("%H:%M:%S"),
        "detected_at": alert.detected_at,
        "updated_at": alert.updated_at,
        "camera": alert.camera or None,
        "nearest_camera": alert.nearest_camera or None,
        "verdict_by": alert.verdict_label or (display_name(alert.verdict_by) if alert.verdict_by_id else "Operator"),
        "verdict_at": timezone.localtime(alert.updated_at).strftime("%H:%M:%S"),
        "note": alert.note,
        "relay_address": alert.site.relay_address if alert.site_id else "",
        "alarm_location": alert.site.alarm_location if alert.site_id else "",
    }


def _cards(query):
    now = timezone.now()
    return [alert_card(alert, now) for alert in query.select_related("site", "verdict_by").order_by("-detected_at")]


def control_room_board(selected_id=None):
    """Everything the control room page shows, split into its three columns.

    selected_id  the alert opened in the detail panel; defaults to the oldest waiting one
    """
    cards = _cards(Alert.objects.all())
    waiting = sorted((c for c in cards if c["status"] == Alert.Status.PENDING), key=lambda c: c["detected_at"])
    countdown = sorted((c for c in cards if c["status"] == Alert.Status.GUARD), key=lambda c: c["detected_at"])
    finished = sorted(
        (c for c in cards if c["status"] not in (Alert.Status.PENDING, Alert.Status.GUARD)),
        key=lambda c: c["updated_at"], reverse=True,
    )
    selected = next((c for c in cards if c["id"] == selected_id), None) if selected_id else None
    if selected is None and waiting:
        selected = waiting[0]
    if selected is not None:
        # When the operator last sounded this site's local alarm for the alert, if ever.
        sent = AuditEvent.objects.filter(alert_id=selected["id"], action="alarm_triggered").order_by("-created_at").first()
        selected["alarm_sent_at"] = timezone.localtime(sent.created_at).strftime("%H:%M:%S") if sent else ""
    return {
        "open_alerts": waiting,
        "guard_alerts": countdown,
        "closed_alerts": finished,
        "selected": selected,
        "metrics": control_room_metrics(),
    }


def alerts_for_site(site_id):
    """Live alerts (guard countdown or escalated) at one site, for the owner's page."""
    return _cards(Alert.objects.filter(site_id=site_id, status__in=(Alert.Status.GUARD, Alert.Status.ESCALATED)))


def alerts_for_guard(user):
    """Countdowns waiting for this guard (every countdown for a superuser)."""
    query = Alert.objects.filter(status=Alert.Status.GUARD)
    if not user.is_superuser:
        query = query.filter(site_id__in=guarded_site_ids(user))
    return _cards(query)


def open_alert_count():
    """How many alerts wait for an operator (the number on the menu badge)."""
    return Alert.objects.filter(status=Alert.Status.PENDING).count()


def control_room_metrics():
    """Alerts closed today and the median time to an operator verdict (last 30 days)."""
    closed_today = Alert.objects.filter(
        status__in=(
            Alert.Status.MONITORING, Alert.Status.FALSE_ALARM, Alert.Status.CANCELLED,
            Alert.Status.ESCALATED, Alert.Status.CLOSED,
        ),
        updated_at__date=timezone.localdate(),
    ).count()
    cutoff = timezone.now() - timedelta(days=30)
    durations = [
        (event.created_at - event.alert.detected_at).total_seconds()
        for event in AuditEvent.objects.filter(
            action__in=("confirm", "monitor", "false_alarm", "escalate", "owner_escalate", "override"),
            created_at__gte=cutoff,
        ).select_related("alert")
        if event.alert_id and event.created_at >= event.alert.detected_at
    ]
    return {
        "closed_today": closed_today,
        "median_verdict_seconds": int(median(durations)) if durations else None,
        "has_verdict_times": bool(durations),
    }
