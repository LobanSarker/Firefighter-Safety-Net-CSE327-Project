"""The JSON endpoint behind every alert button.

    alert_action   POST /api/alerts/<id>/actions/   body: {"action": "confirm"}
                   the operator's {"action": "trigger_alarm"} sounds the site's local alarm
                   without changing the alert's status
                   a guard's "cancel" may add a reason:  {"action": "cancel", "note": "Cooking"}

Flow: read the action -> look it up in alerts/rules.ACTIONS -> check the user's role and,
for guards/owners, their link to the alert's site -> alerts/actions.apply_alert_action().
"""
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.shortcuts import get_object_or_404

from ..core.access import api_post, can_guard_site, can_manage_site, has_role
from ..core.roles import Role
from ..core.http import json_body, json_error
from ..models import Alert
from .actions import apply_alert_action, trigger_local_alarm
from .rules import ACTIONS, MAX_NOTE_LENGTH


def _may_perform(user, alert, rule):
    """True if `user` may press this button on this alert (see rules.ACTIONS)."""
    if not has_role(user, rule.role):
        return False
    if rule.site_check == "guard":
        return bool(alert.site_id) and can_guard_site(user, alert.site)
    if rule.site_check == "owner":
        return bool(alert.site_id) and can_manage_site(user, alert.site)
    return True


@api_post()
def alert_action(request, alert_id):
    body = json_body(request)
    action = body.get("action")
    note = body.get("note", "")
    if not isinstance(note, str) or len(note) > MAX_NOTE_LENGTH:
        return json_error(f"note must be text of at most {MAX_NOTE_LENGTH} characters.")
    alert = get_object_or_404(Alert.objects.select_related("site"), pk=alert_id)
    if action == "trigger_alarm":
        if not has_role(request.user, Role.DUTY_OPERATOR):
            raise PermissionDenied
        trigger_local_alarm(alert.pk, request.user)
        return JsonResponse({"id": alert.pk, "status": alert.status, "message": "Alarm command logged."})
    # isinstance: a list or object from a bad request must give 400, not a server error.
    rule = ACTIONS.get(action) if isinstance(action, str) else None
    if rule is None:
        return json_error("Unknown alert action.")
    if not _may_perform(request.user, alert, rule):
        raise PermissionDenied
    updated = apply_alert_action(alert.pk, action, request.user, note=note.strip())
    return JsonResponse({"id": updated.pk, "status": updated.status, "message": "Alert updated."})
