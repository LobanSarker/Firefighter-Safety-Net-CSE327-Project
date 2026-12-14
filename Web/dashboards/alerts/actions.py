"""Apply an operator, guard or owner decision to an alert.

Called by: alerts/api.py (after it has checked who is asking).
Uses: alerts/rules.py for what is allowed, incidents/actions.py to open an incident,
sites/actions.py to update the site badge, core/audit.py for the log.
"""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from ..core import audit
from ..core.display import display_name
from ..incidents.actions import open_incident_for_alert
from ..models import Alert, Incident
from ..sites.actions import refresh_site_status
from .rules import ACTIONS, GUARD_COUNTDOWN, MAX_NOTE_LENGTH, action_label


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
    # Deadlines only make sense while their status lasts.
    alert.verification_deadline = None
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
