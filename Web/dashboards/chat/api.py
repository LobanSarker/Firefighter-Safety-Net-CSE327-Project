"""Chat JSON endpoint, for the chat page's live refresh and for the mobile app.

    GET  /api/chat/sites/<id>/messages/?after=<message id>   newer messages
    POST /api/chat/sites/<id>/messages/  {"body": "..."}      send a message

Works with a website sign-in (with the CSRF token) and with the app's Bearer token.
"""
from django.http import Http404, JsonResponse

from ..core.access import api_post, has_role
from ..core.http import json_body
from . import actions, queries
from .rules import CHAT_ROLES


def site_messages(request, site_id):
    if request.method == "POST":
        return _send(request, site_id)
    if request.method != "GET":
        return JsonResponse({"error": "Use GET or POST."}, status=405, headers={"Allow": "GET, POST"})
    if not request.user.is_authenticated:
        return JsonResponse({"error": "Authentication is required."}, status=401)
    if not has_role(request.user, *CHAT_ROLES):
        return JsonResponse({"error": "Your account does not have permission for this action."}, status=403)
    site = queries.chat_site(request.user, site_id)
    if site is None:  # the same reply for "missing" and "not yours"
        return JsonResponse({"error": "The requested record was not found."}, status=404)
    after = request.GET.get("after", "")
    return JsonResponse({
        "messages": queries.messages_for(request.user, site, after_id=int(after) if after.isdigit() else None),
    })


@api_post(*CHAT_ROLES)
def _send(request, site_id):
    site = queries.chat_site(request.user, site_id)
    if site is None:
        raise Http404("Conversation not found")  # api_post turns this into a JSON 404
    body = json_body(request).get("body", "")
    message = actions.post_message(site, request.user, body)
    return JsonResponse({"message": queries.message_row(message, request.user)}, status=201)
