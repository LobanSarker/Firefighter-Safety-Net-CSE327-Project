"""The alert workflow, written down as data (no database access).

    detected -> PENDING (waiting for the duty operator)
        confirm      -> GUARD       the guard gets GUARD_COUNTDOWN to cancel
        monitor      -> MONITORING
        false_alarm  -> FALSE_ALARM
        escalate     -> ESCALATED   an incident is opened at the nearest fire station
    GUARD
        cancel       -> CANCELLED   (the site's guard, with an optional reason)
        guard_confirm -> ESCALATED  (the site's guard reports a real fire, mobile app)
        escalate     -> ESCALATED
        no cancel before the countdown ends -> ESCALATED (alerts/deadlines.py)
    CANCELLED
        override     -> ESCALATED   (operator overrules the guard)
    owner_escalate   -> ESCALATED   (the site owner, from PENDING/GUARD/MONITORING/CANCELLED)

To change who can do what, edit ACTIONS below; the API and the action code both read it.
"""
from dataclasses import dataclass
from datetime import timedelta

from ..core.roles import Role
from ..models import Alert

S = Alert.Status

# How long a guard has to cancel a confirmed fire before it is escalated automatically.
GUARD_COUNTDOWN = timedelta(seconds=60)

# Statuses that still need someone to act.
LIVE_STATUSES = (S.PENDING, S.GUARD)

# Short text for each detection type, shown on alert cards.
DETECTION_LABELS = {
    "camera_heat": "Camera + heat",
    "heat_only": "Heat warning",
    "camera_only": "Camera only",
}


@dataclass(frozen=True)
class AlertAction:
    role: str               # the role allowed to press this button
    site_check: str         # "" = any alert; "guard" = guard of the alert's site; "owner" = manager of it
    from_statuses: tuple    # the statuses this action is allowed from
    to_status: str          # the status it moves the alert to
    opens_incident: bool = False


ACTIONS = {
    "confirm": AlertAction(Role.DUTY_OPERATOR, "", (S.PENDING,), S.GUARD),
    "monitor": AlertAction(Role.DUTY_OPERATOR, "", (S.PENDING,), S.MONITORING),
    "false_alarm": AlertAction(Role.DUTY_OPERATOR, "", (S.PENDING,), S.FALSE_ALARM),
    "escalate": AlertAction(Role.DUTY_OPERATOR, "", (S.PENDING, S.GUARD, S.MONITORING), S.ESCALATED, True),
    "override": AlertAction(Role.DUTY_OPERATOR, "", (S.CANCELLED,), S.ESCALATED, True),
    "cancel": AlertAction(Role.SECURITY_GUARD, "guard", (S.GUARD,), S.CANCELLED),
    "guard_confirm": AlertAction(Role.SECURITY_GUARD, "guard", (S.GUARD,), S.ESCALATED, True),
    "owner_escalate": AlertAction(
        Role.OWNER, "owner", (S.PENDING, S.GUARD, S.MONITORING, S.CANCELLED), S.ESCALATED, True,
    ),
}


# Longest reason a guard may give when cancelling (Alert.note holds 255 characters).
MAX_NOTE_LENGTH = 255


# ---------- Alerts raised by the AI fire detector (devices/fire_ai.py) ----------

# A camera alert counts as "camera + heat" when the camera's zone is at least this hot.
AI_HEAT_CONFIRM_C = 40.0
# Camera + heat alerts escalate by themselves if the operator does nothing for this long.
AI_OPERATOR_WINDOW = timedelta(seconds=30)
# Statuses during which the same camera does not raise another alert (the fire is known).
AI_OPEN_STATUSES = (S.PENDING, S.GUARD, S.MONITORING, S.ESCALATED)
# After an alert is closed, wait this long before the same camera may raise a new one.
AI_REPEAT_AFTER = timedelta(minutes=5)


def ai_detection_kind(zone_temperature):
    """ "camera_heat" when the zone's heat sensor agrees with the camera, else "camera_only"."""
    if zone_temperature is not None and zone_temperature >= AI_HEAT_CONFIRM_C:
        return "camera_heat"
    return "camera_only"


def ai_severity(fire_confidence, smoke_confidence):
    """High for a clearly seen fire, Medium for fire or thick smoke, else Low."""
    if fire_confidence >= 0.6:
        return "High"
    if fire_confidence > 0 or smoke_confidence >= 0.6:
        return "Medium"
    return "Low"


def action_label(action):
    """ "owner_escalate" -> "Owner Escalate" (the audit-log title)."""
    return action.replace("_", " ").title()
