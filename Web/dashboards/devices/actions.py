"""Changes to devices made from the website (not from hardware; see readings.py).

Called by: sites/actions.py (new zones) and sites/views.py (owner's site page forms).
Each function saves its change and writes the audit log in one transaction.
"""
from django.db import transaction

from ..core import audit
from ..models import Device, DeviceMaintenance


def add_zone_devices(site, zone, *, with_camera):
    """Install the devices a new zone gets: always a heat sensor, plus a camera if asked.

    Identifiers look like HS-<site id>-<zone id> and CAM-<site id>-<zone id>.
    """
    Device.objects.create(site=site, zone=zone, identifier=f"HS-{site.pk}-{zone.pk}", kind=Device.Kind.HEAT_SENSOR)
    if with_camera:
        Device.objects.create(site=site, zone=zone, identifier=f"CAM-{site.pk}-{zone.pk}", kind=Device.Kind.CAMERA)


@transaction.atomic
def log_maintenance(site, actor, *, device, kind, notes):
    """Save an inspection/repair record for a device at `site`."""
    record = DeviceMaintenance.objects.create(device=device, performed_by=actor, kind=kind, notes=notes)
    audit.record(
        "device_maintenance_logged", actor=actor, site=site,
        details={"device": device.identifier, "kind": record.get_kind_display(), "notes": notes},
    )
    return record


@transaction.atomic
def configure_camera_stream(site, actor, *, device, stream_url, stream_type):
    """Save the browser stream address of a camera at `site` (empty URL removes it)."""
    device.stream_url = stream_url
    device.stream_type = stream_type
    device.save(update_fields=["stream_url", "stream_type"])
    audit.record(
        "camera_stream_configured", actor=actor, site=site,
        details={"device_id": device.pk, "configured": bool(stream_url), "stream_type": stream_type},
    )
    return device
