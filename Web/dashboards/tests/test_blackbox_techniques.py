"""Black-box test cases for the project report: six test design techniques.

Each technique has its own TestCase class below. Every test method is one test case
of the report, and its docstring starts with the case id (EP1, BVA3, DT7, ...), so a
result in the test output can be traced back to its row in the report.

    Technique                        Class                        Case ids
    -------------------------------  ---------------------------  ---------
    1. Equivalence partitioning      EquivalencePartitionTests    EP1-EP12
    2. Boundary value analysis       BoundaryValueTests           BVA1-BVA10
    3. Decision table                DecisionTableTests           DT1-DT13
    4. State transition              StateTransitionTests         ST1-ST12
    5. Error guessing                ErrorGuessingTests           EG1-EG14
    6. Orthogonal array (L9)         OrthogonalArrayTests         OA1-OA9

"Black box" means the expected results come from the rules the system promises
(alerts/rules.py, chat/rules.py, devices/fire_ai.py THRESHOLDS, the forms), not from
how the code is written inside. Most cases go through the real web API, exactly like
the browser or the mobile app would.

The AI model itself is never run here: detect() is replaced by fixed results, the same
trick tests/test_fire_ai.py uses, so the cases test our alert rules, not the network.

Run only this file:  python manage.py test dashboards.tests.test_blackbox_techniques
"""
import json
import unittest
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.cache import caches
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from ..alerts.actions import apply_alert_action
from ..alerts.deadlines import process_alert_deadlines
from ..alerts.rules import ACTIONS, GUARD_COUNTDOWN, MAX_NOTE_LENGTH, ai_severity
from ..chat.rules import MAX_MESSAGE_LENGTH, message_problem
from ..core.roles import Role
from ..devices import fire_ai, frames
from ..incidents.actions import close_incident
from ..models import (
    Alert,
    AuditEvent,
    Device,
    FireStation,
    Incident,
    OwnerProfile,
    Site,
    SiteMembership,
    Zone,
)
from ..sites.forms import SiteSubmissionForm
from ..sites.rules import is_critical_zone

S = Alert.Status

# ---------------------------------------------------------------------------
# Settings shared by every class that uses the web client or the camera.
# ---------------------------------------------------------------------------

# The camera in our test world and its secret key (a made-up test value).
CAMERA = "CAM-BB-1"
CAMERA_KEY = "blackbox-test-key"

# A tiny "JPEG": the real upload check only looks at the first bytes and the size.
JPEG = b"\xff\xd8\xff\xe0" + b"picture" * 50 + b"\xff\xd9"

WEB_SETTINGS = dict(
    DEBUG=True,
    SECURE_SSL_REDIRECT=False,
    # Guard deadlines are run by hand in the tests, never by a page request.
    PROCESS_DEADLINES_ON_REQUEST=False,
    CAMERA_TOKENS={CAMERA: CAMERA_KEY},
    # The fire AI: the default ResNet18 thresholds, checked in this thread (not in the
    # background) so the result is ready when check_frame() returns.
    FIRE_AI_KIND="resnet",
    FIRE_AI_IN_BACKGROUND=False,
    # In-memory caches: nothing is written to disk and every test starts empty.
    CACHES={
        "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
        "camera_frames": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "bb-frames"},
    },
)

# A password that passes every password rule in settings.AUTH_PASSWORD_VALIDATORS.
GOOD_PASSWORD = "Blue-Harbour-47x"


def ai_result(fire=0.0, smoke=0.0):
    """A fixed fire-AI answer, in the same shape fire_ai.detect() returns."""
    return {"fire": fire, "smoke": smoke, "box": None, "label": ""}


def zone_form(**scores):
    """The site planner form with one zone; risk scores default to 2 (a valid value)."""
    zone = {"name": "Store room", "ignition": 2, "fuel": 2, "people": 2, "value": 2}
    zone.update(scores)
    return SiteSubmissionForm({
        "name": "Test Warehouse", "site_type": "Warehouse", "camera_setup": "kit",
        "address": "Dhaka", "guard_post": "Main gate", "lat": "23.72", "lng": "90.39",
        "zones": json.dumps([zone]),
    })


class AlertWorld:
    """A small test world shared by the classes that need the database.

    Two sites with one owner each, one guard posted at site A, a duty operator,
    a fire station (needed to open an incident) and one AI camera at site A.

        site A ("own site")      owner        guard is posted here    camera CAM-BB-1
        site B ("another site")  other_owner  no guard of ours
    """

    @classmethod
    def build_world(cls):
        User = get_user_model()

        def user_with_role(username, role):
            user = User.objects.create_user(username, password=GOOD_PASSWORD)
            group, _ = Group.objects.get_or_create(name=role)
            user.groups.add(group)
            return user

        cls.operator = user_with_role("bb-operator", Role.DUTY_OPERATOR)
        cls.guard = user_with_role("bb-guard", Role.SECURITY_GUARD)
        cls.owner = user_with_role("bb-owner", Role.OWNER)
        cls.other_owner = user_with_role("bb-other-owner", Role.OWNER)

        cls.station = FireStation.objects.create(name="Test Fire Station", code="BB-1", lat=23.72, lng=90.39)
        cls.site_a = Site.objects.create(
            owner=cls.owner, name="Site A Warehouse", site_type="Warehouse", address="Dhaka",
            lat=23.72, lng=90.39, verification_status=Site.VerificationStatus.APPROVED,
        )
        cls.site_b = Site.objects.create(
            owner=cls.other_owner, name="Site B School", site_type="School", address="Dhaka",
            lat=23.73, lng=90.40, verification_status=Site.VerificationStatus.APPROVED,
        )
        # The guard works at site A only.
        SiteMembership.objects.create(site=cls.site_a, user=cls.guard, role=SiteMembership.Role.GUARD)

        cls.zone_a = Zone.objects.create(site=cls.site_a, name="Store room", ignition=2, fuel=2, people=2, value=2)
        Device.objects.create(site=cls.site_a, zone=cls.zone_a, identifier=CAMERA, kind=Device.Kind.CAMERA)

    # ---------- helpers used by the test cases ----------

    def make_alert(self, status=S.PENDING, site="own"):
        """Create an alert in `status`. site: "own" (site A), "other" (site B) or None (no site)."""
        chosen = {"own": self.site_a, "other": self.site_b, None: None}[site]
        alert = Alert.objects.create(
            site=chosen, site_name=chosen.name if chosen else "Unregistered premises",
            zone_name="Store room", camera=CAMERA, confidence=0.9, severity="High", status=status,
        )
        if status == S.GUARD:
            # A confirmed alert always has a running guard countdown.
            alert.guard_deadline = timezone.now() + GUARD_COUNTDOWN
            alert.save(update_fields=["guard_deadline"])
        return alert

    def press(self, user, alert, action, **extra):
        """Press an alert button through the real API, as the browser does."""
        self.client.force_login(user)
        return self.client.post(
            reverse("dashboards:api_alert_action", args=[alert.pk]),
            data=json.dumps({"action": action, **extra}),
            content_type="application/json",
        )

    def status_of(self, alert):
        """The alert's status as saved in the database right now."""
        alert.refresh_from_db()
        return alert.status

    def run_ai_checks(self, *results):
        """Feed fixed AI results to the camera's checks, one picture per result."""
        saved = None
        with mock.patch.object(fire_ai, "detect", side_effect=list(results)):
            for _ in results:
                saved = fire_ai.check_frame(CAMERA, JPEG)
        return saved

    def camera_alerts(self):
        return Alert.objects.filter(camera=CAMERA)

    def start_clean_camera(self):
        """Empty the AI memory (the 3-of-5 window) and pretend the model is loaded."""
        caches["camera_frames"].clear()
        patcher = mock.patch.object(fire_ai, "_load_model", return_value=object())
        patcher.start()
        self.addCleanup(patcher.stop)


# ===========================================================================
# 1. EQUIVALENCE PARTITIONING
# ===========================================================================


@override_settings(FIRE_AI_KIND="resnet")
class EquivalencePartitionTests(SimpleTestCase):
    """Technique: Equivalence Partitioning (EP).

    Use case: the system sorts every input into classes that are treated the same way:
    a chat message (blank / normal / too long), a zone risk score in the site planner
    (below 1 / 1-3 / above 3), a fire-AI result (clear / fire / strong smoke / weak smoke),
    and an AI alert's severity (High / Medium / Low). One value per class is enough,
    because every value in a class must give the same answer.
    """

    # ---------- chat message text (chat/rules.py, at most 1000 characters) ----------

    def test_ep1_normal_chat_message_is_accepted(self):
        """EP1: valid class, a normal message of 1-1000 characters can be sent."""
        self.assertEqual(message_problem("Smoke seen near gate 2, please advise."), "")

    def test_ep2_blank_chat_message_is_refused(self):
        """EP2: invalid class, an empty or spaces-only message is refused."""
        self.assertEqual(message_problem(""), "Write a message first.")
        self.assertEqual(message_problem("     "), "Write a message first.")

    def test_ep3_too_long_chat_message_is_refused(self):
        """EP3: invalid class, a message longer than 1000 characters (1500 here) is refused."""
        self.assertEqual(message_problem("x" * 1500), "A message can be at most 1000 characters.")

    # ---------- zone risk scores in the site planner (sites/forms.py, 1 to 3) ----------

    def test_ep4_zone_score_inside_1_to_3_is_accepted(self):
        """EP4: valid class, every risk score inside 1-3 (2 here) is accepted."""
        form = zone_form(ignition=2, fuel=2, people=2, value=2)
        self.assertTrue(form.is_valid(), form.errors)

    def test_ep5_zone_score_below_1_is_refused(self):
        """EP5: invalid class, a score below 1 (-1 here) is refused."""
        form = zone_form(ignition=-1)
        self.assertFalse(form.is_valid())
        self.assertIn("Every risk factor must be an integer from 1 to 3.", form.errors["zones"])

    def test_ep6_zone_score_above_3_is_refused(self):
        """EP6: invalid class, a score above 3 (5 here) is refused."""
        form = zone_form(fuel=5)
        self.assertFalse(form.is_valid())
        self.assertIn("Every risk factor must be an integer from 1 to 3.", form.errors["zones"])

    # ---------- what the fire AI "sees" (devices/fire_ai.py, ResNet18 thresholds) ----------

    def test_ep7_clear_picture_is_not_fire(self):
        """EP7: class "clear", fire under 0.4 and smoke under 0.9 (0.10 / 0.30): nothing seen."""
        self.assertFalse(fire_ai.sees_fire(ai_result(fire=0.10, smoke=0.30)))

    def test_ep8_fire_picture_is_seen(self):
        """EP8: class "fire", fire from 0.4 up (0.55 here): fire is seen."""
        self.assertTrue(fire_ai.sees_fire(ai_result(fire=0.55)))

    def test_ep9_strong_smoke_is_seen(self):
        """EP9: class "strong smoke", smoke from 0.9 up (0.95 here) with no fire: smoke is seen."""
        self.assertTrue(fire_ai.sees_fire(ai_result(smoke=0.95)))

    def test_ep10_weak_smoke_like_lamp_glare_is_ignored(self):
        """EP10: class "weak smoke", smoke under 0.9 (0.60, typical ceiling-lamp glare): ignored."""
        self.assertFalse(fire_ai.sees_fire(ai_result(smoke=0.60)))

    # ---------- severity of an AI alert (alerts/rules.ai_severity) ----------

    def test_ep11_clear_fire_gives_high_severity(self):
        """EP11: class "High", fire confidence 0.6 or more (0.85 here)."""
        self.assertEqual(ai_severity(0.85, 0.0), "High")

    def test_ep12_some_fire_or_thick_smoke_gives_medium_and_else_low(self):
        """EP12: class "Medium" (fire 0.30, or smoke-only 0.70) and class "Low" (no fire, smoke 0.20)."""
        self.assertEqual(ai_severity(0.30, 0.0), "Medium")
        self.assertEqual(ai_severity(0.0, 0.70), "Medium")
        self.assertEqual(ai_severity(0.0, 0.20), "Low")


# ===========================================================================
# 2. BOUNDARY VALUE ANALYSIS
# ===========================================================================


@override_settings(**WEB_SETTINGS)
class BoundaryValueTests(AlertWorld, TestCase):
    """Technique: Boundary Value Analysis (BVA).

    Use case: mistakes hide at the edges of a range, so each limit in our system is
    tested just below, exactly at, and just above it: zone scores (1 and 3), the
    critical-zone total (9), chat length (1000), the AI thresholds (fire 0.40, smoke
    0.90, instant alert 0.60), the High severity line (0.60), the guard's cancel
    reason (255 characters) and the guard's 60-second countdown.
    """

    @classmethod
    def setUpTestData(cls):
        cls.build_world()

    def test_bva1_zone_score_lower_edge_0_1_2(self):
        """BVA1: zone score 0 (just below) is refused; 1 (at) and 2 (just above) are accepted."""
        for score, should_be_valid in ((0, False), (1, True), (2, True)):
            with self.subTest(score=score):
                self.assertEqual(zone_form(ignition=score).is_valid(), should_be_valid)

    def test_bva2_zone_score_upper_edge_2_3_4(self):
        """BVA2: zone score 2 (just below) and 3 (at) are accepted; 4 (just above) is refused."""
        for score, should_be_valid in ((2, True), (3, True), (4, False)):
            with self.subTest(score=score):
                self.assertEqual(zone_form(people=score).is_valid(), should_be_valid)

    def test_bva3_critical_zone_total_8_9_10(self):
        """BVA3: with threshold 9 (fuel below 3), total 8 is not critical; 9 and 10 are critical."""
        # ignition + fuel + people + value, with fuel kept at 2 so only the total decides.
        cases = (((2, 2, 2, 2), False), ((3, 2, 2, 2), True), ((3, 2, 3, 2), True))
        for (ignition, fuel, people, value), critical in cases:
            with self.subTest(total=ignition + fuel + people + value):
                self.assertEqual(
                    is_critical_zone(ignition=ignition, fuel=fuel, people=people, value=value, threshold=9),
                    critical,
                )

    def test_bva4_chat_length_999_1000_1001(self):
        """BVA4: a chat message of 999 and 1000 characters is sent; 1001 is refused."""
        self.assertEqual(MAX_MESSAGE_LENGTH, 1000)
        self.assertEqual(message_problem("a" * 999), "")
        self.assertEqual(message_problem("a" * 1000), "")
        self.assertEqual(message_problem("a" * 1001), "A message can be at most 1000 characters.")

    def test_bva5_fire_threshold_039_040_041(self):
        """BVA5: fire 0.39 is not counted as fire; 0.40 and 0.41 are."""
        self.assertFalse(fire_ai.sees_fire(ai_result(fire=0.39)))
        self.assertTrue(fire_ai.sees_fire(ai_result(fire=0.40)))
        self.assertTrue(fire_ai.sees_fire(ai_result(fire=0.41)))

    def test_bva6_smoke_threshold_089_090_091(self):
        """BVA6: smoke 0.89 is not counted as smoke; 0.90 and 0.91 are."""
        self.assertFalse(fire_ai.sees_fire(ai_result(smoke=0.89)))
        self.assertTrue(fire_ai.sees_fire(ai_result(smoke=0.90)))
        self.assertTrue(fire_ai.sees_fire(ai_result(smoke=0.91)))

    def test_bva7_instant_alert_threshold_059_060(self):
        """BVA7: one picture with fire 0.59 raises no alert yet; one with 0.60 alerts at once."""
        # The "instant" value is read from fire_ai.THRESHOLDS, so this case follows any change.
        instant = fire_ai.instant_fire_confidence()          # 0.60 for the ResNet18 model
        just_below = round(instant - 0.01, 2)                 # 0.59
        self.start_clean_camera()

        # Just below "instant": one hit is not 3 of 5, so no alert yet.
        self.run_ai_checks(ai_result(fire=just_below))
        self.assertFalse(self.camera_alerts().exists())

        # Start again with an empty 3-of-5 window, then exactly "instant": alert at once.
        caches["camera_frames"].clear()
        saved = self.run_ai_checks(ai_result(fire=instant))
        alert = self.camera_alerts().get()
        self.assertEqual(saved["alert_id"], alert.pk)
        self.assertEqual(alert.status, S.PENDING)

    def test_bva8_high_severity_line_059_060_061(self):
        """BVA8: fire 0.59 gives Medium severity; 0.60 and 0.61 give High."""
        self.assertEqual(ai_severity(0.59, 0.0), "Medium")
        self.assertEqual(ai_severity(0.60, 0.0), "High")
        self.assertEqual(ai_severity(0.61, 0.0), "High")

    def test_bva9_guard_cancel_reason_254_255_256(self):
        """BVA9: a cancel reason of 254 or 255 characters is saved; 256 is refused (400)."""
        self.assertEqual(MAX_NOTE_LENGTH, 255)
        for length, expected_code in ((254, 200), (255, 200), (256, 400)):
            with self.subTest(length=length):
                alert = self.make_alert(S.GUARD)
                reason = "r" * length
                response = self.press(self.guard, alert, "cancel", note=reason)
                self.assertEqual(response.status_code, expected_code)
                if expected_code == 200:
                    self.assertEqual(self.status_of(alert), S.CANCELLED)
                    self.assertEqual(alert.note, reason)
                else:
                    # Refused: the alert is left exactly as it was.
                    self.assertEqual(self.status_of(alert), S.GUARD)

    def test_bva10_guard_countdown_59_60_61_seconds(self):
        """BVA10: 59 s after confirming the alert still waits for the guard; at 60 s and 61 s it is escalated."""
        for seconds, expected in ((59, S.GUARD), (60, S.ESCALATED), (61, S.ESCALATED)):
            with self.subTest(seconds=seconds):
                alert = self.make_alert(S.PENDING)
                apply_alert_action(alert.pk, "confirm", self.operator)
                alert.refresh_from_db()
                confirmed_at = alert.guard_deadline - GUARD_COUNTDOWN
                process_alert_deadlines(now=confirmed_at + timedelta(seconds=seconds))
                self.assertEqual(self.status_of(alert), expected)


# ===========================================================================
# 3. DECISION TABLE
# ===========================================================================


@override_settings(**WEB_SETTINGS)
class DecisionTableTests(AlertWorld, TestCase):
    """Technique: Decision Table.

    Use case A, who may press an alert button (alerts/rules.py ACTIONS):
    conditions = the user's role, whether the alert is at the user's own site, and the
    alert's current status; action = allowed (200 and the new status) or refused
    (403 for the wrong person, 400 for the wrong status, alert unchanged).

        Rule  Role      Site link  Status       Button          Result
        DT1   operator  any        pending      confirm         200 -> guard
        DT2   operator  any        cancelled    confirm         400, unchanged
        DT3   guard     own        guard        cancel          200 -> cancelled
        DT4   guard     other      guard        cancel          403, unchanged
        DT5   guard     own        pending      cancel          400, unchanged
        DT6   guard     own        pending      confirm         403, unchanged (operator's button)
        DT7   owner     own        cancelled    owner_escalate  200 -> escalated
        DT8   owner     other      pending      owner_escalate  403, unchanged
        DT9   owner     own        false_alarm  owner_escalate  400, unchanged

    Use case B, when the camera AI raises an alert (devices/fire_ai.check_frame):
    conditions = "instant" fire (0.60 or more in one picture)? and "hits" (fire or
    smoke seen in at least 3 of the last 5 checks)?

        Rule  Instant?  3 of 5?  Result
        DT10  yes       no       alert
        DT11  no        no (2)   no alert
        DT12  no        yes (3)  alert
        DT13  no        no (0)   no alert
    """

    @classmethod
    def setUpTestData(cls):
        cls.build_world()

    def assert_allowed(self, response, alert, new_status):
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.status_of(alert), new_status)

    def assert_refused(self, response, alert, code, old_status):
        self.assertEqual(response.status_code, code, response.content)
        self.assertEqual(self.status_of(alert), old_status)

    # ---------- use case A: alert permissions ----------

    def test_dt1_operator_confirms_pending_alert(self):
        """DT1: operator + pending + confirm -> allowed, status becomes guard."""
        alert = self.make_alert(S.PENDING)
        self.assert_allowed(self.press(self.operator, alert, "confirm"), alert, S.GUARD)

    def test_dt2_operator_cannot_confirm_cancelled_alert(self):
        """DT2: operator + cancelled + confirm -> refused (400), alert unchanged."""
        alert = self.make_alert(S.CANCELLED)
        self.assert_refused(self.press(self.operator, alert, "confirm"), alert, 400, S.CANCELLED)

    def test_dt3_guard_cancels_at_own_site(self):
        """DT3: guard + own site + guard countdown + cancel -> allowed, status becomes cancelled."""
        alert = self.make_alert(S.GUARD, site="own")
        self.assert_allowed(self.press(self.guard, alert, "cancel"), alert, S.CANCELLED)

    def test_dt4_guard_cannot_cancel_at_another_site(self):
        """DT4: guard + another site + guard countdown + cancel -> refused (403), alert unchanged."""
        alert = self.make_alert(S.GUARD, site="other")
        self.assert_refused(self.press(self.guard, alert, "cancel"), alert, 403, S.GUARD)

    def test_dt5_guard_cannot_cancel_before_operator_confirms(self):
        """DT5: guard + own site + pending + cancel -> refused (400), alert unchanged."""
        alert = self.make_alert(S.PENDING, site="own")
        self.assert_refused(self.press(self.guard, alert, "cancel"), alert, 400, S.PENDING)

    def test_dt6_guard_cannot_press_the_operators_button(self):
        """DT6: guard + own site + pending + confirm (operator only) -> refused (403), alert unchanged."""
        alert = self.make_alert(S.PENDING, site="own")
        self.assert_refused(self.press(self.guard, alert, "confirm"), alert, 403, S.PENDING)

    def test_dt7_owner_overrules_guard_cancel_at_own_site(self):
        """DT7: owner + own site + cancelled + owner_escalate -> allowed, status becomes escalated."""
        alert = self.make_alert(S.CANCELLED, site="own")
        self.assert_allowed(self.press(self.owner, alert, "owner_escalate"), alert, S.ESCALATED)
        self.assertTrue(Incident.objects.filter(alert=alert).exists())

    def test_dt8_owner_cannot_escalate_another_site(self):
        """DT8: owner + another site + pending + owner_escalate -> refused (403), alert unchanged."""
        alert = self.make_alert(S.PENDING, site="other")
        self.assert_refused(self.press(self.owner, alert, "owner_escalate"), alert, 403, S.PENDING)

    def test_dt9_owner_cannot_escalate_a_false_alarm(self):
        """DT9: owner + own site + false alarm + owner_escalate -> refused (400), alert unchanged."""
        alert = self.make_alert(S.FALSE_ALARM, site="own")
        self.assert_refused(self.press(self.owner, alert, "owner_escalate"), alert, 400, S.FALSE_ALARM)

    # ---------- use case B: when the camera AI raises an alert ----------
    # "Weak" fire (0.50) is above the 0.40 "seen" line but below the 0.60 "instant" line.

    def test_dt10_instant_fire_alerts_after_one_picture(self):
        """DT10: instant = yes (fire 0.85), 3 of 5 = no (1 hit) -> alert raised."""
        self.start_clean_camera()
        saved = self.run_ai_checks(ai_result(fire=0.85))
        self.assertEqual(saved["hits"], 1)
        self.assertEqual(self.camera_alerts().count(), 1)

    def test_dt11_two_weak_hits_raise_no_alert(self):
        """DT11: instant = no (fire 0.50), 3 of 5 = no (2 hits in 5) -> no alert."""
        self.start_clean_camera()
        weak, clear = ai_result(fire=0.50), ai_result()
        saved = self.run_ai_checks(weak, clear, weak, clear, clear)
        self.assertEqual(saved["hits"], 2)
        self.assertFalse(self.camera_alerts().exists())

    def test_dt12_three_weak_hits_in_five_raise_an_alert(self):
        """DT12: instant = no (fire 0.50 / smoke 0.95), 3 of 5 = yes -> alert raised."""
        self.start_clean_camera()
        weak, smoke, clear = ai_result(fire=0.50), ai_result(smoke=0.95), ai_result()
        saved = self.run_ai_checks(weak, clear, smoke, clear, weak)
        self.assertEqual(saved["hits"], 3)
        self.assertEqual(self.camera_alerts().count(), 1)

    def test_dt13_clear_pictures_raise_no_alert(self):
        """DT13: instant = no, 3 of 5 = no (0 hits in 5 clear pictures) -> no alert."""
        self.start_clean_camera()
        saved = self.run_ai_checks(*[ai_result(fire=0.05, smoke=0.10)] * 5)
        self.assertEqual(saved["hits"], 0)
        self.assertFalse(self.camera_alerts().exists())


# ===========================================================================
# 4. STATE TRANSITION
# ===========================================================================


@override_settings(**WEB_SETTINGS)
class StateTransitionTests(AlertWorld, TestCase):
    """Technique: State Transition.

    Use case: the life cycle of a fire alert, from the moment the camera AI sees fire
    to the moment the fire station closes the incident (alerts/rules.py):

        PENDING --confirm--> GUARD --cancel--> CANCELLED --override--> ESCALATED
        PENDING --monitor--> MONITORING --escalate--> ESCALATED
        GUARD --60 s with no cancel--> ESCALATED      GUARD --guard_confirm--> ESCALATED
        PENDING --false_alarm--> FALSE_ALARM (final)
        ESCALATED --incident closed--> CLOSED (final)

    Valid transitions must move the alert; invalid ones must be refused and leave it
    where it was. The cases call alerts/actions.apply_alert_action() directly: the
    state machine itself, without the permission layer (that is the decision table).
    """

    @classmethod
    def setUpTestData(cls):
        cls.build_world()

    def move(self, alert, action, actor=None):
        """Apply one transition and return the new status."""
        apply_alert_action(alert.pk, action, actor or self.operator)
        return self.status_of(alert)

    def assert_transition_refused(self, alert, action, actor=None):
        """An invalid transition raises ValidationError and the status stays the same."""
        before = self.status_of(alert)
        with self.assertRaises(ValidationError):
            apply_alert_action(alert.pk, action, actor or self.operator)
        self.assertEqual(self.status_of(alert), before)

    def test_st1_pending_to_guard_starts_60_second_countdown(self):
        """ST1: PENDING --confirm--> GUARD, with a guard deadline 60 s ahead."""
        alert = self.make_alert(S.PENDING)
        before = timezone.now()
        self.assertEqual(self.move(alert, "confirm"), S.GUARD)
        self.assertAlmostEqual((alert.guard_deadline - before).total_seconds(), 60, delta=5)

    def test_st2_guard_to_cancelled(self):
        """ST2: GUARD --cancel (guard, reason "Cooking smoke")--> CANCELLED, countdown stopped."""
        alert = self.make_alert(S.GUARD)
        apply_alert_action(alert.pk, "cancel", self.guard, note="Cooking smoke")
        self.assertEqual(self.status_of(alert), S.CANCELLED)
        self.assertIsNone(alert.guard_deadline)
        self.assertEqual(alert.note, "Cooking smoke")

    def test_st3_cancelled_to_escalated_by_override(self):
        """ST3: CANCELLED --override (operator)--> ESCALATED, an incident is opened."""
        alert = self.make_alert(S.CANCELLED)
        self.assertEqual(self.move(alert, "override"), S.ESCALATED)
        self.assertTrue(Incident.objects.filter(alert=alert, station=self.station).exists())

    def test_st4_pending_to_monitoring_to_escalated(self):
        """ST4: PENDING --monitor--> MONITORING --escalate--> ESCALATED."""
        alert = self.make_alert(S.PENDING)
        self.assertEqual(self.move(alert, "monitor"), S.MONITORING)
        self.assertEqual(self.move(alert, "escalate"), S.ESCALATED)

    def test_st5_guard_to_escalated_by_timer(self):
        """ST5: GUARD --no cancel for 60 s--> ESCALATED automatically (incident source "guard_timeout")."""
        alert = self.make_alert(S.PENDING)
        self.move(alert, "confirm")
        self.assertEqual(process_alert_deadlines(now=timezone.now() + timedelta(seconds=61)), 1)
        self.assertEqual(self.status_of(alert), S.ESCALATED)
        self.assertEqual(Incident.objects.get(alert=alert).source, "guard_timeout")

    def test_st6_guard_reports_real_fire(self):
        """ST6: GUARD --guard_confirm (guard)--> ESCALATED."""
        alert = self.make_alert(S.GUARD)
        self.assertEqual(self.move(alert, "guard_confirm", actor=self.guard), S.ESCALATED)

    def test_st7_escalated_to_closed_when_incident_closes(self):
        """ST7: ESCALATED --incident closed by the station--> CLOSED."""
        alert = self.make_alert(S.PENDING)
        self.move(alert, "escalate")
        incident = Incident.objects.get(alert=alert)
        close_incident(
            incident.pk, outcome=Incident.Outcome.CONTAINED, summary="Fire put out.",
            after_action_notes="", actor=self.operator,
        )
        self.assertEqual(self.status_of(alert), S.CLOSED)

    def test_st8_pending_to_false_alarm(self):
        """ST8: PENDING --false_alarm--> FALSE_ALARM."""
        alert = self.make_alert(S.PENDING)
        self.assertEqual(self.move(alert, "false_alarm"), S.FALSE_ALARM)

    def test_st9_invalid_cancel_while_pending(self):
        """ST9: invalid, PENDING --cancel--> refused (the operator has not confirmed yet)."""
        self.assert_transition_refused(self.make_alert(S.PENDING), "cancel", actor=self.guard)

    def test_st10_invalid_confirm_when_already_escalated(self):
        """ST10: invalid, ESCALATED --confirm--> refused."""
        self.assert_transition_refused(self.make_alert(S.ESCALATED), "confirm")

    def test_st11_invalid_override_during_guard_countdown(self):
        """ST11: invalid, GUARD --override--> refused (override is only for a cancelled alert)."""
        self.assert_transition_refused(self.make_alert(S.GUARD), "override")

    def test_st12_final_states_accept_no_action(self):
        """ST12: invalid, FALSE_ALARM and CLOSED are final: every one of the 8 buttons is refused."""
        for final_status in (S.FALSE_ALARM, S.CLOSED):
            for action in ACTIONS:
                with self.subTest(status=final_status, action=action):
                    self.assert_transition_refused(self.make_alert(final_status), action)


# ===========================================================================
# 5. ERROR GUESSING
# ===========================================================================


@override_settings(**WEB_SETTINGS, FIRE_AI_ENABLED=False)
class ErrorGuessingTests(AlertWorld, TestCase):
    """Technique: Error Guessing.

    Use case: from experience, we guess the inputs people (or attackers, or a broken
    camera) are most likely to send wrongly, and check that the system refuses them
    cleanly, with a clear message and no crash (never a 500 error):
    the owner sign-up form, the login form, the alert API and the camera upload.
    """

    @classmethod
    def setUpTestData(cls):
        cls.build_world()

    # ---------- the public owner sign-up form (accounts/forms.OwnerSignupForm) ----------

    def signup_data(self, **changes):
        """A complete, valid owner sign-up; each case breaks one field."""
        data = {
            "first_name": "Sara", "last_name": "Khan", "email": "sara@example.test",
            "organization_name": "Khan Textiles", "phone": "+8801700000000",
            "username": "sara.khan", "password1": GOOD_PASSWORD, "password2": GOOD_PASSWORD,
        }
        data.update(changes)
        return data

    def sign_up(self, data):
        return self.client.post(reverse("dashboards:owner_signup"), data)

    def account_created(self, username="sara.khan"):
        return get_user_model().objects.filter(username=username).exists()

    def test_eg1_signup_with_every_field_blank(self):
        """EG1: sign-up with all fields blank -> page shown again, each required field marked, no account."""
        users_before = get_user_model().objects.count()
        # A browser sends every field, each with an empty value.
        response = self.sign_up({field: "" for field in self.signup_data()})
        self.assertEqual(response.status_code, 200)
        errors = response.context["form"].errors
        for required in ("first_name", "email", "organization_name", "username", "password1", "password2"):
            self.assertIn(required, errors)
        self.assertEqual(get_user_model().objects.count(), users_before)

    def test_eg2_signup_with_bad_email(self):
        """EG2: email "sara@@example" -> refused with an email error, no account."""
        response = self.sign_up(self.signup_data(email="sara@@example"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("email", response.context["form"].errors)
        self.assertFalse(self.account_created())

    # DEFECT FOUND by this case (product code not changed here):
    # the password fields keep spaces (strip=False) and none of Django's four password
    # rules (length 8, too common, all digits, like the username) rejects 12 spaces,
    # so the account is created and signed in (302). expectedFailure keeps the suite
    # green while the defect stays visible; remove it once the form refuses such passwords.
    @unittest.expectedFailure
    def test_eg3_signup_with_password_of_only_spaces(self):
        """EG3: password of 12 spaces -> should be refused, no account. (KNOWN DEFECT: it is accepted.)"""
        spaces = " " * 12
        response = self.sign_up(self.signup_data(password1=spaces, password2=spaces))
        self.assertEqual(response.status_code, 200)
        self.assertIn("password1", response.context["form"].errors)
        self.assertFalse(self.account_created())

    def test_eg4_signup_with_500_character_name(self):
        """EG4: first name of 500 characters -> refused (limit 150), no account, no crash."""
        response = self.sign_up(self.signup_data(first_name="N" * 500))
        self.assertEqual(response.status_code, 200)
        self.assertIn("first_name", response.context["form"].errors)
        self.assertFalse(self.account_created())

    def test_eg5_signup_with_emoji_and_symbols_in_phone(self):
        """EG5: phone "☎🔥 +880-17##" -> no crash; the form has no phone format rule, so it is saved as typed."""
        response = self.sign_up(self.signup_data(phone="☎🔥 +880-17##"))
        self.assertEqual(response.status_code, 302)
        profile = OwnerProfile.objects.get(user__username="sara.khan")
        self.assertEqual(profile.phone, "☎🔥 +880-17##")

    def test_eg6_signup_with_phone_longer_than_40(self):
        """EG6: phone of 41 characters -> refused (limit 40), no account."""
        response = self.sign_up(self.signup_data(phone="1" * 41))
        self.assertEqual(response.status_code, 200)
        self.assertIn("phone", response.context["form"].errors)
        self.assertFalse(self.account_created())

    # ---------- the login form ----------

    def test_eg7_sql_injection_in_login(self):
        """EG7: username and password "' OR '1'='1" -> login fails, nobody signed in, no crash."""
        users_before = get_user_model().objects.count()
        response = self.client.post(
            reverse("dashboards:login"), {"username": "' OR '1'='1", "password": "' OR '1'='1"},
        )
        self.assertEqual(response.status_code, 200)             # the login page again, not a 500
        self.assertNotIn("_auth_user_id", self.client.session)  # nobody is signed in
        self.assertEqual(get_user_model().objects.count(), users_before)

    # ---------- the alert API (POST /api/alerts/<id>/actions/) ----------

    def post_raw(self, alert, body, content_type="application/json"):
        """Send any body to the alert API, signed in as the duty operator."""
        self.client.force_login(self.operator)
        return self.client.post(
            reverse("dashboards:api_alert_action", args=[alert.pk]), data=body, content_type=content_type,
        )

    def test_eg8_alert_api_with_broken_json(self):
        """EG8: body "{action: confirm" (not valid JSON) -> 400 with a JSON error, alert unchanged."""
        alert = self.make_alert(S.PENDING)
        response = self.post_raw(alert, "{action: confirm")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"], "Request body must contain valid JSON.")
        self.assertEqual(self.status_of(alert), S.PENDING)

    def test_eg9_alert_api_with_wrong_types(self):
        """EG9: a JSON list, a number as action, or a number as note -> 400 each, alert unchanged."""
        alert = self.make_alert(S.PENDING)
        for body in ('["confirm"]', '{"action": 7}', '{"action": "confirm", "note": 123}'):
            with self.subTest(body=body):
                self.assertEqual(self.post_raw(alert, body).status_code, 400)
                self.assertEqual(self.status_of(alert), S.PENDING)

    def test_eg10_double_click_on_confirm(self):
        """EG10: the same "confirm" sent twice -> first 200, second 400; only one audit entry."""
        alert = self.make_alert(S.PENDING)
        first = self.press(self.operator, alert, "confirm")
        deadline = Alert.objects.get(pk=alert.pk).guard_deadline
        second = self.press(self.operator, alert, "confirm")
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 400)
        self.assertEqual(self.status_of(alert), S.GUARD)
        self.assertEqual(alert.guard_deadline, deadline)  # the countdown did not restart
        self.assertEqual(AuditEvent.objects.filter(alert=alert, action="confirm").count(), 1)

    def test_eg11_action_on_alert_that_does_not_exist(self):
        """EG11: an action on alert id 999999 -> 404 with a JSON error, no crash."""
        self.client.force_login(self.operator)
        response = self.client.post(
            reverse("dashboards:api_alert_action", args=[999999]),
            data=json.dumps({"action": "confirm"}), content_type="application/json",
        )
        self.assertEqual(response.status_code, 404)
        self.assertIn("error", response.json())

    # ---------- the camera picture upload (devices/api.upload_frame) ----------

    def upload(self, data=JPEG, key=CAMERA_KEY):
        return self.client.post(
            reverse("dashboards:api_camera_upload_frame", args=[CAMERA]),
            data=data, content_type="image/jpeg", HTTP_X_DEVICE_TOKEN=key,
        )

    def test_eg12_camera_sends_something_that_is_not_a_jpeg(self):
        """EG12: a PNG / text body instead of a JPEG -> 400 "Send the picture as a JPEG.", nothing stored."""
        caches["camera_frames"].clear()
        for body in (b"\x89PNG\r\n\x1a\nfake", b"hello camera"):
            with self.subTest(body=body):
                response = self.upload(data=body)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()["error"], "Send the picture as a JPEG.")
        self.assertIsNone(frames.latest_frame(CAMERA))

    def test_eg13_camera_sends_a_picture_that_is_too_big(self):
        """EG13: a JPEG over 400 KB -> 400, nothing stored."""
        caches["camera_frames"].clear()
        too_big = frames.JPEG_START + b"x" * frames.MAX_FRAME_BYTES
        response = self.upload(data=too_big)
        self.assertEqual(response.status_code, 400)
        self.assertIsNone(frames.latest_frame(CAMERA))

    def test_eg14_camera_with_wrong_or_missing_key(self):
        """EG14: a wrong key or no key -> 403, nothing stored; the right key -> 204."""
        caches["camera_frames"].clear()
        self.assertEqual(self.upload(key="guessed-key").status_code, 403)
        self.assertEqual(self.upload(key="").status_code, 403)
        self.assertIsNone(frames.latest_frame(CAMERA))
        self.assertEqual(self.upload().status_code, 204)  # control: the right key works
        self.assertEqual(frames.latest_frame(CAMERA), JPEG)


# ===========================================================================
# 6. ORTHOGONAL ARRAY TESTING
# ===========================================================================

# The L9(3^3) orthogonal array: 9 rows instead of all 3 x 3 x 3 = 27 combinations, but
# every PAIR of levels of any two factors appears in exactly one row.
#
#   Factor A, role (and the button that role presses):
#       1 = duty operator ("escalate"), 2 = security guard ("cancel"), 3 = owner ("owner_escalate")
#   Factor B, alert status:
#       1 = pending, 2 = guard countdown, 3 = cancelled
#   Factor C, where the alert is, seen from the user:
#       1 = own site (the guard's post / the owner's site), 2 = another site,
#       3 = no site (an alert not linked to any registered site)
#
#   Row   A  B  C    Expected (from alerts/rules.py ACTIONS)
#   OA1   1  1  1    200, escalated   (operator may escalate a pending alert anywhere)
#   OA2   1  2  2    200, escalated   (operator may escalate during the countdown, any site)
#   OA3   1  3  3    400, unchanged   ("escalate" is not allowed from cancelled; that is "override")
#   OA4   2  1  2    403, unchanged   (guard is not posted at that site)
#   OA5   2  2  3    403, unchanged   (an alert with no site has no guard)
#   OA6   2  3  1    400, unchanged   (own site, but the alert is already cancelled)
#   OA7   3  1  3    403, unchanged   (an alert with no site has no owner)
#   OA8   3  2  1    200, escalated   (owner may escalate their own site during the countdown)
#   OA9   3  3  2    403, unchanged   (not the owner's site)
L9_ARRAY = (
    (1, 1, 1), (1, 2, 2), (1, 3, 3),
    (2, 1, 2), (2, 2, 3), (2, 3, 1),
    (3, 1, 3), (3, 2, 1), (3, 3, 2),
)


@override_settings(**WEB_SETTINGS)
class OrthogonalArrayTests(AlertWorld, TestCase):
    """Technique: Orthogonal Array Testing (L9 array, 3 factors x 3 levels).

    Use case: pressing an alert button depends on three factors at once: who presses
    it (operator / guard / owner), the alert's status (pending / guard countdown /
    cancelled) and where the alert is (own site / another site / no site). Testing all
    27 combinations is slow; the L9 array (table above) needs only 9 rows and still
    covers every pair of levels, which finds any fault caused by two factors together.
    """

    ROLE = {1: "operator", 2: "guard", 3: "owner"}
    BUTTON = {1: "escalate", 2: "cancel", 3: "owner_escalate"}
    STATUS = {1: S.PENDING, 2: S.GUARD, 3: S.CANCELLED}
    SITE = {1: "own", 2: "other", 3: None}

    @classmethod
    def setUpTestData(cls):
        cls.build_world()

    def run_row(self, role, status, site, expected_code, expected_status=None):
        """Run one row of the array: make the alert, press the button, check the answer.

        expected_status None means "refused": the alert must keep its old status.
        """
        alert = self.make_alert(self.STATUS[status], site=self.SITE[site])
        user = getattr(self, self.ROLE[role])
        response = self.press(user, alert, self.BUTTON[role])
        self.assertEqual(response.status_code, expected_code, response.content)
        self.assertEqual(self.status_of(alert), expected_status or self.STATUS[status])

    def test_array_covers_every_pair_exactly_once(self):
        """OA-check: the L9 array used here really is orthogonal (every pair of levels once)."""
        for first, second in ((0, 1), (0, 2), (1, 2)):
            pairs = [(row[first], row[second]) for row in L9_ARRAY]
            self.assertEqual(sorted(pairs), [(a, b) for a in (1, 2, 3) for b in (1, 2, 3)])

    def test_oa1(self):
        """OA1: operator, pending, own site -> 200, escalated."""
        self.run_row(1, 1, 1, 200, S.ESCALATED)

    def test_oa2(self):
        """OA2: operator, guard countdown, another site -> 200, escalated."""
        self.run_row(1, 2, 2, 200, S.ESCALATED)

    def test_oa3(self):
        """OA3: operator, cancelled, no site -> 400, unchanged."""
        self.run_row(1, 3, 3, 400)

    def test_oa4(self):
        """OA4: guard, pending, another site -> 403, unchanged."""
        self.run_row(2, 1, 2, 403)

    def test_oa5(self):
        """OA5: guard, guard countdown, no site -> 403, unchanged."""
        self.run_row(2, 2, 3, 403)

    def test_oa6(self):
        """OA6: guard, cancelled, own site -> 400, unchanged."""
        self.run_row(2, 3, 1, 400)

    def test_oa7(self):
        """OA7: owner, pending, no site -> 403, unchanged."""
        self.run_row(3, 1, 3, 403)

    def test_oa8(self):
        """OA8: owner, guard countdown, own site -> 200, escalated."""
        self.run_row(3, 2, 1, 200, S.ESCALATED)

    def test_oa9(self):
        """OA9: owner, cancelled, another site -> 403, unchanged."""
        self.run_row(3, 3, 2, 403)
