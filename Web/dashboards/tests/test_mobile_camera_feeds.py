"""The mobile app shows the live camera picture: signed links in the state reply."""
import shutil
import tempfile
from io import StringIO

from django.core.cache import cache, caches
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from ..models import Alert, Device, Incident

JPEG = b"\xff\xd8\xff\xe0" + b"picture" * 50 + b"\xff\xd9"
KEY = "test-camera-key-123"
FRAME_DIR = tempfile.mkdtemp(prefix="fsn-test-feeds-")


@override_settings(
    DEBUG=True, SECURE_SSL_REDIRECT=False, PROCESS_DEADLINES_ON_REQUEST=False,
    CAMERA_TOKENS={"CAM-2-1": KEY}, FIRE_AI_ENABLED=False,
    CACHES={
        "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
        "camera_frames": {"BACKEND": "django.core.cache.backends.filebased.FileBasedCache", "LOCATION": FRAME_DIR},
    },
)
class MobileCameraFeedTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo_data", verbosity=0, stdout=StringIO())
        call_command("setup_demo_accounts", stdout=StringIO())
        cls.camera = Device.objects.get(identifier="CAM-2-1")

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(FRAME_DIR, ignore_errors=True)

    def setUp(self):
        cache.clear()
        caches["camera_frames"].clear()

    def state(self, username):
        response = self.client.post(
            reverse("dashboards:api_mobile_login"),
            {"username": username, "password": "demo1234", "device": "Test phone"},
            content_type="application/json",
        )
        app = Client(HTTP_AUTHORIZATION=f"Bearer {response.json()['token']}")
        return app.get(reverse("dashboards:api_mobile_state")).json()

    def upload(self):
        return self.client.post(
            reverse("dashboards:api_camera_upload_frame", args=["CAM-2-1"]),
            data=JPEG, content_type="image/jpeg", HTTP_X_DEVICE_TOKEN=KEY,
        )

    def site_feeds(self, state):
        return {feed["identifier"]: feed for site in state["sites"] for feed in site["cameras"]}

    def test_owner_gets_a_working_link_to_the_live_picture(self):
        state = self.state("owner")
        feed = self.site_feeds(state)["CAM-2-1"]
        self.assertEqual(feed["zone"], self.camera.zone.name if self.camera.zone_id else "")
        self.assertIn(feed["health"], ("online", "stale", "offline"))
        self.assertEqual(self.client.get(feed["frame_url"]).status_code, 404)  # nothing sent yet
        self.assertEqual(self.upload().status_code, 204)
        picture = self.client.get(feed["frame_url"])
        self.assertEqual(picture.status_code, 200)
        self.assertEqual(picture.content, JPEG)
        self.assertEqual(self.client.get(feed["ai_url"]).json()["state"], "off")

    def test_cameras_without_a_key_get_no_link(self):
        state = self.state("owner")
        cameras = Device.objects.filter(site_id__in=[s["id"] for s in state["sites"]], kind=Device.Kind.CAMERA)
        self.assertGreater(cameras.count(), 1)
        self.assertEqual(set(self.site_feeds(state)), {"CAM-2-1"})
        with override_settings(CAMERA_TOKENS={}):
            self.assertEqual(self.site_feeds(self.state("owner")), {})

    def test_guard_alert_and_station_incident_carry_the_feed(self):
        site = self.camera.site                      # Karim Traders Godown: the guard's site
        alert = Alert.objects.filter(status=Alert.Status.GUARD).first()
        Alert.objects.filter(pk=alert.pk).update(site=site, camera="CAM-2-1")
        row = next(a for a in self.state("guard")["alerts"] if a["id"] == alert.pk)
        self.assertEqual(row["camera_feed"]["identifier"], "CAM-2-1")

        incident = Incident.objects.get(site=site, status=Incident.Status.ACTIVE)  # at the officer's station
        Alert.objects.filter(pk=incident.alert_id).update(camera="CAM-2-1")
        for username in ("officer", "firefighter"):
            with self.subTest(role=username):
                rows = {r["id"]: r for r in self.state(username)["incidents"]}
                self.assertEqual(rows[incident.pk]["camera_feeds"][0]["identifier"], "CAM-2-1")
        # A camera with no key: the alert row says so with None, and the app draws no picture.
        Alert.objects.filter(pk=alert.pk).update(camera="CAM-LPG-01")
        row = next(a for a in self.state("guard")["alerts"] if a["id"] == alert.pk)
        self.assertIsNone(row["camera_feed"])

    def test_a_forged_link_shows_nothing(self):
        self.upload()
        self.assertEqual(self.client.get(reverse("dashboards:camera_frame", args=["forged"])).status_code, 404)
