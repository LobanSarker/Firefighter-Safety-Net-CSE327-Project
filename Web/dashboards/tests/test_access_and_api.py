"""Permission checks and JSON API behaviour (status codes, error format)."""
import json

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core import mail
from django.test import TestCase
from django.urls import reverse

from ..models import (
    Alert,
    AuditEvent,
    Device,
    FireStation,
    SiteMembership,
    Site,
    SiteVerification,
    StationMembership,
)


class AuthorizationAndApiTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_user("owner", password="owner-pass")
        self.other_owner = User.objects.create_user("other-owner", password="owner-pass")
        self.operator = User.objects.create_user("operator", password="operator-pass")
        for user, role in ((self.owner, "Owner / manager"), (self.other_owner, "Owner / manager"), (self.operator, "Duty operator")):
            group, _ = Group.objects.get_or_create(name=role)
            user.groups.add(group)
        self.site = Site.objects.create(
            owner=self.other_owner, name="Private Site", site_type="School", address="Dhaka",
            lat=23.72, lng=90.39,
        )
        self.alert = Alert.objects.create(
            site=self.site, site_name=self.site.name, zone_name="Lab", detection="camera_heat",
            severity="High", status=Alert.Status.PENDING,
        )

    def test_dashboard_redirects_anonymous_user_to_login(self):
        response = self.client.get(reverse("dashboards:control_room"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("dashboards:login"), response.url)

    def test_wrong_role_cannot_open_control_room(self):
        self.client.force_login(self.owner)
        response = self.client.get(reverse("dashboards:control_room"))
        self.assertEqual(response.status_code, 403)

    def test_platform_admin_group_does_not_grant_operator_dashboard_access(self):
        platform_admin = get_user_model().objects.create_user("platform-admin", password="admin-pass")
        group, _ = Group.objects.get_or_create(name="Platform admin")
        platform_admin.groups.add(group)
        self.client.force_login(platform_admin)
        response = self.client.get(reverse("dashboards:control_room"))
        self.assertEqual(response.status_code, 403)

    def test_owner_cannot_escalate_alert_at_another_site(self):
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse("dashboards:api_alert_action", args=[self.alert.pk]),
            data=json.dumps({"action": "owner_escalate"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 403)
        self.alert.refresh_from_db()
        self.assertEqual(self.alert.status, Alert.Status.PENDING)

    def test_operator_action_endpoint_saves_alert_state(self):
        self.client.force_login(self.operator)
        response = self.client.post(
            reverse("dashboards:api_alert_action", args=[self.alert.pk]),
            data=json.dumps({"action": "confirm"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.alert.refresh_from_db()
        self.assertEqual(self.alert.status, Alert.Status.GUARD)

    def test_alert_action_endpoint_rejects_get(self):
        self.client.force_login(self.operator)
        response = self.client.get(reverse("dashboards:api_alert_action", args=[self.alert.pk]))
        self.assertEqual(response.status_code, 405)
        self.assertEqual(response.json()["error"], "This endpoint accepts POST requests only.")

    def test_alert_action_that_is_not_text_is_a_400_not_a_crash(self):
        self.client.force_login(self.owner)
        url = reverse("dashboards:api_alert_action", args=[self.alert.pk])
        for bad in ([], ["confirm"], {"x": 1}, 7, None):
            with self.subTest(action=bad):
                response = self.client.post(url, data=json.dumps({"action": bad}), content_type="application/json")
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()["error"], "Unknown alert action.")

    def test_api_auth_and_not_found_errors_use_json(self):
        url = reverse("dashboards:api_alert_action", args=[self.alert.pk])
        response = self.client.post(
            url, data=json.dumps({"action": "confirm"}), content_type="application/json",
        )
        self.assertEqual(response.status_code, 401)
        self.assertIn("error", response.json())

        self.client.force_login(self.owner)
        response = self.client.post(
            url, data=json.dumps({"action": "confirm"}), content_type="application/json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertIn("error", response.json())

        self.client.force_login(self.operator)
        response = self.client.post(
            reverse("dashboards:api_alert_action", args=[999999]),
            data=json.dumps({"action": "confirm"}), content_type="application/json",
        )
        self.assertEqual(response.status_code, 404)
        self.assertIn("error", response.json())

    def test_json_endpoints_reject_non_json_content_type(self):
        self.client.force_login(self.operator)
        response = self.client.post(
            reverse("dashboards:api_alert_action", args=[self.alert.pk]),
            data="action=confirm",
            content_type="application/x-www-form-urlencoded",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("application/json", response.json()["error"])

    def test_authenticated_account_without_role_does_not_redirect_to_login_forever(self):
        user = get_user_model().objects.create_user("unassigned", password="safe-pass")
        response = self.client.post(
            reverse("dashboards:login"),
            {"username": user.username, "password": "safe-pass"},
        )
        self.assertRedirects(response, reverse("dashboards:home"), fetch_redirect_response=False)

    def test_owner_site_submission_creates_relational_rows(self):
        self.client.force_login(self.owner)
        response = self.client.post(reverse("dashboards:api_create_site"), {
            "name": "My New Site", "site_type": "Warehouse", "camera_setup": "kit",
            "address": "Dhaka", "guard_post": "North gate", "lat": "23.72", "lng": "90.39",
            "zones": json.dumps([{"name": "Loading bay", "ignition": 2, "fuel": 2, "people": 2, "value": 2}]),
        })
        self.assertEqual(response.status_code, 201, response.content)
        site = Site.objects.get(name="My New Site")
        self.assertEqual(site.owner, self.owner)
        self.assertEqual(site.zones.count(), 1)
        self.assertEqual(site.devices.filter(kind=Device.Kind.HEAT_SENSOR).count(), 1)
        self.assertEqual(site.verification_requests.get().status, SiteVerification.Status.PENDING)

    def test_superuser_role_change_is_saved_and_audited(self):
        target = get_user_model().objects.create_user(
            "new-officer", email="new-officer@example.test", password="safe-pass",
        )
        admin = get_user_model().objects.create_superuser(
            "role-admin", email="roles@example.test", password="admin-pass",
        )
        self.client.force_login(admin)
        response = self.client.post(
            reverse("dashboards:api_change_user_role", args=[target.pk]),
            data=json.dumps({"role": "Duty operator"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(target.groups.filter(name="Duty operator").exists())
        self.assertTrue(AuditEvent.objects.filter(
            actor=admin,
            action="user_role_changed",
            details__target_user_id=target.pk,
            details__role="Duty operator",
        ).exists())
        self.assertEqual(len(mail.outbox), 0)  # role changes never send email

    def test_role_change_api_requires_and_persists_station_or_site_scope(self):
        target = self.other_owner
        admin = get_user_model().objects.create_superuser(
            "scope-admin", email="scope-admin@example.test", password="admin-pass",
        )
        station = FireStation.objects.create(name="North Station", code="N-01", lat=23.7, lng=90.4)
        self.client.force_login(admin)
        url = reverse("dashboards:api_change_user_role", args=[target.pk])

        response = self.client.post(
            url, data=json.dumps({"role": "Station officer"}), content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("station", response.json()["error"])

        response = self.client.post(
            url,
            data=json.dumps({"role": "Station officer", "station_id": station.pk}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(target.station_memberships.get().station, station)
        self.assertEqual(target.station_memberships.get().role, StationMembership.Role.OFFICER)

        response = self.client.post(
            url,
            data=json.dumps({"role": "Security guard", "site_id": self.site.pk}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(target.station_memberships.exists())
        self.assertEqual(target.site_memberships.get().site, self.site)
        self.assertEqual(target.site_memberships.get().role, SiteMembership.Role.GUARD)
