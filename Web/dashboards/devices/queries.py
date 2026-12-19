"""Read device data for pages and the live-readings JSON. Never changes data.

Callers must already have checked that the user may see the site (core/access.py).
"""
from django.utils import timezone

from ..models import Device, DeviceMaintenance
from .rules import health_status


def with_health(devices):
    """Attach `device.health_status` to every device in the list and return the list."""
    now = timezone.now()
    for device in devices:
        device.health_status = health_status(device, now)
    return devices


def split_by_kind(devices):
    """Return (cameras, heat_sensors) from a list of devices, keeping their order."""
    cameras = [device for device in devices if device.kind == Device.Kind.CAMERA]
    heat_sensors = [device for device in devices if device.kind == Device.Kind.HEAT_SENSOR]
    return cameras, heat_sensors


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


def site_heat_sensors(site_id):
    """Heat sensors at a site, with health (their reading is on device.zone.temperature)."""
    return _site_devices(site_id, Device.Kind.HEAT_SENSOR)


def zone_heat_sensor_identifier(camera_identifier):
    """The heat sensor in the same zone as this camera, e.g. "HS-2-1" for "CAM-2-1".

    The ESP32-CAM board carries the zone's DS18B20 temperature sensor, so the temperature
    it sends with its pictures belongs to this heat sensor. None when the zone has none.
    """
    return (
        Device.objects.filter(
            kind=Device.Kind.HEAT_SENSOR,
            zone__isnull=False,
            zone__devices__identifier=camera_identifier,
            zone__devices__kind=Device.Kind.CAMERA,
        )
        .order_by("identifier")
        .values_list("identifier", flat=True)
        .first()
    )


def maintenance_history(site_id, limit=20):
    """The most recent maintenance records for one site's devices."""
    return DeviceMaintenance.objects.filter(
        device__site_id=site_id,
    ).select_related("device", "performed_by").order_by("-performed_at", "-id")[:limit]


def _iso_time(value):
    return timezone.localtime(value).isoformat() if value else None


def live_readings(site):
    """The JSON the monitoring screens poll every few seconds.

    {"devices": [...health of every camera and sensor...],
     "sensors": [...latest temperature of every heat sensor...]}
    """
    now = timezone.now()
    devices = list(
        Device.objects.filter(site=site, kind__in=(Device.Kind.CAMERA, Device.Kind.HEAT_SENSOR))
        .select_related("zone").order_by("identifier")
    )
    device_rows = []
    sensor_rows = []
    for device in devices:
        health = health_status(device, now)
        device_rows.append({"id": device.pk, "health": health, "last_seen": _iso_time(device.last_seen)})
        if device.kind == Device.Kind.HEAT_SENSOR:
            sensor_rows.append({
                "id": device.pk,
                "health": health,
                "online": health == "online",
                "temperature": device.zone.temperature if device.zone_id else None,
                "last_seen": _iso_time(device.last_seen),
                "simulated": device.zone.simulated if device.zone_id else False,
            })
    return {"devices": device_rows, "sensors": sensor_rows}
