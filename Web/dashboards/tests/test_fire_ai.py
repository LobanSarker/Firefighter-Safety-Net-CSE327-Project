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
from ..alerts.deadlines import process_alert_deadlines
from ..devices import fire_ai
from ..models import Alert, AuditEvent, Device

JPEG = b"\xff\xd8\xff\xe0" + b"picture" * 50 + b"\xff\xd9"
KEY = "test-camera-key-123"
FRAME_DIR = tempfile.mkdtemp(prefix="fsn-test-ai-")

# Fixed results for the alert rules. The rules are the same for both models; only the
# thresholds differ, and these numbers use the YOLO ones (min 0.4, instant 0.5).
FIRE = {"fire": 0.82, "smoke": 0.30, "box": [0.25, 0.30, 0.55, 0.80], "label": "fire"}
SMOKE = {"fire": 0.0, "smoke": 0.71, "box": [0.1, 0.1, 0.9, 0.6], "label": "smoke"}
# Fire the model is not sure about: counts for the 3-of-5 rule, but is not instant.
WEAK_FIRE = {"fire": 0.45, "smoke": 0.0, "box": [0.25, 0.30, 0.55, 0.80], "label": "fire"}
CLEAR = {"fire": 0.05, "smoke": 0.12, "box": None, "label": ""}


@override_settings(
    DEBUG=True, SECURE_SSL_REDIRECT=False, PROCESS_DEADLINES_ON_REQUEST=False,
    CAMERA_TOKENS={"CAM-2-1": KEY},
    FIRE_AI_ENABLED=True, FIRE_AI_IN_BACKGROUND=False, FIRE_AI_EVERY_SECONDS=3, FIRE_AI_KIND="yolo",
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

    def test_ai_alert_waits_for_the_operator_and_never_escalates_by_itself(self):
        self.run_checks(FIRE)
        alert = self.ai_alerts().get()
        # An hour later, with nobody pressing anything, the alert is still waiting.
        process_alert_deadlines(now=timezone.now() + timedelta(hours=1))
        alert.refresh_from_db()
        self.assertEqual(alert.status, Alert.Status.PENDING)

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
        self.assertNotContains(page, "data-camera-ai-box")
        link = page.content.decode().split('data-camera-ai="', 1)[1].split('"', 1)[0]

        self.client.logout()  # the signed link is the permission, as for the picture
        self.assertEqual(self.client.get(link).json(), {"state": "waiting"})
        self.run_checks(FIRE)
        status = self.client.get(link).json()
        self.assertEqual(status["state"], "fire")
        self.assertNotIn("box", status)  # the page shows no box around the fire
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

    def test_resnet_uses_its_own_thresholds(self):
        # Fire between ResNet's "min" and "instant": it counts, but does not alert at once.
        limits = fire_ai.THRESHOLDS["resnet"]
        unsure = {**WEAK_FIRE, "fire": round((limits["min"] + limits["instant"]) / 2, 3)}
        with self.settings(FIRE_AI_KIND="resnet"):
            self.run_checks(unsure, unsure)
            self.assertFalse(self.ai_alerts().exists())
            self.run_checks(unsure)
        self.assertIn("in 3 of the last 3 checks", self.ai_alerts().get().note)


def _opencv_installed():
    try:
        import cv2  # noqa: F401
    except ImportError:
        return False
    return True


def _picture(width=640, height=480, colour=(0, 0, 0)):
    """A plain picture (BGR colour), the same size as the ESP32-CAM's."""
    import numpy as np
    return np.full((height, width, 3), colour, np.uint8)


def _jpeg(picture):
    import cv2
    return cv2.imencode(".jpg", picture)[1].tobytes()


class FakeNet:
    """Stands in for the OpenCV network: remembers its input and returns a fixed output."""

    def __init__(self, output):
        self.output = output
        self.blob = None

    def setInput(self, blob):  # noqa: N802 - OpenCV's name
        self.blob = blob

    def forward(self):
        return self.output


@skipUnless(_opencv_installed(), "needs OpenCV")
class FireAiViewTests(SimpleTestCase):
    """detect() with a fake network: how each model's output becomes a result."""

    def detect_with(self, output, picture=None):
        """detect() on the picture, with the network returning output; also returns the network."""
        import numpy as np
        net = FakeNet(np.asarray(output, np.float32))
        with mock.patch.object(fire_ai, "_load_model", return_value=net):
            result = fire_ai.detect(_jpeg(picture if picture is not None else _picture()))
        return result, net

    @override_settings(FIRE_AI_KIND="resnet")
    def test_resnet_box_is_the_quarter_where_it_saw_fire(self):
        # Rows: whole picture, top left, top right, bottom left, bottom right; [smoke, fire].
        result, net = self.detect_with([[0.1, 0.3], [0.0, 0.1], [0.0, 0.1], [0.2, 0.1], [0.1, 0.9]])
        self.assertEqual(net.blob.shape, (5, 3, 224, 224))
        self.assertEqual(result, {"fire": 0.9, "smoke": 0.2, "box": [0.4, 0.4, 1.0, 1.0], "label": "fire"})

    @override_settings(FIRE_AI_KIND="resnet")
    def test_resnet_box_for_smoke_uses_the_smoke_scores(self):
        result, _ = self.detect_with([[0.9, 0.1], [0.95, 0.0], [0.2, 0.0], [0.1, 0.0], [0.1, 0.2]])
        self.assertEqual(result["label"], "smoke")
        self.assertEqual(result["smoke"], 0.95)
        self.assertEqual(result["box"], [0.0, 0.0, 0.6, 0.6])  # top left

    @override_settings(FIRE_AI_KIND="resnet")
    def test_resnet_needs_to_be_very_sure_about_smoke(self):
        # Bright light can look like smoke to the ResNet, so smoke has its own, higher level.
        smoke_level = fire_ai.THRESHOLDS["resnet"]["smoke"]
        result, _ = self.detect_with([[smoke_level - 0.05, 0.1]] * 5)
        self.assertEqual(result["label"], "")
        self.assertFalse(fire_ai.sees_fire(result))

    @override_settings(FIRE_AI_KIND="resnet")
    def test_resnet_sees_nothing_when_all_views_are_low(self):
        result, _ = self.detect_with([[0.1, 0.2]] * 5)
        self.assertEqual(result, {"fire": 0.2, "smoke": 0.1, "box": None, "label": ""})
        self.assertFalse(fire_ai.sees_fire(result))

    @override_settings(FIRE_AI_KIND="resnet")
    def test_resnet_views_are_the_whole_picture_and_four_quarters_in_rgb(self):
        # A red patch in the bottom-right corner, outside the other three quarters
        # (they end at 60% of the width or height).
        picture = _picture()
        picture[300:, 400:] = (0, 0, 255)  # BGR red, from 62% down and 62% across
        _, net = self.detect_with([[0.0, 0.0]] * 5, picture)
        red = net.blob[:, 0]  # channel 0 is red: the model gets RGB
        blue = net.blob[:, 2]
        self.assertTrue(0 <= net.blob.min() and net.blob.max() <= 1)  # colours 0..1
        has_red = [bool(red[view].max() > 0.5) for view in range(5)]
        self.assertEqual(has_red, [True, False, False, False, True])  # whole picture and bottom right
        self.assertLess(float(blue.max()), 0.1)

    @override_settings(FIRE_AI_KIND="yolo")
    def test_yolo_setting_still_uses_the_yolo_model(self):
        import numpy as np
        # One YOLO candidate box in IMAGE_SIZE pixels: centre (240, 240), 96 x 96,
        # smoke 0.1, fire 0.9. Output shape [1, 6, boxes].
        output = np.array([[240, 240, 96, 96, 0.1, 0.9]], np.float32).T[np.newaxis]
        result, net = self.detect_with(output)
        self.assertEqual(net.blob.shape, (1, 3, fire_ai.IMAGE_SIZE, fire_ai.IMAGE_SIZE))
        self.assertEqual((result["fire"], result["smoke"], result["label"]), (0.9, 0.0, "fire"))
        # The 640 x 480 picture was shrunk to 480 x 360 and padded by 60 above and below.
        self.assertEqual(result["box"], [0.4, 0.3667, 0.6, 0.6333])


# The real models on real pictures. Each model is tested when its file is in AI/weights/.
WEIGHTS = Path(settings.BASE_DIR).parent / "AI" / "weights"
YOLO_MODEL = WEIGHTS / settings.FIRE_AI_DEFAULT_FILES["yolo"]
RESNET_MODEL = WEIGHTS / settings.FIRE_AI_DEFAULT_FILES["resnet"]
FIRE_PICTURES = Path(settings.BASE_DIR).parent / "AI" / "results" / "val_batch0_labels.jpg"


class RealModelChecks:
    """The same checks for both models (mixed into the two classes below)."""

    def test_model_finds_fire_or_smoke_in_the_validation_pictures(self):
        result = fire_ai.detect(FIRE_PICTURES.read_bytes())
        self.assertTrue(fire_ai.sees_fire(result), result)
        self.assertIsNotNone(result["box"])
        self.assertTrue(all(0 <= v <= 1 for v in result["box"]))

    def test_model_sees_nothing_in_a_plain_wall(self):
        result = fire_ai.detect(_jpeg(_picture(colour=(180, 190, 200))))
        self.assertFalse(fire_ai.sees_fire(result), result)
        self.assertIsNone(result["box"])


@skipUnless(YOLO_MODEL.exists() and FIRE_PICTURES.exists() and _opencv_installed(),
            "needs AI/weights/best.onnx, AI/results/val_batch0_labels.jpg and OpenCV")
@override_settings(FIRE_AI_ENABLED=True, FIRE_AI_KIND="yolo", FIRE_AI_MODEL=str(YOLO_MODEL))
class YoloModelTests(RealModelChecks, SimpleTestCase):
    """The real YOLO model on real pictures."""


@skipUnless(RESNET_MODEL.exists() and FIRE_PICTURES.exists() and _opencv_installed(),
            "needs AI/weights/fire_resnet18.onnx (not trained yet), AI/results/val_batch0_labels.jpg and OpenCV")
@override_settings(FIRE_AI_ENABLED=True, FIRE_AI_KIND="resnet", FIRE_AI_MODEL=str(RESNET_MODEL))
class ResnetModelTests(RealModelChecks, SimpleTestCase):
    """The real ResNet model on real pictures."""
