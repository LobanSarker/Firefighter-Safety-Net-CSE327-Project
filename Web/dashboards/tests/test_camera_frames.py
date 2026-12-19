"""Cameras that upload their own pictures (the ESP32-CAM): devices/frames.py and devices/api.py."""
import shutil
import tempfile
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import caches
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from ..devices import frames
from ..models import Device

JPEG = b"\xff\xd8\xff\xe0" + b"picture" * 50 + b"\xff\xd9"
KEY = "test-camera-key-123"
FRAME_DIR = tempfile.mkdtemp(prefix="fsn-test-frames-")


@override_settings(
    DEBUG=True, SECURE_SSL_REDIRECT=False, PROCESS_DEADLINES_ON_REQUEST=False,
    CAMERA_TOKENS={"CAM-2-1": KEY}, FIRE_AI_ENABLED=False,  # the AI has its own tests (test_fire_ai.py)
    CACHES={
        "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
        "camera_frames": {"BACKEND": "django.core.cache.backends.filebased.FileBasedCache", "LOCATION": FRAME_DIR},
    },
)
class CameraUploadTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo_data", verbosity=0, stdout=StringIO())
        call_command("setup_demo_accounts", stdout=StringIO())
        cls.owner = get_user_model().objects.get(username="owner")
        cls.camera = Device.objects.get(identifier="CAM-2-1")   # Karim Traders Godown

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(FRAME_DIR, ignore_errors=True)

    def setUp(self):
        caches["camera_frames"].clear()

    def upload(self, data=JPEG, key=KEY, identifier="CAM-2-1", **headers):
        return self.client.post(
            reverse("dashboards:api_camera_upload_frame", args=[identifier]),
            data=data, content_type="image/jpeg", HTTP_X_DEVICE_TOKEN=key, **headers,
        )

    # ---- The DS18B20 temperature sensor wired to the camera board ----

    def chemical_zone(self):
        """The camera's zone; its heat sensor is HS-2-1."""
        return Device.objects.select_related("zone").get(identifier="HS-2-1").zone

    def test_temperature_sent_with_a_picture_is_saved_on_the_zones_heat_sensor(self):
        Device.objects.filter(identifier="HS-2-1").update(online=False, last_seen=None)
        self.assertEqual(self.upload(HTTP_X_TEMPERATURE_C="27.43").status_code, 204)
        zone = self.chemical_zone()
        self.assertEqual(zone.temperature, 27.4)
        self.assertFalse(zone.simulated)
        heat_sensor = Device.objects.get(identifier="HS-2-1")
        self.assertTrue(heat_sensor.online)
        self.assertIsNotNone(heat_sensor.last_seen)

    def test_temperature_is_saved_at_most_every_few_seconds(self):
        for reading in ("30.0", "31.0", "32.0"):
            self.assertEqual(self.upload(HTTP_X_TEMPERATURE_C=reading).status_code, 204)
        self.assertEqual(self.chemical_zone().temperature, 30.0)

    def test_no_or_impossible_temperature_changes_nothing_but_the_picture_gets_through(self):
        before = self.chemical_zone().temperature
        for reading in (None, "", "hot", "nan", "200", "-127"):
            caches["camera_frames"].clear()   # make every reading "due"
            headers = {} if reading is None else {"HTTP_X_TEMPERATURE_C": reading}
            self.assertEqual(self.upload(**headers).status_code, 204)
            self.assertEqual(frames.latest_frame("CAM-2-1"), JPEG)
        self.assertEqual(self.chemical_zone().temperature, before)

    def test_camera_uploads_a_picture_and_shows_as_online(self):
        Device.objects.filter(pk=self.camera.pk).update(online=False, last_seen=None)
        self.assertEqual(self.upload().status_code, 204)
        self.assertEqual(frames.latest_frame("CAM-2-1"), JPEG)
        self.camera.refresh_from_db()
        self.assertTrue(self.camera.online)
        self.assertIsNotNone(self.camera.last_seen)

    def test_heartbeat_is_saved_at_most_every_30_seconds(self):
        with mock.patch("dashboards.devices.api.record_reading") as heartbeat:
            for _ in range(5):
                self.assertEqual(self.upload().status_code, 204)
        self.assertEqual(heartbeat.call_count, 1)

    def test_wrong_key_unknown_camera_or_bad_picture_is_refused(self):
        self.assertEqual(self.upload(key="wrong").status_code, 403)
        self.assertEqual(self.upload(key="").status_code, 403)
        self.assertEqual(self.upload(identifier="CAM-2-2").status_code, 403)   # has no key
        self.assertEqual(self.upload(data=b"not a jpeg").status_code, 400)
        self.assertEqual(self.upload(data=b"").status_code, 400)
        too_big = frames.JPEG_START + b"x" * frames.MAX_FRAME_BYTES
        self.assertEqual(self.upload(data=too_big).status_code, 400)
        self.assertIsNone(frames.latest_frame("CAM-2-1"))

    def test_owner_page_shows_the_uploaded_picture_through_a_signed_link(self):
        self.upload()
        self.client.force_login(self.owner)
        page = self.client.get(reverse("dashboards:owner_site_detail", args=[self.camera.site_id]))
        self.assertEqual(page.status_code, 200)
        link = reverse("dashboards:camera_frame", args=[frames.frame_link_token("CAM-2-1")])
        self.assertContains(page, f'data-camera-upload="{link}"')
        self.assertContains(page, "Waiting for the camera to send a picture")

        self.client.logout()   # the signed link itself is the permission
        picture = self.client.get(link)
        self.assertEqual(picture.status_code, 200)
        self.assertEqual(picture["Content-Type"], "image/jpeg")
        self.assertEqual(picture["Cache-Control"], "no-store")
        self.assertEqual(picture.content, JPEG)

    def test_guard_page_shows_it_too_and_other_cameras_are_unchanged(self):
        self.client.force_login(get_user_model().objects.get(username="guard"))
        page = self.client.get(reverse("dashboards:guard_monitoring"))
        self.assertContains(page, "data-camera-upload=", count=1)   # only CAM-2-1

    def test_forged_expired_or_silent_camera_link_is_not_found(self):
        self.assertEqual(self.client.get(reverse("dashboards:camera_frame", args=["forged"])).status_code, 404)
        link = reverse("dashboards:camera_frame", args=[frames.frame_link_token("CAM-2-1")])
        self.assertEqual(self.client.get(link).status_code, 404)   # nothing uploaded yet
        self.upload()
        with mock.patch("dashboards.devices.frames.time.time", return_value=10**10):
            self.assertIsNone(frames.latest_frame("CAM-2-1"))   # an old picture counts as silence

    def test_camera_without_a_key_uses_its_stream_settings(self):
        with self.settings(CAMERA_TOKENS={}):
            self.client.force_login(self.owner)
            page = self.client.get(reverse("dashboards:owner_site_detail", args=[self.camera.site_id]))
            self.assertNotContains(page, "data-camera-upload=")
