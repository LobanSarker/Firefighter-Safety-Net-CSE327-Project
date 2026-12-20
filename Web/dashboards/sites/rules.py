"""Business rules for sites (plain logic, no database access).

Change the risk rule or the cost estimate here and every page and the seed command follow.
Every zone gets a camera; the risk score only marks the high-risk ("critical") zones.
"""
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
    """A zone is high-risk ("critical") when its total score reaches `threshold`
    (config.critical_total(), 9 by default) or its fuel/hazard score is the maximum 3."""
    return ignition + fuel + people + value >= threshold or fuel == 3


def recommend(zone, threshold):
    """Add total / critical / recommendation keys to a zone dict and return it."""
    zone["total"] = zone["ignition"] + zone["fuel"] + zone["people"] + zone["value"]
    zone["critical"] = is_critical_zone(
        ignition=zone["ignition"], fuel=zone["fuel"], people=zone["people"], value=zone["value"],
        threshold=threshold,
    )
    zone["recommendation"] = "Camera"  # every zone gets one; the AI watches it for fire
    return zone


def hardware_estimate(zones, price_book):
    """Itemised hardware cost: one AI camera per zone, the guard-post box and cabling."""
    items = [
        {"item": "AI camera (ESP32-CAM)", "qty": len(zones), "unit": price_book["camera"]},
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
