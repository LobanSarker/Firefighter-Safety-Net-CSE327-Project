"""Build the JSON the mobile app polls every few seconds. Never changes data.

One call, GET /api/v1/state/, returns everything the signed-in user's screen needs:

    guard        user, sites (assigned), alerts (at those sites), chats
    owner        user, sites (managed), alerts (at those sites), chats
    officer      user, station, incidents (active + recently closed), teams, chats
    firefighter  user, station, incidents, teams

"chats" are the user's conversations with their fire station (or, for an officer, with
the sites the station serves), each with its latest messages (see chat/queries.py).

Field names follow the Flutter models in Mobile/lib/data.dart.
"""
from datetime import timedelta

from django.db.models import Prefetch, Q
from django.utils import timezone

from ..chat.queries import conversations_with_messages
from ..chat.rules import MESSAGES_IN_APP
from ..core.access import guarded_site_ids, managed_sites, role_of, user_station
from ..core.display import display_name
from ..devices.queries import camera_feed, camera_feeds
from ..incidents.queries import station_summary, station_teams
from ..models import Alert, Incident, IncidentUpdate, Site
from ..sites.queries import floor_plan_url, guard_site_cards, site_cards
from .rules import APP_ROLES, MAX_ROWS, RECENT_HOURS, UPDATES_PER_INCIDENT, source_label

# Alerts that still need someone (they stay in the list however old they are).
LIVE_ALERT_STATUSES = (Alert.Status.PENDING, Alert.Status.GUARD, Alert.Status.MONITORING)


def app_role(user):
    """"guard", "owner", "officer" or "firefighter"; None for roles that use the website only."""
    return APP_ROLES.get(role_of(user))


def user_summary(user):
    role = role_of(user)
    return {
        "username": user.get_username(),
        "name": display_name(user),
        "role": APP_ROLES.get(role),
        "role_label": role,
    }


def _clock(value, *, seconds=False):
    """A time as HH:MM (or HH:MM:SS) in the website's time zone."""
    return timezone.localtime(value).strftime("%H:%M:%S" if seconds else "%H:%M")


def _seconds_left(deadline, now):
    return max(0, int((deadline - now).total_seconds())) if deadline else 0


def _alert_row(alert, now):
    return {
        "id": alert.pk,
        "site_id": alert.site_id,
        "site": alert.site_name,
        "zone": alert.zone_name,
        "camera": alert.camera or None,
        "nearest_camera": alert.nearest_camera or None,
        # Live picture from the camera that raised the alert (None if it uploads none).
        "camera_feed": camera_feed(alert.camera),
        "confidence": alert.confidence,
        "severity": alert.severity,
        "detected": _clock(alert.detected_at, seconds=True),
        "status": alert.status,
        "status_label": alert.get_status_display(),
        "guard_seconds_left": _seconds_left(alert.guard_deadline, now) if alert.status == Alert.Status.GUARD else 0,
        "note": alert.note or alert.verdict_label or "",
    }


def _alerts_at(site_ids):
    """Live alerts plus alerts from the last RECENT_HOURS at these sites, newest first."""
    now = timezone.now()
    recent = now - timedelta(hours=RECENT_HOURS)
    query = (
        Alert.objects.filter(site_id__in=site_ids)
        .filter(Q(status__in=LIVE_ALERT_STATUSES) | Q(updated_at__gte=recent))
        .order_by("-detected_at")[:MAX_ROWS]
    )
    return [_alert_row(alert, now) for alert in query]


def _incident_row(incident, user=None):
    hazards = [
        {"material": h.material, "hazard_class": h.hazard_class, "quantity": h.quantity, "zone": h.zone_name}
        for h in incident.hazards.all()
    ]
    user_id = getattr(user, "pk", None)
    updates = [
        {
            "id": u.pk, "time": _clock(u.created_at), "author": display_name(u.author), "text": u.message,
            # Whether the signed-in user has acknowledged this update ("I have read it").
            "acknowledged": any(ack.user_id == user_id for ack in u.acknowledgements.all()),
            "mine": u.author_id == user_id,
        }
        for u in incident.recent_updates[:UPDATES_PER_INCIDENT]
    ]
    alert = incident.alert
    return {
        "id": incident.pk,
        "site": incident.site_name,
        "type": incident.incident_type,
        "zone": incident.zone_name,
        "severity": incident.severity,
        "spreading": incident.spreading,
        "started_at": incident.created_at.isoformat(),
        "source": source_label(incident.source),
        "exits": incident.exits or (incident.site.guard_post if incident.site_id else ""),
        "lat": incident.lat,
        "lng": incident.lng,
        "hazards": hazards,
        "updates": updates,
        # What the camera saw when the alert was raised.
        "has_alert": alert is not None,
        "camera": (alert.camera or None) if alert else None,
        "confidence": alert.confidence if alert else None,
        # Live pictures from the site's cameras, the alert's camera first.
        "camera_feeds": camera_feeds(
            incident.site.devices.all() if incident.site_id else [],
            first=alert.camera if alert else None,
        ),
        "floor_plan_url": floor_plan_url(incident.site) if incident.site_id else "",
        "closed": incident.status == Incident.Status.CLOSED,
        "outcome": incident.get_closeout_outcome_display() if incident.closeout_outcome else None,
    }


def station_incidents(station_id, user=None):
    """Active incidents and those closed in the last RECENT_HOURS at one station."""
    recent = timezone.now() - timedelta(hours=RECENT_HOURS)
    updates = (
        IncidentUpdate.objects.select_related("author").prefetch_related("acknowledgements")
        .order_by("-created_at", "-id")
    )
    query = (
        Incident.objects.filter(station_id=station_id)
        .filter(Q(status=Incident.Status.ACTIVE) | Q(closed_at__gte=recent))
        .select_related("site", "alert")
        .prefetch_related("hazards", "site__devices__zone", Prefetch("updates", queryset=updates, to_attr="recent_updates"))
        .order_by("-created_at")[:MAX_ROWS]
    )
    return [_incident_row(incident, user) for incident in query]


def app_state(user):
    """The whole state reply for one signed-in user (see the module notes)."""
    role = app_role(user)
    state = {"user": user_summary(user), "server_time": timezone.now().isoformat()}
    if role == "guard":
        sites = guard_site_cards(user)
        site_ids = Site.objects.all().values_list("pk", flat=True) if user.is_superuser else guarded_site_ids(user)
        state |= {"sites": sites, "alerts": _alerts_at(site_ids)}
    elif role == "owner":
        sites = site_cards(user)
        site_ids = managed_sites(Site.objects.all(), user).values_list("pk", flat=True)
        state |= {"sites": sites, "alerts": _alerts_at(site_ids)}
    elif role in ("officer", "firefighter"):
        station = user_station(user)  # PermissionDenied when not linked to a station yet
        state |= {
            "station": station_summary(station),
            "incidents": station_incidents(station.pk, user),
            "teams": station_teams(station.pk),
        }
    if role in ("guard", "owner", "officer"):
        state["chats"] = conversations_with_messages(user, MESSAGES_IN_APP)
    return state
