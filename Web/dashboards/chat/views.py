"""Chat page.

    messages_page   /messages/?site=<id>             conversations on the left, one open on the right
    send_message    /messages/sites/<id>/send/       form post (used when JavaScript is off)

js/chat.js sends messages through chat/api.py and fetches new ones every few seconds.
"""
from django.contrib import messages as flash
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from ..core.access import role_required
from . import actions, queries
from .rules import CHAT_ROLES, MAX_MESSAGE_LENGTH


@role_required(*CHAT_ROLES)
def messages_page(request):
    rows = queries.conversations(request.user)
    selected = request.GET.get("site", "")
    current = next((row for row in rows if str(row["site_id"]) == selected), rows[0] if rows else None)
    chat = []
    if current:
        chat = queries.messages_for(request.user, queries.chat_site(request.user, current["site_id"]))
    return render(request, "dashboards/chat.html", {
        "active": "chat",
        "conversations": rows,
        "current": current,
        "chat": chat,
        "my_side": queries.side_of(request.user),
        "max_length": MAX_MESSAGE_LENGTH,
    })


@role_required(*CHAT_ROLES)
@require_POST
def send_message(request, site_id):
    site = queries.chat_site(request.user, site_id)
    if site is None:
        raise Http404("Conversation not found")
    try:
        actions.post_message(site, request.user, request.POST.get("body", ""))
    except (ValidationError, PermissionDenied) as exc:
        flash.error(request, exc.messages[0] if isinstance(exc, ValidationError) else str(exc))
    return redirect(f"{reverse('dashboards:messages')}?site={site.pk}")
