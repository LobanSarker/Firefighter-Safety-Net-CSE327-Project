"""An alert the operator put on Monitoring can still be escalated or closed (it used to stay open for good)."""
import json
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from ..alerts.actions import raise_camera_alert
from ..models import Alert, Device, FireStation, Incident, Site


class MonitoringAlertTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.operator = User.objects.create_user("operator", password="operator-pass")
        self.operator.groups.add(Group.objects.get_or_create(name="Duty operator")[0])
        owner = User.objects.create_user("owner", password="owner-pass")
        self.site = Site.objects.create(
            owner=owner, name="Godown", site_type="Warehouse", address="Dhaka", lat=23.72, lng=90.39,
        )
        FireStation.objects.create(name="North Station", code="N-01", lat=23.7, lng=90.4)
        Device.objects.create(site=self.site, identifier="CAM-9", kind=Device.Kind.CAMERA)
        self.alert = Alert.objects.create(
            site=self.site, site_name=self.site.name, zone_name="Store", severity="High",
            status=Alert.Status.MONITORING, camera="CAM-9",
            detected_at=timezone.now() - timedelta(minutes=10),
        )
        self.client.force_login(self.operator)

    def act(self, action):
        return self.client.post(
            reverse("dashboards:api_alert_action", args=[self.alert.pk]),
            data=json.dumps({"action": action}), content_type="application/json",
        )

    def test_control_room_shows_escalate_and_false_alarm_for_a_monitoring_alert(self):
        page = self.client.get(reverse("dashboards:control_room"), {"alert": self.alert.pk}).content.decode()
        self.assertIn('data-action="escalate"', page)
        self.assertIn('data-action="false_alarm"', page)

    def test_operator_can_escalate_a_monitoring_alert(self):
        self.assertEqual(self.act("escalate").status_code, 200)
        self.alert.refresh_from_db()
        self.assertEqual(self.alert.status, Alert.Status.ESCALATED)
        self.assertTrue(Incident.objects.filter(alert=self.alert).exists())

    def test_false_alarm_closes_it_and_the_camera_can_alert_again(self):
        self.assertIsNone(raise_camera_alert("CAM-9", fire_confidence=0.9, smoke_confidence=0, summary="fire"))
        self.assertEqual(self.act("false_alarm").status_code, 200)
        self.alert.refresh_from_db()
        self.assertEqual(self.alert.status, Alert.Status.FALSE_ALARM)
        self.assertIsNotNone(raise_camera_alert("CAM-9", fire_confidence=0.9, smoke_confidence=0, summary="fire"))
