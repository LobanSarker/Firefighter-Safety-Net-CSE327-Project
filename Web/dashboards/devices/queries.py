"""Read device data for pages and the live-readings JSON. Never changes data.

Callers must already have checked that the user may see the site (core/access.py).
"""
from django.urls import reverse
from django.utils import timezone

from ..models import Device, DeviceMaintenance
from . import frames
from .rules import health_status


def with_health(devices):
    """Attach `device.health_status` to every device in the list and return the list."""
    now = timezone.now()
    for device in devices:
        device.health_status = health_status(device, now)
    return devices


def cameras_only(devices):
    """The cameras from a list of devices, keeping their order."""
    return [device for device in devices if device.kind == Device.Kind.CAMERA]


def _site_devices(site_id, kind=None):
    query = Device.objects.filter(site_id=site_id).select_related("zone").order_by("identifier")
    if kind is not None:
        query = query.filter(kind=kind)
    return with_health(list(query))


def site_devices(site_id):
    """Every device at a site, with health, for the maintenance table."""
    return _site_devices(site_id)


def site_cameras(site_id):
    """Cameras at a site, with their browser stream settings and health."""
    return _site_devices(site_id, Device.Kind.CAMERA)


def maintenance_history(site_id, limit=20):
    """The most recent maintenance records for one site's devices."""
    return DeviceMaintenance.objects.filter(
        device__site_id=site_id,
    ).select_related("device", "performed_by").order_by("-performed_at", "-id")[:limit]


def _iso_time(value):
    return timezone.localtime(value).isoformat() if value else None


def live_readings(site):
    """The JSON the monitoring screens poll every few seconds.

    {"devices": [{"id", "health", "last_seen"}, ...]}, one row per camera.
    """
    now = timezone.now()
    cameras = Device.objects.filter(site=site, kind=Device.Kind.CAMERA).order_by("identifier")
    return {
        "devices": [
            {"id": camera.pk, "health": health_status(camera, now), "last_seen": _iso_time(camera.last_seen)}
            for camera in cameras
        ],
    }


# ---------------------------------------------------------------------------
# Live pictures for the mobile app (cameras that upload them: the ESP32-CAM)
# ---------------------------------------------------------------------------

def camera_feed(identifier):
    """Signed links to one camera's newest picture and AI check, or None when it uploads none.

    The token in each link is the permission to watch (see frames.py), so only call this
    for a camera at a site the user may already see. Links stop working after
    frames.VIEW_LINK_HOURS; the app gets fresh ones every time it polls its state.
    """
    if not identifier or not frames.uploads_pictures(identifier):
        return None
    token = frames.frame_link_token(identifier)
    return {
        "identifier": identifier,
        "frame_url": reverse("dashboards:camera_frame", args=[token]),
        "ai_url": reverse("dashboards:camera_ai_status", args=[token]),
    }


def camera_feeds(devices, first=None):
    """Feeds for the picture-uploading cameras in `devices` (with zone and health).

    `first` is a camera identifier to put at the front, e.g. the camera that raised an alert.
    """
    now = timezone.now()
    feeds = []
    for device in cameras_only(list(devices)):
        feed = camera_feed(device.identifier)
        if feed is None:
            continue
        feed["zone"] = device.zone.name if device.zone_id else ""
        feed["health"] = health_status(device, now)
        feeds.append(feed)
    feeds.sort(key=lambda feed: feed["identifier"] != first)
    return feeds
