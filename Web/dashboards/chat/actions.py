"""Saving chat messages. The only place a ChatMessage is created; audited like every change."""
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from ..core import audit
from ..models import ChatMessage
from . import queries
from .rules import message_problem


@transaction.atomic
def post_message(site, author, body):
    """Send `body` from `author` in the site's conversation and return the new message.

    The caller must have checked access (queries.chat_site).
    Raises ValidationError for an empty or too long message, and PermissionDenied when
    no fire station exists yet to receive it.
    """
    problem = message_problem(body)
    if problem:
        raise ValidationError(problem)
    station = queries.station_for_site(site)
    if station is None:
        raise PermissionDenied("No fire station is set up yet to receive messages.")

    message = ChatMessage.objects.create(
        site=site, station=station, author=author, side=queries.side_of(author), body=body.strip(),
    )
    audit.record("chat_message_sent", actor=author, site=site, details={
        "message_id": message.pk, "station_id": station.pk, "side": message.side,
    })
    return message
