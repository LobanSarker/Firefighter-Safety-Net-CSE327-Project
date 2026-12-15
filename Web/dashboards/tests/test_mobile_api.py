"""The mobile app's API: token sign-in, the state reply, and website <-> app sync.

Uses the demo data and demo accounts, the same ones the app's demo-account buttons fill in.
"""
from datetime import timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from ..mobile.throttle import MAX_FAILURES
from ..models import Alert, ApiToken, Incident, IncidentUpdate, SiteMembership

PASSWORD = "demo1234"  # the documented demo password (setup_demo_accounts)


@override_settings(DEBUG=True, SECURE_SSL_REDIRECT=False, PROCESS_DEADLINES_ON_REQUEST=False)
class MobileApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo_data", verbosity=0, stdout=StringIO())
        call_command("setup_demo_accounts", stdout=StringIO())
        cls.guard = get_user_model().objects.get(username="guard")

    def setUp(self):
        cache.clear()  # login-failure counts and the deadline throttle live in the cache

    # ---------- helpers ----------

    def login(self, username, password=PASSWORD):
        return self.client.post(
            reverse("dashboards:api_mobile_login"),
            {"username": username, "password": password, "device": "Test phone"},
            content_type="application/json",
        )

    def token_for(self, username):
        response = self.login(username)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()["token"]

    def app_client(self, username):
        """A client that behaves like the phone: token header, no cookies, CSRF checks on."""
        return Client(enforce_csrf_checks=True, HTTP_AUTHORIZATION=f"Bearer {self.token_for(username)}")

    @staticmethod
    def post_json(client, url, body):
        return client.post(url, body, content_type="application/json")

    def guard_alert(self):
        """An alert in its guard countdown at a site the demo guard watches."""
        site_ids = SiteMembership.objects.filter(
            user=self.guard, role=SiteMembership.Role.GUARD,
        ).values_list("site_id", flat=True)
        # An alert that has not become an incident yet, so the guard can still act on it.
        alert = Alert.objects.filter(site_id__in=site_ids, incident__isnull=True).order_by("pk").first()
        alert.status = Alert.Status.GUARD
        alert.guard_deadline = timezone.now() + timedelta(seconds=60)
        alert.save()
        return alert

    # ---------- sign in ----------

    def test_each_app_role_can_sign_in_and_gets_its_role(self):
        for username in ("guard", "owner", "officer", "firefighter"):
            with self.subTest(username=username):
                response = self.login(username)
                self.assertEqual(response.status_code, 200)
                body = response.json()
                self.assertEqual(body["user"]["role"], username)
                self.assertGreater(len(body["token"]), 30)
        # Only hashes are stored, never the token text.
        token = self.token_for("guard")
        self.assertFalse(ApiToken.objects.filter(key_hash=token).exists())

    def test_website_only_roles_are_refused(self):
        for username in ("operator", "admin"):
            with self.subTest(username=username):
                self.assertEqual(self.login(username).status_code, 403)

    def test_wrong_password_and_too_many_attempts(self):
        self.assertEqual(self.login("guard", "wrong").status_code, 401)
        for _ in range(MAX_FAILURES):
            self.login("guard", "wrong")
        # Locked now, even with the right password.
        self.assertEqual(self.login("guard").status_code, 429)

    def test_state_needs_a_valid_unexpired_token(self):
        url = reverse("dashboards:api_mobile_state")
        self.assertEqual(self.client.get(url).status_code, 401)
        self.assertEqual(self.client.get(url, HTTP_AUTHORIZATION="Bearer not-a-token").status_code, 401)
        client = self.app_client("guard")
        self.assertEqual(client.get(url).status_code, 200)
        ApiToken.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(client.get(url).status_code, 401)

    def test_sign_out_deletes_the_token(self):
        client = self.app_client("guard")
        self.assertEqual(client.post(reverse("dashboards:api_mobile_logout")).status_code, 200)
        self.assertEqual(client.get(reverse("dashboards:api_mobile_state")).status_code, 401)

    def test_session_posts_still_need_csrf(self):
        """The token path must not weaken CSRF protection for the website's own cookie logins."""
        alert = self.guard_alert()
        browser = Client(enforce_csrf_checks=True)
        browser.force_login(self.guard)
        response = self.post_json(browser, reverse("dashboards:api_alert_action", args=[alert.pk]), {"action": "cancel"})
        self.assertEqual(response.status_code, 403)

    # ---------- state ----------

    def test_guard_and_owner_state_lists_their_sites_and_alerts(self):
        self.guard_alert()
        for username in ("guard", "owner"):
            with self.subTest(username=username):
                state = self.app_client(username).get(reverse("dashboards:api_mobile_state")).json()
                self.assertEqual(state["user"]["role"], username)
                self.assertTrue(state["sites"])
                self.assertTrue(state["sites"][0]["zones"])
                self.assertTrue(any(a["status"] == "guard" and a["guard_seconds_left"] > 0 for a in state["alerts"]))

    def test_station_state_lists_station_incidents_and_teams(self):
        state = self.app_client("officer").get(reverse("dashboards:api_mobile_state")).json()
        self.assertIn("name", state["station"])
        self.assertTrue(state["teams"])
        self.assertTrue(all(i["id"] for i in state["incidents"]))

    # ---------- the same data on both sides ----------

    def test_guard_cancel_in_the_app_shows_on_the_website(self):
        alert = self.guard_alert()
        app = self.app_client("guard")
        response = self.post_json(
            app, reverse("dashboards:api_alert_action", args=[alert.pk]), {"action": "cancel", "note": "Cooking"},
        )
        self.assertEqual(response.status_code, 200, response.content)

        operator = Client()
        operator.force_login(get_user_model().objects.get(username="operator"))
        page = operator.get(reverse("dashboards:control_room"))
        finished = {card["id"]: card for card in page.context["closed_alerts"]}
        self.assertEqual(finished[alert.pk]["status"], Alert.Status.CANCELLED)
        self.assertEqual(finished[alert.pk]["note"], "Cooking")

    def test_guard_reports_fire_and_the_station_app_sees_the_incident(self):
        alert = self.guard_alert()
        response = self.post_json(
            self.app_client("guard"), reverse("dashboards:api_alert_action", args=[alert.pk]), {"action": "guard_confirm"},
        )
        self.assertEqual(response.status_code, 200, response.content)
        incident = Incident.objects.get(alert=alert)
        state = self.app_client("officer").get(reverse("dashboards:api_mobile_state")).json()
        row = next(i for i in state["incidents"] if i["id"] == incident.pk)
        self.assertEqual(row["source"], "Guard confirmed fire")

    def test_officer_posts_an_update_and_closes_an_incident_from_the_app(self):
        incident = Incident.objects.filter(status=Incident.Status.ACTIVE).first()
        officer = self.app_client("officer")
        response = self.post_json(
            officer, reverse("dashboards:api_post_incident_update", args=[incident.pk]), {"message": "On scene."},
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(IncidentUpdate.objects.filter(incident=incident, message="On scene.").exists())

        # Firefighters may post updates but not close incidents.
        firefighter = self.app_client("firefighter")
        close_url = reverse("dashboards:api_close_incident", args=[incident.pk])
        self.assertEqual(self.post_json(firefighter, close_url, {"outcome": "contained"}).status_code, 403)
        self.assertEqual(self.post_json(officer, close_url, {"outcome": "bogus"}).status_code, 400)

        self.assertEqual(self.post_json(officer, close_url, {"outcome": "contained"}).status_code, 200)
        incident.refresh_from_db()
        self.assertEqual(incident.status, Incident.Status.CLOSED)
        self.assertIn("mobile app", incident.closeout_summary)

    # ---------- deadlines and CORS ----------

    def test_deadline_ping_needs_the_secret(self):
        url = reverse("dashboards:api_process_deadlines")
        with override_settings(CRON_SECRET=""):
            self.assertEqual(self.client.get(url).status_code, 404)
        with override_settings(CRON_SECRET="s3cret-value"):
            self.assertEqual(self.client.get(url, HTTP_X_CRON_SECRET="wrong").status_code, 403)
            alert = self.guard_alert()
            Alert.objects.filter(pk=alert.pk).update(guard_deadline=timezone.now() - timedelta(seconds=1))
            response = self.client.get(url, HTTP_X_CRON_SECRET="s3cret-value")
            self.assertEqual(response.status_code, 200)
            self.assertGreaterEqual(response.json()["escalated"], 1)
        alert.refresh_from_db()
        self.assertEqual(alert.status, Alert.Status.ESCALATED)

    def test_expired_countdown_is_escalated_by_an_ordinary_request(self):
        alert = self.guard_alert()
        Alert.objects.filter(pk=alert.pk).update(guard_deadline=timezone.now() - timedelta(seconds=1))
        client = self.app_client("guard")
        with override_settings(PROCESS_DEADLINES_ON_REQUEST=True):
            state = client.get(reverse("dashboards:api_mobile_state")).json()
        row = next(a for a in state["alerts"] if a["id"] == alert.pk)
        self.assertEqual(row["status"], Alert.Status.ESCALATED)

    def test_cors_only_for_listed_origins(self):
        url = reverse("dashboards:api_mobile_state")
        with override_settings(API_CORS_ALLOWED_ORIGINS=["http://localhost:5000"]):
            allowed = self.client.options(url, HTTP_ORIGIN="http://localhost:5000")
            other = self.client.options(url, HTTP_ORIGIN="https://evil.example")
        self.assertEqual(allowed["Access-Control-Allow-Origin"], "http://localhost:5000")
        self.assertNotIn("Access-Control-Allow-Origin", other)
