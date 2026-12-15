"""Every dashboard page renders with the seeded demo data; documents and monitoring scope."""
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.urls import reverse
from django.utils.html import escape

from ..models import (
    Alert,
    Incident,
    SiteMembership,
    Site,
    SiteVerification,
)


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
    """The admin panel's verification dropdown and its supporting document pages."""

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

    def test_admin_can_open_every_supporting_document(self):
        self.client.force_login(self.admin)
        for request in SiteVerification.objects.filter(status=SiteVerification.Status.PENDING):
            for slug in ("trade-licence", "fire-safety-licence", "floor-plan", "owner-id") if request.kind == "Premises" \
                    else ("station-registration", "officer-appointment", "equipment-inventory"):
                with self.subTest(request=request.name, slug=slug):
                    response = self.client.get(reverse("dashboards:verification_document", args=[request.pk, slug]))
                    self.assertEqual(response.status_code, 200)
                    self.assertContains(response, "not a real licence")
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
