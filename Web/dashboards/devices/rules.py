"""Device health rules (plain logic, no database writes)."""
from datetime import timedelta

from django.utils import timezone

# A device that has not reported for this long is shown as "stale".
DEVICE_STALE_AFTER = timedelta(minutes=15)


def health_status(device, now=None):
    """Classify a device as "online", "stale" or "offline".

    offline  the device or its zone is marked offline
    stale    it never reported, or its last report is older than DEVICE_STALE_AFTER
    online   it reported recently
    """
    now = now or timezone.now()
    if not device.online or (device.zone_id and device.zone.offline):
        return "offline"
    if device.last_seen is None or device.last_seen < now - DEVICE_STALE_AFTER:
        return "stale"
    return "online"
