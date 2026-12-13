"""End-to-end checks for every page and API flow, written against URLs only.

These tests talk to the site the way a browser does (URL in, page/JSON + database
state out), so they keep working no matter which Python file the code lives in.
They were added before the feature-folder refactor as a safety net.
"""
import json
from datetime import timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from ..models import (
    Alert,
    AuditEvent,
    Device,
    DeviceMaintenance,
    FireStation,
    Hazard,
    HazardClass,
    Incident,
    IncidentUpdate,
    IncidentUpdateAcknowledgement,
    ResponseTeam,
    Site,
    SiteMembership,
    SiteVerification,
    StationMembership,
    Zone,
)


def make_user(username, role=None, **extra):
    """Create a user and, if a role is given, put them in that role's group."""
    user = get_user_model().objects.create_user(username, password="pass-123-word", **extra)
    if role:
        user.groups.add(Group.objects.get_or_create(name=role)[0])
    return user


def post_json(client, url, payload):
    return client.post(url, data=json.dumps(payload), content_type="application/json")


class FlowFixture(TestCase):
    """One station, one approved site with a zone/devices, and a user for every role."""

    def setUp(self):
        self.station = FireStation.objects.create(name="Central Station", code="C-01", lat=23.72, lng=90.39)
        self.far_station = FireStation.objects.create(name="Far Station", code="F-01", lat=24.90, lng=91.80)
        self.owner = make_user("owner", "Owner / manager")
        self.other_owner = make_user("other-owner", "Owner / manager")
        self.operator = make_user("operator", "Duty operator")
        self.guard = make_user("guard", "Security guard")
        self.officer = make_user("officer", "Station officer")
        self.firefighter = make_user("firefighter", "Firefighter")
        self.far_officer = make_user("far-officer", "Station officer")
        StationMembership.objects.create(user=self.officer, station=self.station, role=StationMembership.Role.OFFICER)
        StationMembership.objects.create(user=self.firefighter, station=self.station, role=StationMembership.Role.FIREFIGHTER)
        StationMembership.objects.create(user=self.far_officer, station=self.far_station, role=StationMembership.Role.OFFICER)

        self.site = Site.objects.create(
            owner=self.owner, name="Riverside Plant", site_type="Factory", address="Dhaka",
            lat=23.721, lng=90.391, guard_post="Gate", verification_status=Site.VerificationStatus.APPROVED,
        )
        SiteMembership.objects.create(site=self.site, user=self.guard, role=SiteMembership.Role.GUARD)
        self.zone = Zone.objects.create(site=self.site, name="Boiler", ignition=3, fuel=3, people=2, value=2, temperature=41.0)
        self.camera = Device.objects.create(site=self.site, zone=self.zone, identifier="CAM-T-1", kind=Device.Kind.CAMERA)
        self.sensor = Device.objects.create(
            site=self.site, zone=self.zone, identifier="HS-T-1", kind=Device.Kind.HEAT_SENSOR, last_seen=timezone.now(),
        )
        self.hazard_class = HazardClass.objects.create(name="Flammable gas", examples="LPG")
        self.alert = Alert.objects.create(
            site=self.site, site_name=self.site.name, zone_name=self.zone.name, detection="camera_heat",
            severity="High", status=Alert.Status.PENDING,
        )

    def escalate(self):
        """Escalate the alert through the operator API and return the new incident."""
        self.client.force_login(self.operator)
        response = post_json(self.client, reverse("dashboards:api_alert_action", args=[self.alert.pk]), {"action": "escalate"})
        self.assertEqual(response.status_code, 200, response.content)
        return Incident.objects.get(alert=self.alert)


class LoginAndPublicPagesTests(FlowFixture):
    def test_login_sends_each_role_to_its_home_page(self):
        expected = {
            "operator": "dashboards:control_room",
            "guard": "dashboards:guard_dashboard",
            "officer": "dashboards:dispatch",
            "firefighter": "dashboards:dispatch",
            "owner": "dashboards:owner_sites",
        }
        for username, url_name in expected.items():
            with self.subTest(username=username):
                self.client.logout()
                response = self.client.post(reverse("dashboards:login"), {"username": username, "password": "pass-123-word"})
                self.assertRedirects(response, reverse(url_name), fetch_redirect_response=False)

    def test_login_ignores_unsafe_next_url(self):
        response = self.client.post(reverse("dashboards:login"), {
            "username": "operator", "password": "pass-123-word", "next": "https://evil.example/",
        })
        self.assertRedirects(response, reverse("dashboards:control_room"), fetch_redirect_response=False)

    def test_logout_requires_post(self):
        self.client.force_login(self.operator)
        self.assertEqual(self.client.get(reverse("dashboards:logout")).status_code, 405)
        self.assertRedirects(self.client.post(reverse("dashboards:logout")), reverse("dashboards:login"), fetch_redirect_response=False)

    def test_language_switch_sets_cookie_only_for_known_languages(self):
        response = self.client.get(reverse("dashboards:set_language", args=["bn"]), {"next": "/login/"})
        self.assertRedirects(response, "/login/", fetch_redirect_response=False)
        self.assertEqual(response.cookies["lang"].value, "bn")
        response = self.client.get(reverse("dashboards:set_language", args=["xx"]))
        self.assertNotIn("lang", response.cookies)

    def test_service_worker_is_served_from_site_root(self):
        response = self.client.get(reverse("dashboards:service_worker"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Service-Worker-Allowed"], "/")


class AlertFlowTests(FlowFixture):
    def test_control_room_can_select_an_alert(self):
        self.client.force_login(self.operator)
        response = self.client.get(reverse("dashboards:control_room"), {"alert": self.alert.pk})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["selected"]["id"], self.alert.pk)
        self.assertEqual([item["id"] for item in response.context["open_alerts"]], [self.alert.pk])

    def test_guard_can_cancel_a_countdown_at_their_site_only(self):
        self.client.force_login(self.operator)
        post_json(self.client, reverse("dashboards:api_alert_action", args=[self.alert.pk]), {"action": "confirm"})
        other_site = Site.objects.create(name="Elsewhere", site_type="Shop", address="Dhaka", lat=23.7, lng=90.4)
        other_alert = Alert.objects.create(
            site=other_site, site_name=other_site.name, zone_name="Front", detection="heat_only",
            severity="Low", status=Alert.Status.GUARD,
        )

        self.client.force_login(self.guard)
        page = self.client.get(reverse("dashboards:guard_dashboard"))
        self.assertEqual([item["id"] for item in page.context["alerts"]], [self.alert.pk])
        refused = post_json(self.client, reverse("dashboards:api_alert_action", args=[other_alert.pk]), {"action": "cancel"})
        self.assertEqual(refused.status_code, 403)
        response = post_json(self.client, reverse("dashboards:api_alert_action", args=[self.alert.pk]), {"action": "cancel"})
        self.assertEqual(response.status_code, 200)
        self.alert.refresh_from_db()
        self.assertEqual(self.alert.status, Alert.Status.CANCELLED)

    def test_owner_can_escalate_own_site_and_unknown_action_is_rejected(self):
        self.client.force_login(self.owner)
        url = reverse("dashboards:api_alert_action", args=[self.alert.pk])
        self.assertEqual(post_json(self.client, url, {"action": "explode"}).status_code, 400)
        # An operator-only action is refused for an owner.
        self.assertEqual(post_json(self.client, url, {"action": "confirm"}).status_code, 403)
        response = post_json(self.client, url, {"action": "owner_escalate"})
        self.assertEqual(response.status_code, 200)
        incident = Incident.objects.get(alert=self.alert)
        self.assertEqual(incident.station, self.station)  # the nearest station is chosen
        self.assertEqual(incident.source, "owner_escalate")

    def test_invalid_transition_returns_json_400(self):
        self.client.force_login(self.operator)
        url = reverse("dashboards:api_alert_action", args=[self.alert.pk])
        self.assertEqual(post_json(self.client, url, {"action": "false_alarm"}).status_code, 200)
        response = post_json(self.client, url, {"action": "confirm"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("error", response.json())

    def test_deadline_command_reports_processed_alerts(self):
        self.alert.verification_deadline = timezone.now() - timedelta(seconds=1)
        self.alert.save(update_fields=["verification_deadline"])
        output = StringIO()
        call_command("process_alert_deadlines", stdout=output)
        self.assertIn("Processed 1 expired alert(s).", output.getvalue())
        self.assertTrue(Incident.objects.filter(alert=self.alert).exists())


class IncidentFlowTests(FlowFixture):
    def test_dispatch_page_permissions_differ_for_officer_and_firefighter(self):
        self.escalate()
        self.client.force_login(self.officer)
        officer_page = self.client.get(reverse("dashboards:dispatch"))
        self.assertTrue(officer_page.context["can_assign"])
        self.assertTrue(officer_page.context["can_add_firefighters"])
        self.assertEqual(len(officer_page.context["incidents"]), 1)

        self.client.force_login(self.firefighter)
        firefighter_page = self.client.get(reverse("dashboards:dispatch"))
        self.assertFalse(firefighter_page.context["can_assign"])
        self.assertTrue(firefighter_page.context["can_communicate"])

    def test_team_assignment_api_is_limited_to_the_incident_station(self):
        incident = self.escalate()
        team = ResponseTeam.objects.create(station=self.station, name="Alpha", members=4)
        url = reverse("dashboards:api_assign_teams", args=[incident.pk])

        self.client.force_login(self.far_officer)
        self.assertEqual(post_json(self.client, url, {"team_ids": [team.pk]}).status_code, 403)

        self.client.force_login(self.officer)
        self.assertEqual(post_json(self.client, url, {"team_ids": "nope"}).status_code, 400)
        response = post_json(self.client, url, {"team_ids": [team.pk]})
        self.assertEqual(response.json()["team_ids"], [team.pk])
        log = self.client.get(reverse("dashboards:incident_log"))
        timeline_labels = [row[1] for row in log.context["log"][0]["timeline"]]
        self.assertIn("Team assigned", timeline_labels)

    def test_incident_updates_can_be_posted_read_and_acknowledged_once(self):
        incident = self.escalate()
        self.client.force_login(self.officer)
        response = self.client.post(reverse("dashboards:post_incident_update", args=[incident.pk]), {"message": "  Crew on scene  "})
        self.assertRedirects(response, reverse("dashboards:dispatch"), fetch_redirect_response=False)
        update = IncidentUpdate.objects.get(incident=incident)
        self.assertEqual(update.message, "Crew on scene")

        self.client.force_login(self.firefighter)
        feed = self.client.get(reverse("dashboards:api_dispatch_incident_updates", args=[self.station.pk])).json()
        self.assertEqual(feed["active_incident_ids"], [incident.pk])
        self.assertFalse(feed["incidents"][0]["updates"][0]["acknowledged"])
        ack_url = reverse("dashboards:api_acknowledge_incident_update", args=[update.pk])
        self.assertTrue(self.client.post(ack_url).json()["created"])
        self.assertFalse(self.client.post(ack_url).json()["created"])
        self.client.post(reverse("dashboards:acknowledge_incident_update", args=[update.pk]))
        self.assertEqual(IncidentUpdateAcknowledgement.objects.filter(update=update).count(), 1)
        self.assertEqual(AuditEvent.objects.filter(action="incident_update_acknowledged").count(), 1)

        # A station that does not own the incident cannot read or acknowledge it.
        self.client.force_login(self.far_officer)
        self.assertEqual(self.client.get(reverse("dashboards:api_dispatch_incident_updates", args=[self.station.pk])).status_code, 404)
        self.assertEqual(self.client.post(ack_url).status_code, 403)

    def test_closing_an_incident_releases_teams_and_closes_the_alert(self):
        incident = self.escalate()
        team = ResponseTeam.objects.create(station=self.station, name="Bravo", members=5, incident=incident)
        url = reverse("dashboards:close_incident", args=[incident.pk])

        self.client.force_login(self.far_officer)
        self.assertEqual(self.client.post(url, {"outcome": "resolved", "summary": "Done"}).status_code, 404)

        self.client.force_login(self.officer)
        self.client.post(url, {"outcome": "resolved", "summary": ""})  # missing summary: nothing changes
        incident.refresh_from_db()
        self.assertEqual(incident.status, Incident.Status.ACTIVE)

        response = self.client.post(url, {"outcome": "resolved", "summary": "Fire out", "after_action_notes": "Check valves"})
        self.assertRedirects(response, reverse("dashboards:incident_log"), fetch_redirect_response=False)
        incident.refresh_from_db()
        team.refresh_from_db()
        self.alert.refresh_from_db()
        self.site.refresh_from_db()
        self.assertEqual(incident.status, Incident.Status.CLOSED)
        self.assertEqual(incident.closed_by, self.officer)
        self.assertIsNone(team.incident)
        self.assertEqual(self.alert.status, Alert.Status.CLOSED)
        self.assertEqual(self.site.status, Site.Status.NORMAL)
        # Updates cannot be posted to a closed incident.
        self.client.post(reverse("dashboards:post_incident_update", args=[incident.pk]), {"message": "late"})
        self.assertFalse(IncidentUpdate.objects.filter(incident=incident).exists())

    def test_incident_log_search_filters_by_text(self):
        self.escalate()
        self.client.force_login(self.officer)
        self.assertEqual(len(self.client.get(reverse("dashboards:incident_log"), {"q": "Riverside"}).context["log"]), 1)
        self.assertEqual(len(self.client.get(reverse("dashboards:incident_log"), {"q": "no-such-text"}).context["log"]), 0)


class OwnerSiteFlowTests(FlowFixture):
    def test_owner_can_add_hazard_and_mark_profile_reviewed(self):
        self.client.force_login(self.owner)
        url = reverse("dashboards:api_add_hazard", args=[self.site.pk])
        bad_zone = post_json(self.client, url, {"material": "LPG", "hazard_class": "Flammable gas", "quantity": "2", "zone": "Nope"})
        self.assertEqual(bad_zone.status_code, 400)
        response = post_json(self.client, url, {"material": "LPG", "hazard_class": "Flammable gas", "quantity": "2 cylinders", "zone": "Boiler"})
        self.assertEqual(response.status_code, 201, response.content)
        self.assertTrue(Hazard.objects.filter(site=self.site, material="LPG", zone=self.zone).exists())

        reviewed = self.client.post(reverse("dashboards:api_mark_reviewed", args=[self.site.pk]))
        self.assertEqual(reviewed.json()["reviewed"], timezone.localdate().isoformat())

        self.client.force_login(self.other_owner)
        self.assertEqual(post_json(self.client, url, {"material": "X", "hazard_class": "Flammable gas", "quantity": "1", "zone": "Boiler"}).status_code, 404)

    def test_owner_can_log_maintenance_for_own_devices_only(self):
        url = reverse("dashboards:log_device_maintenance", args=[self.site.pk])
        self.client.force_login(self.other_owner)
        self.assertEqual(self.client.post(url, {"device": self.sensor.pk, "kind": "inspection"}).status_code, 404)

        self.client.force_login(self.owner)
        response = self.client.post(url, {"device": self.sensor.pk, "kind": "repair", "notes": " Replaced probe "})
        self.assertRedirects(response, reverse("dashboards:owner_site_detail", args=[self.site.pk]), fetch_redirect_response=False)
        record = DeviceMaintenance.objects.get(device=self.sensor)
        self.assertEqual((record.kind, record.notes, record.performed_by), ("repair", "Replaced probe", self.owner))
        self.assertTrue(AuditEvent.objects.filter(action="device_maintenance_logged", site=self.site).exists())

    def test_owner_sensor_api_is_scoped_to_managed_sites(self):
        url = reverse("dashboards:api_site_sensor_readings", args=[self.site.pk])
        self.client.force_login(self.other_owner)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.owner)
        data = self.client.get(url).json()
        self.assertEqual([row["id"] for row in data["sensors"]], [self.sensor.pk])
        self.assertEqual(data["sensors"][0]["temperature"], 41.0)
        self.assertEqual(data["sensors"][0]["health"], "online")
        self.assertEqual({row["id"] for row in data["devices"]}, {self.camera.pk, self.sensor.pk})

    def test_new_site_gets_cameras_only_for_critical_zones(self):
        self.client.force_login(self.owner)
        response = self.client.post(reverse("dashboards:api_create_site"), {
            "name": "Two Zone Site", "site_type": "Warehouse", "camera_setup": "kit", "address": "Dhaka",
            "guard_post": "", "lat": "23.7", "lng": "90.4",
            "zones": json.dumps([
                {"name": "Store", "ignition": 1, "fuel": 1, "people": 1, "value": 1},
                {"name": "Fuel room", "ignition": 1, "fuel": 3, "people": 1, "value": 1},
            ]),
        })
        self.assertEqual(response.status_code, 201, response.content)
        site = Site.objects.get(name="Two Zone Site")
        self.assertEqual(site.devices.filter(kind=Device.Kind.HEAT_SENSOR).count(), 2)
        self.assertEqual(list(site.devices.filter(kind=Device.Kind.CAMERA).values_list("zone__name", flat=True)), ["Fuel room"])
        self.assertIn("2 zones", site.verification_requests.get().detail)


class AdminFlowTests(FlowFixture):
    def setUp(self):
        super().setUp()
        self.admin = get_user_model().objects.create_superuser("root", password="root-pass-123")

    def test_admin_can_approve_a_site_verification(self):
        pending_site = Site.objects.create(name="Waiting Site", site_type="Shop", address="Dhaka", lat=23.7, lng=90.4)
        request = SiteVerification.objects.create(site=pending_site, kind="Premises", name=pending_site.name)
        self.client.force_login(self.admin)
        response = post_json(self.client, reverse("dashboards:api_review_verification", args=[request.pk]), {"decision": "approved"})
        self.assertEqual(response.json()["status"], "approved")
        pending_site.refresh_from_db()
        self.assertEqual(pending_site.verification_status, Site.VerificationStatus.APPROVED)
        self.assertTrue(AuditEvent.objects.filter(action="verification_reviewed", site=pending_site).exists())

    def test_role_change_protects_superusers_and_self(self):
        self.client.force_login(self.admin)
        other_root = get_user_model().objects.create_superuser("root2", password="root-pass-456")
        response = post_json(self.client, reverse("dashboards:api_change_user_role", args=[other_root.pk]), {"role": "Duty operator"})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(post_json(self.client, reverse("dashboards:api_change_user_role", args=[self.owner.pk]), {"role": "Wizard"}).status_code, 400)

        plain_admin = make_user("plain-admin", "Platform admin")
        self.client.force_login(plain_admin)
        response = post_json(self.client, reverse("dashboards:api_change_user_role", args=[plain_admin.pk]), {"role": "Duty operator"})
        self.assertEqual(response.status_code, 409)
        response = post_json(self.client, reverse("dashboards:api_change_user_role", args=[self.owner.pk]), {"role": "Platform admin"})
        self.assertEqual(response.status_code, 403)

    def test_owner_document_download_404_without_upload(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("dashboards:owner_document_download", args=[self.owner.pk])).status_code, 404)


class FirefighterMonitoringTests(FlowFixture):
    def test_firefighter_sees_sites_nearest_to_their_station_only(self):
        far_site = Site.objects.create(
            name="Far Site", site_type="Shop", address="Sylhet", lat=24.9, lng=91.8,
            verification_status=Site.VerificationStatus.APPROVED,
        )
        self.client.force_login(self.firefighter)
        page = self.client.get(reverse("dashboards:firefighter_monitoring"), {"site": self.site.pk})
        names = [entry["site"].name for entry in page.context["monitoring_sites"]]
        self.assertEqual(names, ["Riverside Plant"])
        self.assertEqual(page.context["selected_monitoring"]["site"], self.site)
        near = self.client.get(reverse("dashboards:api_firefighter_sensor_readings", args=[self.site.pk]))
        far = self.client.get(reverse("dashboards:api_firefighter_sensor_readings", args=[far_site.pk]))
        self.assertEqual((near.status_code, far.status_code), (200, 404))
