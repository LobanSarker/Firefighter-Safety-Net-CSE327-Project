"""Plain business rules: no web requests, almost no database."""
from django.test import SimpleTestCase, TestCase

from ..alerts.rules import ACTIONS
from ..core import config
from ..core.geo import distance_km
from ..core.roles import ROLE_NAMES
from ..models import Alert, Site
from ..public.queries import school_hardware_cost
from ..sites.rules import hardware_estimate, is_critical_zone, recommend, site_status_for

PRICES = {"camera_node": 1000, "heat_sensor": 100, "sensor_board": 300, "guard_box": 500, "cables": 200}


class SiteRuleTests(SimpleTestCase):
    def test_camera_rule_uses_total_score_or_maximum_fuel(self):
        self.assertTrue(is_critical_zone(ignition=3, fuel=2, people=2, value=2, threshold=9))
        self.assertFalse(is_critical_zone(ignition=2, fuel=2, people=2, value=2, threshold=9))
        self.assertTrue(is_critical_zone(ignition=1, fuel=3, people=1, value=1, threshold=9))

    def test_hardware_estimate_counts_boards_per_heat_sensors(self):
        zones = [recommend({"ignition": 1, "fuel": 1, "people": 1, "value": 1}, 9) for _ in range(5)]
        zones.append(recommend({"ignition": 1, "fuel": 3, "people": 1, "value": 1}, 9))
        estimate = hardware_estimate(zones, PRICES, sensors_per_board=4)
        quantities = [line["qty"] for line in estimate["items"]]
        self.assertEqual(quantities, [1, 5, 2, 1, 1])  # 1 camera, 5 heat sensors on 2 boards
        self.assertEqual(estimate["total"], 1000 + 500 + 600 + 500 + 200)

    def test_site_badge_follows_most_serious_alert(self):
        self.assertEqual(site_status_for([Alert.Status.PENDING, Alert.Status.ESCALATED]), Site.Status.ESCALATED)
        self.assertEqual(site_status_for([Alert.Status.PENDING, Alert.Status.GUARD]), Site.Status.GUARD)
        self.assertEqual(site_status_for([Alert.Status.PENDING]), Site.Status.REVIEW)
        self.assertEqual(site_status_for([Alert.Status.CLOSED, Alert.Status.FALSE_ALARM]), Site.Status.NORMAL)


class AlertRuleTests(SimpleTestCase):
    def test_every_action_names_a_real_role_and_status(self):
        statuses = set(Alert.Status.values)
        for name, rule in ACTIONS.items():
            with self.subTest(action=name):
                self.assertIn(rule.role, ROLE_NAMES)
                self.assertIn(rule.site_check, ("", "guard", "owner"))
                self.assertTrue(set(rule.from_statuses) <= statuses)
                self.assertIn(rule.to_status, statuses)
                self.assertEqual(rule.opens_incident, rule.to_status == Alert.Status.ESCALATED)


class GeoTests(SimpleTestCase):
    def test_distance_is_symmetric_and_zero_for_the_same_point(self):
        self.assertEqual(distance_km(23.7, 90.4, 23.7, 90.4), 0)
        self.assertEqual(distance_km(23.7, 90.4, 24.9, 91.8), distance_km(24.9, 91.8, 23.7, 90.4))


class ConfigTests(TestCase):
    def test_critical_total_has_a_default_before_seeding(self):
        self.assertEqual(config.critical_total(), config.DEFAULT_CRITICAL_TOTAL)

    def test_home_page_example_uses_the_school_template(self):
        from django.core.management import call_command
        call_command("seed_demo_data", verbosity=0, force=True)
        school = [recommend(dict(zone), config.critical_total()) for zone in config.zone_templates()["School"]]
        expected = hardware_estimate(school, config.prices(), config.sensors_per_board())["total"]
        self.assertEqual(school_hardware_cost(), expected)
