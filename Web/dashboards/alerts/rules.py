"""The alert workflow, written down as data (no database access).

Every alert comes from a camera's AI seeing fire or smoke (devices/fire_ai.py).

    detected -> PENDING (waiting for the duty operator; no timer, a person always decides)
        confirm      -> GUARD       the guard gets GUARD_COUNTDOWN to cancel
        monitor      -> MONITORING
        false_alarm  -> FALSE_ALARM
        escalate     -> ESCALATED   an incident is opened at the nearest fire station
    MONITORING (the operator keeps watching the camera)
        escalate     -> ESCALATED
        false_alarm  -> FALSE_ALARM (closes it, so the camera can raise a new alert)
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
    "false_alarm": AlertAction(Role.DUTY_OPERATOR, "", (S.PENDING, S.MONITORING), S.FALSE_ALARM),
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

# Statuses during which the same camera does not raise another alert (the fire is known).
AI_OPEN_STATUSES = (S.PENDING, S.GUARD, S.MONITORING, S.ESCALATED)
# After an alert is closed, wait this long before the same camera may raise a new one.
AI_REPEAT_AFTER = timedelta(minutes=5)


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
