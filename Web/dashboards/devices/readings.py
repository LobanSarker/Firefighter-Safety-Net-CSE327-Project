"""Entry point for data coming from real hardware.

The ESP32-CAM is connected: its picture uploads (devices/api.py, frames.py) record its
heartbeat here, about every 30 seconds. The monitoring screens read the same fields,
so a camera shows as online there with no other changes. Fire is detected by the
camera's AI only (devices/fire_ai.py); there are no temperature sensors.
"""
from django.db import transaction
from django.utils import timezone

from ..models import Device


@transaction.atomic
def record_reading(device_identifier, *, at=None):
    """Store one heartbeat from a device and return the updated Device.

    device_identifier  the device's identifier, e.g. "CAM-4-12"
    at                 when the device reported; defaults to now

    Every report marks the device online and updates its "last seen" time, and marks
    its zone as reachable again. Raises Device.DoesNotExist for an unknown identifier.
    """
    device = (
        Device.objects.select_for_update(of=("self",))
        .select_related("zone")
        .get(identifier=device_identifier)
    )
    device.online = True
    device.last_seen = at or timezone.now()
    device.save(update_fields=["online", "last_seen"])

    if device.zone_id:
        # Any report proves the zone is reachable again (health_status shows a device
        # as offline while its zone is marked offline).
        device.zone.offline = False
        device.zone.save(update_fields=["offline"])
    return device
