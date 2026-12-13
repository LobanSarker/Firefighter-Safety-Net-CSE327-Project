"""The audit log: one row for every important change, kept forever.

This is the ONLY place that creates AuditEvent rows. Call record() from an actions.py
file, inside the same transaction as the change it describes.

Two optional keys in `details` are shown on screens, so they are real parameters here:
    label        short title, e.g. "Team assigned"        (incident log timeline)
    description  one readable sentence                     (dispatch activity feed)

Read them back with label_for() and description_for() so every screen uses the same
fallbacks.
"""
from ..models import AuditEvent


def record(action, *, actor=None, site=None, alert=None, incident=None,
           from_status="", to_status="", label=None, description=None,
           details=None, at=None):
    """Save one audit event and return it.

    action       a short code such as "confirm" or "team_assigned"
    actor        the user who did it (None for automatic system actions)
    site/alert/incident   the records the event is about, so each can list its history
    details      any extra facts to keep (a dict that is stored as JSON)
    at           the event time; defaults to now
    """
    details = dict(details or {})
    if label is not None:
        details["label"] = label
    if description is not None:
        details["description"] = description
    fields = {
        "actor": actor, "site": site, "alert": alert, "incident": incident, "action": action,
        "from_status": from_status or "", "to_status": to_status or "", "details": details,
    }
    if at is not None:
        fields["created_at"] = at
    return AuditEvent.objects.create(**fields)


def label_for(event):
    """The event's title: its saved label, or the action code made readable."""
    return event.details.get("label") or event.action.replace("_", " ").title()


def description_for(event, default=""):
    """The event's sentence, or `default` when none was saved."""
    return event.details.get("description") or default
