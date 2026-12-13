"""The hardware entry point (devices/readings.py) and device health rules."""
from datetime import timedelta

from django.core.exceptions import ValidationError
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
            site=self.site, name="Store", ignition=1, fuel=1, people=1, value=1,
            temperature=30.0, offline=True, simulated=True,
        )
        self.sensor = Device.objects.create(
            site=self.site, zone=self.zone, identifier="HS-9-1", kind=Device.Kind.HEAT_SENSOR, online=False,
        )
        self.camera = Device.objects.create(site=self.site, zone=self.zone, identifier="CAM-9-1", kind=Device.Kind.CAMERA)

    def test_temperature_reading_updates_the_zone_and_marks_the_sensor_online(self):
        at = timezone.now()
        record_reading("HS-9-1", temperature_c=47.5, at=at)
        self.sensor.refresh_from_db()
        self.zone.refresh_from_db()
        self.assertTrue(self.sensor.online)
        self.assertEqual(self.sensor.last_seen, at)
        self.assertEqual(self.zone.temperature, 47.5)
        self.assertFalse(self.zone.offline)
        self.assertFalse(self.zone.simulated)
        # The monitoring screens read the new value straight away.
        reading = live_readings(self.site)["sensors"][0]
        self.assertEqual((reading["temperature"], reading["health"]), (47.5, "online"))

    def test_heartbeat_without_temperature_keeps_the_last_value(self):
        record_reading("CAM-9-1")
        self.camera.refresh_from_db()
        self.zone.refresh_from_db()
        self.assertIsNotNone(self.camera.last_seen)
        self.assertEqual(self.zone.temperature, 30.0)
        self.assertTrue(self.zone.simulated)  # no real measurement yet
        # The heartbeat alone brings the camera back online on the monitoring screens.
        self.assertFalse(self.zone.offline)
        health = {row["id"]: row["health"] for row in live_readings(self.site)["devices"]}
        self.assertEqual(health[self.camera.pk], "online")

    def test_impossible_or_misdirected_readings_are_rejected(self):
        with self.assertRaises(ValidationError):
            record_reading("HS-9-1", temperature_c=400)
        with self.assertRaises(ValidationError):
            record_reading("CAM-9-1", temperature_c=40)
        with self.assertRaises(Device.DoesNotExist):
            record_reading("NOPE-1", temperature_c=40)
        self.sensor.refresh_from_db()
        self.assertFalse(self.sensor.online)  # nothing was saved by the failed calls


class HealthStatusTests(TestCase):
    def test_online_stale_and_offline(self):
        site = Site.objects.create(name="S", site_type="Shop", address="A", lat=1, lng=1)
        zone = Zone.objects.create(site=site, name="Z", ignition=1, fuel=1, people=1, value=1)
        now = timezone.now()
        device = Device(site=site, zone=zone, identifier="D", kind=Device.Kind.HEAT_SENSOR, last_seen=now)
        self.assertEqual(health_status(device, now), "online")
        device.last_seen = now - DEVICE_STALE_AFTER - timedelta(seconds=1)
        self.assertEqual(health_status(device, now), "stale")
        device.last_seen = None
        self.assertEqual(health_status(device, now), "stale")
        device.online = False
        self.assertEqual(health_status(device, now), "offline")
