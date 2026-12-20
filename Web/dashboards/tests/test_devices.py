"""The hardware entry point (devices/readings.py) and device health rules."""
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from ..devices.queries import live_readings
from ..devices.readings import record_reading
from ..devices.rules import DEVICE_STALE_AFTER, health_status
from ..models import Device, Site, Zone


class RecordReadingTests(TestCase):
    def setUp(self):
        self.site = Site.objects.create(name="Lab", site_type="School", address="Dhaka", lat=23.7, lng=90.4)
        self.zone = Zone.objects.create(
            site=self.site, name="Store", ignition=1, fuel=1, people=1, value=1, offline=True,
        )
        self.camera = Device.objects.create(
            site=self.site, zone=self.zone, identifier="CAM-9-1", kind=Device.Kind.CAMERA, online=False,
        )

    def test_heartbeat_marks_the_camera_and_its_zone_online(self):
        at = timezone.now()
        record_reading("CAM-9-1", at=at)
        self.camera.refresh_from_db()
        self.zone.refresh_from_db()
        self.assertTrue(self.camera.online)
        self.assertEqual(self.camera.last_seen, at)
        self.assertFalse(self.zone.offline)
        # The monitoring screens show the camera online straight away.
        self.assertEqual(live_readings(self.site), {
            "devices": [{"id": self.camera.pk, "health": "online", "last_seen": timezone.localtime(at).isoformat()}],
        })

    def test_unknown_device_is_rejected_and_nothing_is_saved(self):
        with self.assertRaises(Device.DoesNotExist):
            record_reading("NOPE-1")
        self.camera.refresh_from_db()
        self.assertFalse(self.camera.online)


class HealthStatusTests(TestCase):
    def test_online_stale_and_offline(self):
        site = Site.objects.create(name="S", site_type="Shop", address="A", lat=1, lng=1)
        zone = Zone.objects.create(site=site, name="Z", ignition=1, fuel=1, people=1, value=1)
        now = timezone.now()
        device = Device(site=site, zone=zone, identifier="D", kind=Device.Kind.CAMERA, last_seen=now)
        self.assertEqual(health_status(device, now), "online")
        device.last_seen = now - DEVICE_STALE_AFTER - timedelta(seconds=1)
        self.assertEqual(health_status(device, now), "stale")
        device.last_seen = None
        self.assertEqual(health_status(device, now), "stale")
        device.online = False
        self.assertEqual(health_status(device, now), "offline")
