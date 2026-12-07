import json
from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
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
    OwnerProfile,
    ResponseTeam,
    SiteMembership,
    Site,
    SiteVerification,
    StationMembership,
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


class AccountCreationAndSignupTests(TestCase):
    """Accounts are created directly with a password; no email is ever sent."""

    PASSWORD = "A-Very-Strong-Password-471!"

    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_superuser(
            "accounts-admin", email="admin@example.test", password="admin-pass",
        )
        self.owner = User.objects.create_user("owner", email="owner@example.test", password="owner-pass")
        owner_group, _ = Group.objects.get_or_create(name="Owner / manager")
        self.owner.groups.add(owner_group)
        self.station = FireStation.objects.create(
            name="Dhaka Central", code="D-01", lat=23.72, lng=90.41,
        )
        self.site = Site.objects.create(
            owner=self.owner, name="Guarded Warehouse", site_type="Warehouse", address="Dhaka",
            lat=23.72, lng=90.41,
        )

    def _account_data(self, username, **extra):
        """POST data shared by every account-creation form."""
        data = {
            "username": username,
            "password1": self.PASSWORD,
            "password2": self.PASSWORD,
            "email": "",
            "first_name": "",
            "last_name": "",
        }
        data.update(extra)
        return data

    def test_admin_creates_active_station_officer_with_assigned_password(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse("dashboards:create_user"), self._account_data(
            "nadia.rahman",
            email="new-officer@example.test",
            first_name="Nadia",
            last_name="Rahman",
            role="Station officer",
            station=str(self.station.pk),
            site="",
        ))
        self.assertRedirects(response, reverse("dashboards:admin_panel"), fetch_redirect_response=False)

        user = get_user_model().objects.get(username="nadia.rahman")
        self.assertTrue(user.is_active)
        self.assertTrue(user.check_password(self.PASSWORD))
        self.assertEqual(user.email, "new-officer@example.test")
        self.assertTrue(user.groups.filter(name="Station officer").exists())
        self.assertEqual(user.station_memberships.get().station, self.station)
        self.assertEqual(user.station_memberships.get().role, StationMembership.Role.OFFICER)
        self.assertTrue(AuditEvent.objects.filter(
            actor=self.admin, action="account_created", details__target_user_id=user.pk,
        ).exists())
        self.assertEqual(len(mail.outbox), 0)

        # The new user can sign in straight away with the password the admin chose.
        self.client.logout()
        response = self.client.post(reverse("dashboards:login"), {
            "username": "nadia.rahman", "password": self.PASSWORD,
        })
        self.assertRedirects(response, reverse("dashboards:dispatch"), fetch_redirect_response=False)

    def test_admin_can_create_every_role(self):
        self.client.force_login(self.admin)
        for index, role in enumerate(("Duty operator", "Station officer", "Firefighter",
                                      "Security guard", "Owner / manager", "Platform admin")):
            response = self.client.post(reverse("dashboards:create_user"), self._account_data(
                f"user-{index}", role=role, station=str(self.station.pk), site=str(self.site.pk),
            ))
            self.assertRedirects(response, reverse("dashboards:admin_panel"), fetch_redirect_response=False)
            user = get_user_model().objects.get(username=f"user-{index}")
            self.assertEqual(list(user.groups.values_list("name", flat=True)), [role])
            # A station/site is only kept for the roles that use it.
            self.assertEqual(user.station_memberships.exists(), role in ("Station officer", "Firefighter"))
            self.assertEqual(user.site_memberships.exists(), role == "Security guard")

    def test_admin_create_rejects_bad_passwords_missing_scope_and_duplicates(self):
        self.client.force_login(self.admin)
        url = reverse("dashboards:create_user")
        User = get_user_model()

        # Passwords that do not match.
        self.client.post(url, self._account_data("mismatch", role="Duty operator", password2="Something-Else-123!"))
        # A password that fails Django's validators (too short, all digits).
        self.client.post(url, self._account_data("weak", role="Duty operator", password1="1234", password2="1234"))
        # A guard with no site.
        self.client.post(url, self._account_data("no-site-guard", role="Security guard", site=""))
        # A username that is already taken (case-insensitive).
        self.client.post(url, self._account_data("OWNER", role="Duty operator"))
        # An email that is already taken.
        self.client.post(url, self._account_data("dupe-email", role="Duty operator", email="owner@example.test"))

        for username in ("mismatch", "weak", "no-site-guard", "dupe-email"):
            self.assertFalse(User.objects.filter(username=username).exists(), username)
        self.assertEqual(User.objects.filter(username__iexact="owner").count(), 1)

    def test_only_a_superuser_can_create_a_platform_admin(self):
        staff_admin = get_user_model().objects.create_user("staff-admin", password="staff-pass")
        group, _ = Group.objects.get_or_create(name="Platform admin")
        staff_admin.groups.add(group)
        self.client.force_login(staff_admin)
        self.client.post(reverse("dashboards:create_user"), self._account_data("new-admin", role="Platform admin"))
        self.assertFalse(get_user_model().objects.filter(username="new-admin").exists())

    def test_owner_signup_creates_active_account_and_private_document(self):
        with TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            upload = SimpleUploadedFile(
                "business-license.pdf", b"%PDF-1.4\nexample document", content_type="application/pdf",
            )
            response = self.client.post(reverse("dashboards:owner_signup"), self._account_data(
                "sara.khan",
                first_name="Sara",
                last_name="Khan",
                email="sara@example.test",
                organization_name="Khan Textiles",
                phone="+8801700000000",
                verification_document=upload,
            ))
            self.assertRedirects(response, reverse("dashboards:owner_sites"), fetch_redirect_response=False)
            user = get_user_model().objects.get(username="sara.khan")
            profile = OwnerProfile.objects.get(user=user)
            self.assertTrue(user.is_active)
            self.assertTrue(user.check_password(self.PASSWORD))
            self.assertTrue(user.groups.filter(name="Owner / manager").exists())
            self.assertEqual(profile.organization_name, "Khan Textiles")
            self.assertEqual(profile.phone, "+8801700000000")
            self.assertTrue(Path(profile.verification_document.path).is_file())
            self.assertEqual(len(mail.outbox), 0)

            # The owner is signed in, but only an admin may download the document.
            self.assertEqual(self.client.get(reverse("dashboards:owner_document_download", args=[user.pk])).status_code, 403)
            self.client.force_login(self.admin)
            download = self.client.get(reverse("dashboards:owner_document_download", args=[user.pk]))
            self.assertEqual(download.status_code, 200)
            self.assertTrue(download["Content-Disposition"].startswith("attachment;"))
            self.assertEqual(b"".join(download.streaming_content), b"%PDF-1.4\nexample document")

    def test_public_signup_is_owner_only_and_login_links_to_signup(self):
        response = self.client.get(reverse("dashboards:owner_signup"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Create an owner account")
        self.assertContains(self.client.get(reverse("dashboards:login")), reverse("dashboards:owner_signup"))

        # Extra fields such as "role" are ignored: public sign-up always makes an owner.
        response = self.client.post(reverse("dashboards:owner_signup"), self._account_data(
            "public-owner", first_name="Public", email="public-owner@example.test",
            organization_name="Public Business", phone="", role="Platform admin",
        ))
        self.assertEqual(response.status_code, 302)
        user = get_user_model().objects.get(username="public-owner")
        self.assertEqual(list(user.groups.values_list("name", flat=True)), ["Owner / manager"])
        self.assertFalse(user.is_superuser)

    def test_station_officer_can_add_firefighter_only_to_their_station(self):
        officer = get_user_model().objects.create_user(
            "station-officer", email="officer@example.test", password="officer-pass",
        )
        officer_group, _ = Group.objects.get_or_create(name="Station officer")
        officer.groups.add(officer_group)
        StationMembership.objects.create(
            user=officer, station=self.station, role=StationMembership.Role.OFFICER,
        )
        other_station = FireStation.objects.create(name="South Station", code="S-02", lat=23.6, lng=90.3)
        self.client.force_login(officer)

        response = self.client.post(reverse("dashboards:add_firefighter"), self._account_data(
            "mina.akter",
            first_name="Mina",
            last_name="Akter",
            station_id=str(other_station.pk),  # The endpoint ignores client-selected station IDs.
        ))
        self.assertRedirects(response, reverse("dashboards:dispatch"), fetch_redirect_response=False)
        user = get_user_model().objects.get(username="mina.akter")
        self.assertTrue(user.is_active)
        self.assertTrue(user.check_password(self.PASSWORD))
        self.assertTrue(user.groups.filter(name="Firefighter").exists())
        self.assertEqual(user.station_memberships.get().station, self.station)
        self.assertEqual(user.station_memberships.get().role, StationMembership.Role.FIREFIGHTER)
        self.assertEqual(len(mail.outbox), 0)

    def test_owner_can_add_guard_to_owned_site_only(self):
        data = self._account_data("kamal.guard", first_name="Kamal", last_name="Hossain")
        url = reverse("dashboards:add_site_guard", args=[self.site.pk])

        # The public client is anonymous, so it cannot create a guard account.
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertFalse(get_user_model().objects.filter(username="kamal.guard").exists())

        # Another owner cannot add guards to a site they do not manage.
        other_owner = get_user_model().objects.create_user("other-owner", password="other-pass")
        other_owner.groups.add(Group.objects.get(name="Owner / manager"))
        self.client.force_login(other_owner)
        self.assertEqual(self.client.post(url, data).status_code, 404)

        self.client.force_login(self.owner)
        response = self.client.post(url, data)
        self.assertRedirects(
            response,
            reverse("dashboards:owner_site_detail", args=[self.site.pk]),
            fetch_redirect_response=False,
        )
        user = get_user_model().objects.get(username="kamal.guard")
        self.assertTrue(user.check_password(self.PASSWORD))
        self.assertTrue(user.groups.filter(name="Security guard").exists())
        self.assertEqual(user.site_memberships.get().site, self.site)
        self.assertEqual(user.site_memberships.get().role, SiteMembership.Role.GUARD)

        self.client.logout()
        response = self.client.post(reverse("dashboards:login"), {
            "username": "kamal.guard", "password": self.PASSWORD,
        })
        self.assertRedirects(response, reverse("dashboards:guard_dashboard"), fetch_redirect_response=False)

    def test_owner_can_configure_camera_stream_and_view_database_sensor_readings(self):
        call_command("seed_demo_data", verbosity=0, force=True)
        zone = Zone.objects.create(
            site=self.site, name="Boiler room", ignition=3, fuel=2, people=1, value=2,
            temperature=48.5,
        )
        camera = Device.objects.create(
            site=self.site, zone=zone, identifier="CAM-OWNER-1", kind=Device.Kind.CAMERA,
        )
        Device.objects.create(
            site=self.site, zone=zone, identifier="HS-OWNER-1", kind=Device.Kind.HEAT_SENSOR,
        )
        self.client.force_login(self.owner)
        response = self.client.post(reverse("dashboards:configure_camera_stream", args=[self.site.pk]), {
            "device": str(camera.pk),
            "stream_type": Device.StreamType.MJPEG,
            "stream_url": "https://camera.example.test/live.mjpg",
        })
        self.assertRedirects(
            response,
            reverse("dashboards:owner_site_detail", args=[self.site.pk]),
            fetch_redirect_response=False,
        )
        camera.refresh_from_db()
        self.assertEqual(camera.stream_url, "https://camera.example.test/live.mjpg")
        self.assertEqual(camera.stream_type, Device.StreamType.MJPEG)

        page = self.client.get(reverse("dashboards:owner_site_detail", args=[self.site.pk]))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "https://camera.example.test/live.mjpg")
        self.assertContains(page, "48.5")
        self.assertContains(page, "latest readings saved in the database")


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


class VerificationDocumentTests(TestCase):
    """The admin panel's verification dropdown and its sample document pages."""

    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo_data", verbosity=0, force=True)
        cls.admin = get_user_model().objects.create_superuser(
            "docs-admin", email="docs-admin@example.test", password="docs-admin-pass",
        )
        cls.owner = get_user_model().objects.create_user("docs-owner", password="owner-pass")
        cls.owner.groups.add(Group.objects.get_or_create(name="Owner / manager")[0])

    def test_admin_panel_lists_documents_for_each_pending_request(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("dashboards:admin_panel"))
        pending = SiteVerification.objects.filter(status=SiteVerification.Status.PENDING)
        self.assertContains(response, "data-review-panel", count=pending.count())
        self.assertContains(response, "Trade licence")
        self.assertContains(response, "Fire station registration certificate")

    def test_admin_can_open_every_sample_document(self):
        self.client.force_login(self.admin)
        for request in SiteVerification.objects.filter(status=SiteVerification.Status.PENDING):
            for slug in ("trade-licence", "fire-safety-licence", "floor-plan", "owner-id") if request.kind == "Premises" \
                    else ("station-registration", "officer-appointment", "equipment-inventory"):
                with self.subTest(request=request.name, slug=slug):
                    response = self.client.get(reverse("dashboards:verification_document", args=[request.pk, slug]))
                    self.assertEqual(response.status_code, 200)
                    self.assertContains(response, "SAMPLE")
                    self.assertContains(response, escape(request.name))

    def test_unknown_document_is_404_and_non_admin_is_refused(self):
        request = SiteVerification.objects.filter(kind="Premises").first()
        self.client.force_login(self.admin)
        missing = self.client.get(reverse("dashboards:verification_document", args=[request.pk, "not-a-document"]))
        self.assertEqual(missing.status_code, 404)

        self.client.force_login(self.owner)
        refused = self.client.get(reverse("dashboards:verification_document", args=[request.pk, "trade-licence"]))
        self.assertEqual(refused.status_code, 403)


class OperatorMonitoringTests(TestCase):
    """Duty operators can watch the cameras and sensors of any approved owner location."""

    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo_data", verbosity=0, force=True)
        User = get_user_model()
        cls.operator = User.objects.create_user("monitor-operator", password="operator-pass")
        cls.operator.groups.add(Group.objects.get_or_create(name="Duty operator")[0])
        cls.owner = User.objects.create_user("monitor-owner", password="owner-pass")
        cls.owner.groups.add(Group.objects.get_or_create(name="Owner / manager")[0])

    def test_operator_sees_every_approved_site_and_its_live_readings(self):
        self.client.force_login(self.operator)
        approved = Site.objects.filter(verification_status=Site.VerificationStatus.APPROVED)
        response = self.client.get(reverse("dashboards:operator_monitoring"))
        self.assertEqual(response.status_code, 200)
        for site in approved:
            self.assertContains(response, escape(site.name))

        site = approved.first()
        page = self.client.get(reverse("dashboards:operator_monitoring"), {"site": site.pk})
        self.assertContains(page, reverse("dashboards:api_any_site_sensor_readings", args=[site.pk]))
        readings = self.client.get(reverse("dashboards:api_any_site_sensor_readings", args=[site.pk]))
        self.assertEqual(readings.status_code, 200)
        self.assertIn("sensors", readings.json())

    def test_unapproved_site_is_hidden_and_other_roles_are_refused(self):
        pending_site = Site.objects.create(
            name="Not Yet Approved", site_type="Shop", address="Dhaka", lat=23.7, lng=90.4,
            verification_status=Site.VerificationStatus.PENDING,
        )
        self.client.force_login(self.operator)
        self.assertNotContains(self.client.get(reverse("dashboards:operator_monitoring")), "Not Yet Approved")
        self.assertEqual(
            self.client.get(reverse("dashboards:api_any_site_sensor_readings", args=[pending_site.pk])).status_code, 404,
        )

        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(reverse("dashboards:operator_monitoring")).status_code, 403)


class MonitoringScopeTests(TestCase):
    """Station officers see every approved site; guards see only their assigned sites."""

    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo_data", verbosity=0, force=True)
        User = get_user_model()
        cls.officer = User.objects.create_user("scope-officer", password="officer-pass")
        cls.officer.groups.add(Group.objects.get_or_create(name="Station officer")[0])
        cls.guard = User.objects.create_user("scope-guard", password="guard-pass")
        cls.guard.groups.add(Group.objects.get_or_create(name="Security guard")[0])
        sites = list(Site.objects.filter(verification_status=Site.VerificationStatus.APPROVED).order_by("pk"))
        cls.assigned, cls.unassigned = sites[0], sites[1]
        SiteMembership.objects.create(site=cls.assigned, user=cls.guard, role=SiteMembership.Role.GUARD)

    def test_station_officer_sees_every_approved_site(self):
        self.client.force_login(self.officer)
        response = self.client.get(reverse("dashboards:officer_monitoring"))
        self.assertEqual(response.status_code, 200)
        for site in Site.objects.filter(verification_status=Site.VerificationStatus.APPROVED):
            self.assertContains(response, escape(site.name))
        readings = self.client.get(reverse("dashboards:api_any_site_sensor_readings", args=[self.unassigned.pk]))
        self.assertEqual(readings.status_code, 200)

    def test_guard_sees_only_assigned_sites(self):
        self.client.force_login(self.guard)
        response = self.client.get(reverse("dashboards:guard_monitoring"))
        self.assertContains(response, escape(self.assigned.name))
        self.assertNotContains(response, escape(self.unassigned.name))
        own = self.client.get(reverse("dashboards:api_guard_sensor_readings", args=[self.assigned.pk]))
        other = self.client.get(reverse("dashboards:api_guard_sensor_readings", args=[self.unassigned.pk]))
        self.assertEqual((own.status_code, other.status_code), (200, 404))
        # The all-locations pages and feed stay closed to guards.
        self.assertEqual(self.client.get(reverse("dashboards:officer_monitoring")).status_code, 403)
        self.assertEqual(self.client.get(reverse("dashboards:operator_monitoring")).status_code, 403)
        self.assertEqual(
            self.client.get(reverse("dashboards:api_any_site_sensor_readings", args=[self.unassigned.pk])).status_code, 403,
        )
