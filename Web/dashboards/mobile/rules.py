"""Mobile app rules written down as data (no database access).

APP_ROLES       the website roles that may sign in to the app, and the short name the app uses
SOURCE_LABELS   readable text for how an incident was opened (Incident.source stores the action)
"""
from ..core.roles import Role

# Duty operators and platform admins work on the website only.
APP_ROLES = {
    Role.SECURITY_GUARD: "guard",
    Role.OWNER: "owner",
    Role.STATION_OFFICER: "officer",
    Role.FIREFIGHTER: "firefighter",
}

# How long a closed incident or a finished alert stays in the app's lists.
RECENT_HOURS = 24

# Most rows of each kind sent in one state reply, to keep polling replies small.
MAX_ROWS = 40

# Incident updates sent per incident (newest first).
UPDATES_PER_INCIDENT = 20

SOURCE_LABELS = {
    "escalate": "Control room confirmed",
    "override": "Control room overruled the guard",
    "owner_escalate": "Owner pressed Emergency escalate",
    "guard_confirm": "Guard confirmed fire",
    "guard_timeout": "Guard did not respond in 60 s",
    "operator_timeout": "Control room did not respond in time",
}


def source_label(source):
    """ "owner_escalate" -> "Owner pressed Emergency escalate"; unknown text is kept as it is."""
    return SOURCE_LABELS.get(source, source)
