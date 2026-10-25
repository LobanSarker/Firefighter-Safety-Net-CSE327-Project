import json
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.core.management.base import CommandError
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils.html import escape
from django.utils import timezone

from .forms import SiteSubmissionForm
from .models import (
    Alert,
    AuditEvent,
    Device,
    FireStation,
    Hazard,
    HazardClass,
    Incident,
    ResponseTeam,
    Site,
    SiteVerification,
    Zone,
)
from .services import (
    apply_alert_action,
    assign_teams,
    process_alert_deadlines,
    process_expired_guard_alerts,
    review_site,
)


class BackendWorkflowTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.operator = User.objects.create_user("operator", password="operator-pass")
        self.station_officer = User.objects.create_user("officer", password="officer-pass")
        self.owner = User.objects.create_user("owner", password="owner-pass")
        for user, role in (
            (self.operator, "Duty operator"),
            (self.station_officer, "Station officer"),
            (self.owner, "Owner / manager"),
        ):
            group, _ = Group.objects.get_or_create(name=role)
            user.groups.add(group)

        self.station = FireStation.objects.create(name="Lalbagh Fire Station", code="S-07", lat=23.72, lng=90.39)
        self.site = Site.objects.create(
            owner=self.owner, name="Demo School", site_type="School", address="Dhaka",
            lat=23.72, lng=90.39, guard_post="Main gate", status=Site.Status.NORMAL,
            verification_status=Site.VerificationStatus.APPROVED,
        )
        self.zone = Zone.objects.create(
            site=self.site, name="Science lab", ignition=2, fuel=3, people=2, value=2, temperature=31.2,
        )
        hazard_class = HazardClass.objects.create(name="Flammable liquid", examples="Ethanol")
        self.hazard = Hazard.objects.create(
            site=self.site, zone=self.zone, material="Ethanol", hazard_class=hazard_class, quantity="10 L",
        )
        self.alert = Alert.objects.create(
            site=self.site, site_name=self.site.name, zone_name=self.zone.name,
            detection="camera_heat", confidence=0.93, temperature=61.4, temp_trend="rising",
            severity="High", status=Alert.Status.PENDING,
            verification_deadline=timezone.now() + timedelta(seconds=30),
        )

    def test_confirm_starts_guard_deadline_and_audits_transition(self):
        apply_alert_action(self.alert.pk, "confirm", self.operator)
        self.alert.refresh_from_db()
        self.site.refresh_from_db()
        self.assertEqual(self.alert.status, Alert.Status.GUARD)
        self.assertGreater(self.alert.guard_deadline, timezone.now())
        self.assertEqual(self.site.status, Site.Status.GUARD)
        self.assertTrue(AuditEvent.objects.filter(alert=self.alert, action="confirm", to_status=Alert.Status.GUARD).exists())

    def test_escalation_creates_incident_and_hazard_snapshot(self):
        apply_alert_action(self.alert.pk, "escalate", self.operator)
        self.alert.refresh_from_db()
        incident = Incident.objects.get(alert=self.alert)
        self.assertEqual(self.alert.status, Alert.Status.ESCALATED)
        self.assertEqual(incident.station, self.station)
        self.assertTrue(incident.hazards.filter(material="Ethanol", quantity="10 L").exists())
        self.assertEqual(self.site.__class__.objects.get(pk=self.site.pk).status, Site.Status.ESCALATED)

    def test_invalid_alert_transition_is_rejected(self):
        self.alert.status = Alert.Status.FALSE_ALARM
        self.alert.save(update_fields=["status"])
        with self.assertRaises(ValidationError):
            apply_alert_action(self.alert.pk, "confirm", self.operator)

    def test_expired_guard_alert_dispatch_is_idempotent(self):
        self.alert.status = Alert.Status.GUARD
        self.alert.guard_deadline = timezone.now() - timedelta(seconds=1)
        self.alert.save(update_fields=["status", "guard_deadline"])
        self.assertEqual(process_expired_guard_alerts(), 1)
        self.assertEqual(process_expired_guard_alerts(), 0)
        self.assertEqual(Incident.objects.filter(alert=self.alert).count(), 1)

    def test_expired_camera_and_heat_alert_escalates_without_an_operator(self):
        self.alert.verification_deadline = timezone.now() - timedelta(seconds=1)
        self.alert.save(update_fields=["verification_deadline"])
        self.assertEqual(process_alert_deadlines(), 1)
        self.assertEqual(process_alert_deadlines(), 0)
        self.alert.refresh_from_db()
        self.assertEqual(self.alert.status, Alert.Status.ESCALATED)
        self.assertEqual(self.alert.verdict_label, "System (operator timeout)")
        self.assertTrue(AuditEvent.objects.filter(alert=self.alert, action="operator_timeout").exists())
        self.assertEqual(Incident.objects.filter(alert=self.alert).count(), 1)

    def test_expired_heat_only_alert_waits_for_operator(self):
        self.alert.detection = "heat_only"
        self.alert.verification_deadline = timezone.now() - timedelta(seconds=1)
        self.alert.save(update_fields=["detection", "verification_deadline"])
        self.assertEqual(process_alert_deadlines(), 0)
        self.alert.refresh_from_db()
        self.assertEqual(self.alert.status, Alert.Status.PENDING)

    def test_resolving_one_alert_does_not_clear_another_live_site_alert(self):
        other_alert = Alert.objects.create(
            site=self.site, site_name=self.site.name, zone_name="Storage",
            detection="heat_only", severity="Medium", status=Alert.Status.PENDING,
        )
        apply_alert_action(self.alert.pk, "confirm", self.operator)
        apply_alert_action(other_alert.pk, "false_alarm", self.operator)
        self.site.refresh_from_db()
        self.assertEqual(self.site.status, Site.Status.GUARD)

    def test_assignment_persists_and_rejects_teams_from_other_station(self):
        apply_alert_action(self.alert.pk, "escalate", self.operator)
        incident = Incident.objects.get(alert=self.alert)
        team = ResponseTeam.objects.create(station=self.station, name="Team A", members=5)
        assigned = assign_teams(incident.pk, [team.pk], self.station_officer)
        team.refresh_from_db()
        self.assertEqual([item.pk for item in assigned], [team.pk])
        self.assertEqual(team.incident_id, incident.pk)

        other_station = FireStation.objects.create(name="Other Station", code="S-08", lat=23.7, lng=90.4)
        other_team = ResponseTeam.objects.create(station=other_station, name="Team B", members=4)
        with self.assertRaises(PermissionDenied):
            assign_teams(incident.pk, [other_team.pk], self.station_officer)

    def test_rejection_requires_reason_and_decision_is_one_way(self):
        verification = SiteVerification.objects.create(site=self.site, kind="Premises", name=self.site.name)
        with self.assertRaises(ValidationError):
            review_site(verification.pk, SiteVerification.Status.REJECTED, self.operator)
        review_site(verification.pk, SiteVerification.Status.REJECTED, self.operator, "Missing fire certificate")
        verification.refresh_from_db()
        self.assertEqual(verification.status, SiteVerification.Status.REJECTED)
        with self.assertRaises(ValidationError):
            review_site(verification.pk, SiteVerification.Status.APPROVED, self.operator)

    def test_database_rejects_out_of_range_zone_scores(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Zone.objects.create(
                    site=self.site, name="Invalid zone", ignition=4, fuel=1, people=1, value=1,
                )

    def test_site_submission_form_validates_zone_scores(self):
        form = SiteSubmissionForm({
            "name": "New Warehouse", "site_type": "Warehouse", "camera_setup": "kit",
            "address": "Dhaka", "guard_post": "Main gate", "lat": "23.72", "lng": "90.39",
            "zones": json.dumps([{"name": "Store", "ignition": 2, "fuel": 3, "people": 2, "value": 1}]),
        })
        self.assertTrue(form.is_valid(), form.errors)
        bad = SiteSubmissionForm({
            "name": "New Warehouse", "site_type": "Warehouse", "camera_setup": "kit",
            "address": "Dhaka", "guard_post": "Main gate", "lat": "23.72", "lng": "90.39",
            "zones": json.dumps([{"name": "Store", "ignition": 4, "fuel": 3, "people": 2, "value": 1}]),
        })
        self.assertFalse(bad.is_valid())
        fractional = SiteSubmissionForm({
            "name": "New Warehouse", "site_type": "Warehouse", "camera_setup": "kit",
            "address": "Dhaka", "guard_post": "Main gate", "lat": "23.72", "lng": "90.39",
            "zones": json.dumps([{"name": "Store", "ignition": 2.5, "fuel": 3, "people": 2, "value": 1}]),
        })
        self.assertFalse(fractional.is_valid())
        boolean = SiteSubmissionForm({
            "name": "New Warehouse", "site_type": "Warehouse", "camera_setup": "kit",
            "address": "Dhaka", "guard_post": "Main gate", "lat": "23.72", "lng": "90.39",
            "zones": json.dumps([{"name": "Store", "ignition": True, "fuel": 3, "people": 2, "value": 1}]),
        })
        self.assertFalse(boolean.is_valid())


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
        target = get_user_model().objects.create_user("new-officer", password="safe-pass")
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


class SeededDashboardRenderTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo_data", verbosity=0, force=True)
        cls.admin = get_user_model().objects.create_superuser(
            "demo-admin", email="admin@example.test", password="demo-admin-pass",
        )

    def test_seeded_demo_renders_every_role_dashboard(self):
        self.client.force_login(self.admin)
        site = Site.objects.first()
        paths = (
            reverse("dashboards:control_room"),
            reverse("dashboards:guard_dashboard"),
            reverse("dashboards:dispatch"),
            reverse("dashboards:incident_log"),
            reverse("dashboards:owner_sites"),
            reverse("dashboards:owner_site_detail", args=[site.pk]),
            reverse("dashboards:owner_add_site"),
            reverse("dashboards:admin_panel"),
        )
        for path in paths:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200, response.content[:500])

        # Confirm the pages display real seeded records, not just an empty shell
        # that happens to return HTTP 200.
        demo_site = Site.objects.get(demo_key="site:1")
        owner_response = self.client.get(reverse("dashboards:owner_sites"))
        self.assertContains(owner_response, demo_site.name)

        demo_alert = Alert.objects.order_by("pk").first()
        control_room_response = self.client.get(reverse("dashboards:control_room"))
        self.assertContains(control_room_response, escape(demo_alert.zone_name))

        demo_incident = Incident.objects.filter(status=Incident.Status.ACTIVE).first()
        dispatch_response = self.client.get(reverse("dashboards:dispatch"))
        self.assertContains(dispatch_response, demo_incident.site_name)

    def test_seed_command_requires_force_when_debug_is_disabled(self):
        with self.assertRaises(CommandError):
            call_command("seed_demo_data", verbosity=0)
