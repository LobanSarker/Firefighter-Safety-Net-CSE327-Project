"""Entry point for data coming from real hardware.

The ESP32-CAM is connected: its picture uploads (devices/api.py, frames.py) record its
heartbeat here. A DS18B20 temperature sensor wired to the same board sends its reading
with each picture (X-Temperature-C header); api.py saves it here, every few seconds, on
the heat sensor in the camera's zone (CAM-2-1 → HS-2-1). Other zones still show the
seed data. The monitoring screens already read the same fields, so new readings appear
there with no other changes.

What is still not built:
  1. A heat rule: when a reading crosses a threshold on its own, create an Alert so the
     control room sees it (the alert workflow itself is already in alerts/). Today a
     high reading only matters together with the camera's AI (alerts/rules.py).
  2. Optional: a reading-history table if graphs over time are wanted; today only the
     latest value is kept on Zone.temperature.
"""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from ..models import Device

# The DS18B20 sensor measures from -55 °C to +125 °C; anything outside is a wiring fault.
SENSOR_MIN_C = -55.0
SENSOR_MAX_C = 125.0


@transaction.atomic
def record_reading(device_identifier, *, temperature_c=None, at=None):
    """Store one report from a device and return the updated Device.

    device_identifier  the device's identifier, e.g. "HS-4-12"
    temperature_c      the measured temperature, for heat sensors; None for a plain heartbeat
    at                 when the board took the reading; defaults to now

    Every report marks the device online and updates its "last seen" time. A heat
    sensor's temperature is saved on its zone, which is what the screens show.
    Raises Device.DoesNotExist for an unknown identifier and ValidationError for a
    reading that cannot be right.
    """
    device = (
        Device.objects.select_for_update(of=("self",))
        .select_related("zone")
        .get(identifier=device_identifier)
    )
    at = at or timezone.now()

    if temperature_c is not None:
        if device.kind != Device.Kind.HEAT_SENSOR:
            raise ValidationError("Only heat sensors report temperatures.")
        if not SENSOR_MIN_C <= temperature_c <= SENSOR_MAX_C:
            raise ValidationError(f"Temperature {temperature_c} °C is outside the sensor's range.")

    device.online = True
    device.last_seen = at
    device.save(update_fields=["online", "last_seen"])

    if device.zone_id:
        zone = device.zone
        # Any report proves the zone is reachable again (health_status shows a device
        # as offline while its zone is marked offline).
        zone.offline = False
        fields = ["offline"]
        if temperature_c is not None:
            zone.temperature = temperature_c
            zone.simulated = False  # a real measurement replaces the demo value
            fields += ["temperature", "simulated"]
        zone.save(update_fields=fields)
    return device
