"""Reading the chat: which conversations a user has and the messages in them. Never changes data.

A conversation belongs to one site. Its "station" is the site's nearest fire station
(core/geo.py), the same rule that decides which station gets the site's incidents.
"""
from django.db.models import Max, Q
from django.utils import timezone

from ..core.access import can_guard_site, can_manage_site, has_role
from ..core.display import display_name
from ..core.geo import nearest_station
from ..core.roles import Role
from ..models import ChatMessage, FireStation, Site, SiteMembership, StationMembership
from .rules import MESSAGES_SHOWN


def _approved_sites():
    return Site.objects.filter(verification_status=Site.VerificationStatus.APPROVED)


def officer_station_ids(user):
    """IDs of the stations where this user is a station officer."""
    return set(user.station_memberships.filter(
        role=StationMembership.Role.OFFICER,
    ).values_list("station_id", flat=True))


def side_of(user):
    """Which side of the chat a user writes for: "station" (officers) or "site"."""
    if not user.is_superuser and officer_station_ids(user):
        return ChatMessage.Side.STATION
    return ChatMessage.Side.SITE


def station_for_site(site, stations=None):
    """The fire station a site chats with: its nearest station (None if there is none)."""
    return nearest_station(site.lat, site.lng, stations)


def chat_sites(user):
    """The sites this user may chat about, sorted by name.

    Guards: the sites they are posted at. Owners: the sites they manage.
    Station officers: the approved sites their station serves. Superusers: all approved sites.
    """
    if user.is_superuser:
        return list(_approved_sites().order_by("name"))
    if side_of(user) == ChatMessage.Side.STATION:
        station_ids = officer_station_ids(user)
        stations = list(FireStation.objects.all())
        return [
            site for site in _approved_sites().order_by("name")
            if (station := station_for_site(site, stations)) is not None and station.pk in station_ids
        ]
    # Guard posts and manager links are both SiteMemberships; owners also own sites directly.
    site_ids = SiteMembership.objects.filter(user=user).values_list("site_id", flat=True)
    return list(_approved_sites().filter(Q(pk__in=site_ids) | Q(owner=user)).distinct().order_by("name"))


def may_chat_about(user, site):
    """True if the user may read and write this site's conversation."""
    if user.is_superuser:
        return True
    if has_role(user, Role.SECURITY_GUARD, Role.OWNER) and (can_guard_site(user, site) or can_manage_site(user, site)):
        return site.verification_status == Site.VerificationStatus.APPROVED
    if has_role(user, Role.STATION_OFFICER):
        return any(chat_site.pk == site.pk for chat_site in chat_sites(user))
    return False


def chat_site(user, site_id):
    """The site whose conversation the user wants to open, or None if it is missing or
    not theirs (views and api.py answer both cases with "not found")."""
    site = Site.objects.filter(pk=site_id).first()
    if site is None or not may_chat_about(user, site):
        return None
    return site


def _visible_messages(user, site_ids):
    """Messages the user may read: officers only see their own station's messages."""
    messages = ChatMessage.objects.filter(site_id__in=site_ids)
    if not user.is_superuser and side_of(user) == ChatMessage.Side.STATION:
        messages = messages.filter(station_id__in=officer_station_ids(user))
    return messages


def message_row(message, user):
    """One message as a dictionary for templates, JavaScript and the mobile app."""
    local = timezone.localtime(message.created_at)
    return {
        "id": message.pk,
        "body": message.body,
        "author": display_name(message.author, default="Deleted account"),
        "side": message.side,
        "station": message.station.name,
        "mine": message.author_id == user.pk,
        "sent_at": local.isoformat(),
        "time": local.strftime("%d %b, %H:%M"),
    }


def messages_for(user, site, *, after_id=None, limit=MESSAGES_SHOWN):
    """The latest messages of one conversation, oldest first.

    after_id: only messages newer than this one (the page's live refresh uses it).
    """
    messages = _visible_messages(user, [site.pk]).select_related("author", "station")
    if after_id is not None:
        messages = messages.filter(pk__gt=after_id)
    latest = list(messages.order_by("-created_at", "-pk")[:limit])
    return [message_row(message, user) for message in reversed(latest)]


def conversations(user):
    """One row per site the user may chat about, newest conversation first.

    Each row: site_id, site, address, station, last (the latest message or None), and
    waiting (True when the other side wrote last, so this user may need to answer).
    """
    sites = chat_sites(user)
    stations = list(FireStation.objects.all())
    my_side = side_of(user)
    latest_ids = (
        _visible_messages(user, [site.pk for site in sites])
        .values("site_id").annotate(latest=Max("pk")).values_list("latest", flat=True)
    )
    latest = {
        message.site_id: message
        for message in ChatMessage.objects.filter(pk__in=list(latest_ids)).select_related("author", "station")
    }
    rows = []
    for site in sites:
        station = station_for_site(site, stations)
        last = latest.get(site.pk)
        rows.append({
            "site_id": site.pk,
            "site": site.name,
            "address": site.address,
            "station": station.name if station else "",
            "last": message_row(last, user) if last else None,
            "waiting": bool(last and last.side != my_side),
        })
    # Conversations with messages first (newest on top), then the rest by name.
    rows.sort(key=lambda row: (row["last"] is None, -(row["last"]["id"] if row["last"] else 0), row["site"]))
    return rows


def conversations_with_messages(user, limit):
    """Every conversation with its latest `limit` messages (used by the mobile app)."""
    rows = conversations(user)
    sites = {site.pk: site for site in Site.objects.filter(pk__in=[row["site_id"] for row in rows])}
    for row in rows:
        row["messages"] = messages_for(user, sites[row["site_id"]], limit=limit) if row["last"] else []
    return rows
