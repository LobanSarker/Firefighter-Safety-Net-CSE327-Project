"""Alert, incident and verification workflows tested at the action level."""
import json
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from ..admin_panel.actions import review_verification
from ..alerts.actions import apply_alert_action
from ..alerts.deadlines import process_alert_deadlines, process_expired_guard_alerts
from ..incidents.actions import assign_teams
from ..models import (
    Alert,
    AuditEvent,
    FireStation,
    Hazard,
    HazardClass,
    Incident,
    ResponseTeam,
    Site,
    SiteVerification,
    Zone,
)
from ..sites.forms import SiteSubmissionForm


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
            review_verification(verification.pk, SiteVerification.Status.REJECTED, self.operator)
        review_verification(verification.pk, SiteVerification.Status.REJECTED, self.operator, "Missing fire certificate")
        verification.refresh_from_db()
        self.assertEqual(verification.status, SiteVerification.Status.REJECTED)
        with self.assertRaises(ValidationError):
            review_verification(verification.pk, SiteVerification.Status.APPROVED, self.operator)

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
