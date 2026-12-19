"""AI fire/smoke detection on ESP32-CAM pictures: devices/fire_ai.py and alerts/actions.raise_camera_alert."""
import shutil
import tempfile
from datetime import timedelta
from io import StringIO
from pathlib import Path
from unittest import mock, skipUnless

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import caches
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from ..alerts.actions import apply_alert_action, raise_camera_alert
from ..devices import fire_ai
from ..models import Alert, AuditEvent, Device, Zone

JPEG = b"\xff\xd8\xff\xe0" + b"picture" * 50 + b"\xff\xd9"
KEY = "test-camera-key-123"
FRAME_DIR = tempfile.mkdtemp(prefix="fsn-test-ai-")

FIRE = {"fire": 0.82, "smoke": 0.30, "box": [0.25, 0.30, 0.55, 0.80], "label": "fire"}
SMOKE = {"fire": 0.0, "smoke": 0.71, "box": [0.1, 0.1, 0.9, 0.6], "label": "smoke"}
# Fire the model is not sure about: counts for the 3-of-5 rule, but is not instant.
WEAK_FIRE = {"fire": 0.45, "smoke": 0.0, "box": [0.25, 0.30, 0.55, 0.80], "label": "fire"}
CLEAR = {"fire": 0.05, "smoke": 0.12, "box": None, "label": ""}


@override_settings(
    DEBUG=True, SECURE_SSL_REDIRECT=False, PROCESS_DEADLINES_ON_REQUEST=False,
    CAMERA_TOKENS={"CAM-2-1": KEY},
    FIRE_AI_ENABLED=True, FIRE_AI_IN_BACKGROUND=False, FIRE_AI_EVERY_SECONDS=3,
    CACHES={
        "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
        "camera_frames": {"BACKEND": "django.core.cache.backends.filebased.FileBasedCache", "LOCATION": FRAME_DIR},
    },
)
class FireAiAlertTests(TestCase):
    """The 3-of-5 rule and the alert it raises. The model itself is replaced by fixed results."""

    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo_data", verbosity=0, stdout=StringIO())
        call_command("setup_demo_accounts", stdout=StringIO())
        cls.owner = get_user_model().objects.get(username="owner")
        cls.operator = get_user_model().objects.get(username="operator")
        cls.camera = Device.objects.select_related("site", "zone").get(identifier="CAM-2-1")
        # Start without any earlier alert from this camera.
        Alert.objects.filter(camera="CAM-2-1").delete()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(FRAME_DIR, ignore_errors=True)

    def setUp(self):
        caches["camera_frames"].clear()
        # Pretend the model is loaded; detect() is replaced in each test.
        patcher = mock.patch.object(fire_ai, "_load_model", return_value=object())
        patcher.start()
        self.addCleanup(patcher.stop)
        Zone.objects.filter(pk=self.camera.zone_id).update(temperature=31.0)

    def run_checks(self, *results):
        """Check one picture per result, in order; return the last saved result."""
        saved = None
        with mock.patch.object(fire_ai, "detect", side_effect=list(results)):
            for _ in results:
                saved = fire_ai.check_frame("CAM-2-1", JPEG)
        return saved

    def ai_alerts(self):
        return Alert.objects.filter(camera="CAM-2-1")

    def test_clear_fire_raises_one_alert_for_the_operator_at_once(self):
        saved = self.run_checks(FIRE)   # a single check, 82% sure
        alert = self.ai_alerts().get()
        self.assertEqual(saved["alert_id"], alert.pk)
        self.assertEqual(alert.status, Alert.Status.PENDING)
        self.assertEqual(alert.site, self.camera.site)
        self.assertEqual(alert.site_name, "Karim Traders Godown")
        self.assertEqual(alert.zone_name, self.camera.zone.name)
        self.assertEqual(alert.severity, "High")
        self.assertEqual(alert.confidence, 0.82)
        self.assertIn("AI saw fire (82%) on camera CAM-2-1.", alert.note)
        self.assertTrue(AuditEvent.objects.filter(alert=alert, action="ai_detection").exists())

        # The fire stays in view: no second alert while the first is open.
        self.run_checks(FIRE, FIRE, FIRE)
        self.assertEqual(self.ai_alerts().count(), 1)

    def test_weak_fire_needs_three_of_five_checks(self):
        self.run_checks(WEAK_FIRE, WEAK_FIRE)
        self.assertFalse(self.ai_alerts().exists())  # 2 of 5 is not enough
        self.run_checks(WEAK_FIRE)
        alert = self.ai_alerts().get()
        self.assertIn("in 3 of the last 3 checks", alert.note)

    def test_clear_pictures_never_raise_an_alert(self):
        saved = self.run_checks(CLEAR, CLEAR, CLEAR, CLEAR, CLEAR, CLEAR)
        self.assertEqual(saved["hits"], 0)
        self.assertFalse(self.ai_alerts().exists())

    def test_one_odd_picture_is_ignored_but_three_of_five_count(self):
        self.run_checks(WEAK_FIRE, CLEAR, CLEAR, CLEAR, CLEAR, WEAK_FIRE, CLEAR)
        self.assertFalse(self.ai_alerts().exists())
        self.run_checks(SMOKE, CLEAR)
        self.assertFalse(self.ai_alerts().exists())  # smoke is never instant
        self.run_checks(SMOKE)  # the last five checks: WEAK_FIRE CLEAR SMOKE CLEAR SMOKE
        alert = self.ai_alerts().get()
        self.assertEqual(alert.severity, "Medium")  # smoke only
        self.assertIn("AI saw smoke", alert.note)

    def test_hot_zone_makes_a_camera_and_heat_alert_with_the_operator_timer(self):
        Zone.objects.filter(pk=self.camera.zone_id).update(temperature=55.0)
        self.run_checks(FIRE, FIRE, FIRE)
        alert = self.ai_alerts().get()
        self.assertEqual(alert.detection, "camera_heat")
        self.assertEqual(alert.temperature, 55.0)
        self.assertIsNotNone(alert.verification_deadline)

    def test_cool_zone_makes_a_camera_only_alert_without_a_timer(self):
        self.run_checks(FIRE, FIRE, FIRE)
        alert = self.ai_alerts().get()
        self.assertEqual(alert.detection, "camera_only")
        self.assertIsNone(alert.verification_deadline)

    def test_after_a_false_alarm_the_camera_waits_before_alerting_again(self):
        now = timezone.now()
        first = raise_camera_alert("CAM-2-1", fire_confidence=0.8, smoke_confidence=0, summary="x", now=now)
        apply_alert_action(first.pk, "false_alarm", self.operator)
        self.assertIsNone(raise_camera_alert(
            "CAM-2-1", fire_confidence=0.8, smoke_confidence=0, summary="x", now=now + timedelta(minutes=2)))
        later = raise_camera_alert(
            "CAM-2-1", fire_confidence=0.8, smoke_confidence=0, summary="x", now=now + timedelta(minutes=6))
        self.assertIsNotNone(later)

    def test_uploads_are_checked_at_most_every_few_seconds(self):
        with mock.patch.object(fire_ai, "detect", return_value=CLEAR) as detect:
            for _ in range(4):
                response = self.client.post(
                    reverse("dashboards:api_camera_upload_frame", args=["CAM-2-1"]),
                    data=JPEG, content_type="image/jpeg", HTTP_X_DEVICE_TOKEN=KEY,
                )
                self.assertEqual(response.status_code, 204)
        self.assertEqual(detect.call_count, 1)

    def test_monitoring_page_shows_the_ai_badge_with_the_latest_check(self):
        self.client.force_login(self.owner)
        page = self.client.get(reverse("dashboards:owner_site_detail", args=[self.camera.site_id]))
        self.assertContains(page, 'data-camera-ai="/api/camera-frames/', count=1)
        link = page.content.decode().split('data-camera-ai="', 1)[1].split('"', 1)[0]

        self.client.logout()  # the signed link is the permission, as for the picture
        self.assertEqual(self.client.get(link).json(), {"state": "waiting"})
        self.run_checks(FIRE)
        status = self.client.get(link).json()
        self.assertEqual(status["state"], "fire")
        self.assertEqual(status["box"], FIRE["box"])
        self.assertEqual((status["hits"], status["window"]), (1, 5))

        forged = link.replace("/api/camera-frames/", "/api/camera-frames/x")
        self.assertEqual(self.client.get(forged).status_code, 404)

    def test_only_one_web_process_runs_the_model(self):
        caches["camera_frames"].set("ai-process", -1, timeout=60)  # another process claimed it
        with mock.patch.object(fire_ai, "detect", return_value=CLEAR) as detect:
            self.assertFalse(fire_ai.check_frame_if_due("CAM-2-1", JPEG))
            caches["camera_frames"].delete("ai-process")  # that process has stopped
            self.assertTrue(fire_ai.check_frame_if_due("CAM-2-1", JPEG))
        self.assertEqual(detect.call_count, 1)

    def test_ai_switched_off_shows_no_badge_and_checks_nothing(self):
        with self.settings(FIRE_AI_ENABLED=False), mock.patch.object(fire_ai, "detect") as detect:
            self.assertFalse(fire_ai.check_frame_if_due("CAM-2-1", JPEG))
            self.assertEqual(fire_ai.ai_status("CAM-2-1"), {"state": "off"})
        detect.assert_not_called()


MODEL = Path(settings.FIRE_AI_MODEL)
FIRE_PICTURES = Path(settings.BASE_DIR).parent / "AI" / "results" / "val_batch0_labels.jpg"


def _opencv_installed():
    try:
        import cv2  # noqa: F401
    except ImportError:
        return False
    return True


@skipUnless(MODEL.exists() and FIRE_PICTURES.exists() and _opencv_installed(), "needs AI/weights/best.onnx and OpenCV")
@override_settings(FIRE_AI_ENABLED=True)
class FireAiModelTests(SimpleTestCase):
    """The real model on real pictures."""

    def test_model_finds_fire_or_smoke_in_the_validation_pictures(self):
        result = fire_ai.detect(FIRE_PICTURES.read_bytes())
        self.assertTrue(fire_ai.sees_fire(result), result)
        self.assertIsNotNone(result["box"])
        self.assertTrue(all(0 <= v <= 1 for v in result["box"]))

    def test_model_sees_nothing_in_a_plain_wall(self):
        import cv2
        import numpy as np
        wall = np.full((480, 640, 3), (180, 190, 200), np.uint8)
        result = fire_ai.detect(cv2.imencode(".jpg", wall)[1].tobytes())
        self.assertFalse(fire_ai.sees_fire(result), result)
        self.assertIsNone(result["box"])
