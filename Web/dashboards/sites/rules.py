"""Business rules for sites (plain logic, no database access).

Change the camera rule or the cost estimate here and every page, the site planner's
saved devices and the seed command follow.
"""
import math

from ..models import Alert, Site

# Hazard lists older than this are flagged "overdue" on the owner pages.
HAZARD_REVIEW_OVERDUE_DAYS = 90

# What the owner sees for each site status (wording differs from the admin labels).
SITE_STATUS_LABELS = {
    Site.Status.NORMAL: "All normal",
    Site.Status.REVIEW: "Control room checking",
    Site.Status.GUARD: "Fire confirmed · guard checking",
    Site.Status.ESCALATED: "Incident open at station",
}


def is_critical_zone(*, ignition, fuel, people, value, threshold):
    """A zone gets a camera + heat sensor when its total score reaches `threshold`
    (config.critical_total(), 9 by default) or its fuel/hazard score is the maximum 3."""
    return ignition + fuel + people + value >= threshold or fuel == 3


def recommend(zone, threshold):
    """Add total / critical / recommendation keys to a zone dict and return it."""
    zone["total"] = zone["ignition"] + zone["fuel"] + zone["people"] + zone["value"]
    zone["critical"] = is_critical_zone(
        ignition=zone["ignition"], fuel=zone["fuel"], people=zone["people"], value=zone["value"],
        threshold=threshold,
    )
    zone["recommendation"] = "Camera + heat sensor" if zone["critical"] else "Heat sensor only"
    return zone


def hardware_estimate(zones, price_book, sensors_per_board):
    """Itemised hardware cost for zones that already went through recommend()."""
    cameras = sum(1 for zone in zones if zone["critical"])
    heat_only = len(zones) - cameras
    boards = math.ceil(heat_only / sensors_per_board)
    items = [
        {"item": "Camera + heat node (ESP32-CAM + DS18B20)", "qty": cameras, "unit": price_book["camera_node"]},
        {"item": "Heat sensor (DS18B20)", "qty": heat_only, "unit": price_book["heat_sensor"]},
        {"item": "ESP32 board for heat sensors", "qty": boards, "unit": price_book["sensor_board"]},
        {"item": "Guard-post box (button + buzzer)", "qty": 1, "unit": price_book["guard_box"], "estimate": True},
        {"item": "Cables, power adapters, mounting", "qty": 1, "unit": price_book["cables"], "estimate": True},
    ]
    for line in items:
        line["total"] = line["qty"] * line["unit"]
    return {"items": items, "total": sum(line["total"] for line in items)}


def site_status_for(alert_statuses):
    """The site badge follows its most serious live alert, so resolving one alert
    cannot hide another one that is still open."""
    statuses = set(alert_statuses)
    if Alert.Status.ESCALATED in statuses:
        return Site.Status.ESCALATED
    if Alert.Status.GUARD in statuses:
        return Site.Status.GUARD
    if Alert.Status.PENDING in statuses:
        return Site.Status.REVIEW
    return Site.Status.NORMAL
