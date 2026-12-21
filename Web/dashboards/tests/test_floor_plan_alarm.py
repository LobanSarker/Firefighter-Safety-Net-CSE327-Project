"""Floor plan and alarm relay on a site (proposal FR1), and the operator's local alarm (FR5).

Uses the demo data: "owner" manages Karim Traders' sites, "owner2" another client's;
"officer" and "firefighter" work at Lalbagh Fire Station, which serves every demo site.
"""
import json
from io import StringIO
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from ..models import Alert, AuditEvent, Incident, IncidentUpdate, Site

ZONES = json.dumps([{"name": "Store", "ignition": 1, "fuel": 1, "people": 1, "value": 1}])


def site_payload(**extra):
    payload = {
        "name": "Planned Site", "site_type": "Warehouse", "camera_setup": "kit",
        "address": "Dhaka", "guard_post": "Gate", "lat": "23.72", "lng": "90.39", "zones": ZONES,
    }
    payload.update(extra)
    return payload


@override_settings(DEBUG=True, SECURE_SSL_REDIRECT=False, PROCESS_DEADLINES_ON_REQUEST=False)
class FloorPlanAndAlarmTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo_data", verbosity=0, stdout=StringIO())
        call_command("setup_demo_accounts", stdout=StringIO())
        User = get_user_model()
        cls.owner = User.objects.get(username="owner")
        cls.other_owner = User.objects.get(username="owner2")
        cls.operator = User.objects.get(username="operator")
        cls.officer = User.objects.get(username="officer")
        cls.firefighter = User.objects.get(username="firefighter")

    def browser(self, user):
        client = Client()
        client.force_login(user)
        return client

    def alarm(self, user, alert):
        return self.browser(user).post(
            reverse("dashboards:api_alert_action", args=[alert.pk]),
            data=json.dumps({"action": "trigger_alarm"}), content_type="application/json",
        )

    # ---------- floor plan and relay on a new site ----------

    def test_site_submission_saves_floor_plan_and_relay(self):
        with TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            plan = SimpleUploadedFile("plan.png", b"\x89PNG fake image bytes", content_type="image/png")
            response = self.browser(self.owner).post(reverse("dashboards:api_create_site"), site_payload(
                relay_address="10.0.0.7", alarm_location="Near the stairs", floor_plan=plan,
            ))
            self.assertEqual(response.status_code, 201, response.content)
            site = Site.objects.get(name="Planned Site")
            self.assertEqual(site.relay_address, "10.0.0.7")
            self.assertEqual(site.alarm_location, "Near the stairs")
            self.assertTrue(site.floor_plan.name.endswith(".png"))

            url = reverse("dashboards:site_floor_plan", args=[site.pk])
            self.assertEqual(self.browser(self.owner).get(url).status_code, 200)
            self.assertEqual(self.browser(self.firefighter).get(url).status_code, 200)
            # Another client's owner may not see it.
            self.assertEqual(self.browser(self.other_owner).get(url).status_code, 403)

    def test_site_submission_rejects_unsupported_floor_plan(self):
        bad = SimpleUploadedFile("plan.exe", b"MZ", content_type="application/octet-stream")
        response = self.browser(self.owner).post(reverse("dashboards:api_create_site"), site_payload(
            name="Bad Plan", floor_plan=bad,
        ))
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Site.objects.filter(name="Bad Plan").exists())

    def test_site_without_floor_plan_gives_404(self):
        site = Site.objects.filter(floor_plan="").first()
        url = reverse("dashboards:site_floor_plan", args=[site.pk])
        self.assertEqual(self.browser(self.operator).get(url).status_code, 404)

    # ---------- local alarm ----------

    def test_operator_sounds_local_alarm_without_changing_the_verdict(self):
        alert = Alert.objects.filter(site__isnull=False, status=Alert.Status.PENDING).first()
        Site.objects.filter(pk=alert.site_id).update(relay_address="192.168.1.50")
        response = self.alarm(self.operator, alert)
        self.assertEqual(response.status_code, 200, response.content)
        alert.refresh_from_db()
        self.assertEqual(alert.status, Alert.Status.PENDING)
        event = AuditEvent.objects.get(alert=alert, action="alarm_triggered")
        self.assertEqual(event.details["relay"], "192.168.1.50")
        # The control room shows when it was sounded.
        page = self.browser(self.operator).get(reverse("dashboards:control_room") + f"?alert={alert.pk}")
        self.assertContains(page, "Alarm sounded at")

    def test_only_the_operator_can_sound_the_alarm(self):
        alert = Alert.objects.filter(site__owner=self.owner, status=Alert.Status.PENDING).first() \
            or Alert.objects.filter(site__isnull=False, status=Alert.Status.PENDING).first()
        self.assertEqual(self.alarm(self.owner, alert).status_code, 403)
        self.assertFalse(AuditEvent.objects.filter(action="alarm_triggered").exists())

    def test_alarm_is_refused_for_a_false_alarm(self):
        alert = Alert.objects.filter(site__isnull=False, status=Alert.Status.FALSE_ALARM).first()
        if alert is None:
            self.skipTest("demo data has no false alarm at a registered site")
        self.assertEqual(self.alarm(self.operator, alert).status_code, 400)

    # ---------- mobile app: briefing read receipts and floor plan ----------

    def test_app_state_tells_a_firefighter_which_updates_they_acknowledged(self):
        incident = Incident.objects.filter(station__memberships__user=self.firefighter,
                                           status=Incident.Status.ACTIVE).first()
        update = IncidentUpdate.objects.create(incident=incident, author=self.officer, message="Briefing sent.")
        client = self.browser(self.firefighter)

        def latest():
            state = client.get(reverse("dashboards:api_mobile_state")).json()
            row = next(i for i in state["incidents"] if i["id"] == incident.pk)
            self.assertIn("floor_plan_url", row)
            return next(u for u in row["updates"] if u["id"] == update.pk)

        self.assertFalse(latest()["acknowledged"])
        response = client.post(reverse("dashboards:api_acknowledge_incident_update", args=[update.pk]))
        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(latest()["acknowledged"])
