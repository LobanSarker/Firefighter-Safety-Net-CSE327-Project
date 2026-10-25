"""Database-backed demo data and presentation helpers for the dashboards.

The demonstration scenario itself lives in the SQLite database. Load it with
``python manage.py seed_demo_data``; the JSON fixture is only the repeatable seed
source for a new checkout or an intentionally reset database.
"""
import math
from copy import deepcopy
from datetime import date

from django.core.exceptions import ImproperlyConfigured
from django.db.utils import DatabaseError
from django.utils import timezone

from .models import DemoDataset


SITE_STATUS_LABELS = {
    "normal": "All normal",
    "review": "Control room checking",
    "guard": "Fire confirmed · guard checking",
    "escalated": "Fire service on the way",
}

DETECTION_LABELS = {
    "camera_heat": "Camera + heat",
    "heat_only": "Heat warning",
    "camera_only": "Camera only",
}

STATUS_LABELS = {
    "pending": "Waiting for operator",
    "guard": "Guard countdown",
    "false_alarm": "False alarm",
    "cancelled": "Cancelled by guard",
    "escalated": "Sent to fire station",
}

SEVERITY_ORDER = {"High": 0, "Medium": 1, "Low": 2}


def _dataset(key):
    """Return one seeded dataset from the database or explain how to load it."""
    try:
        payload = DemoDataset.objects.values_list("payload", flat=True).get(key=key)
    except DemoDataset.DoesNotExist as exc:
        raise ImproperlyConfigured(
            f"Demo dataset '{key}' is missing. Run 'python manage.py migrate' and "
            "'python manage.py seed_demo_data'."
        ) from exc
    except DatabaseError as exc:
        raise ImproperlyConfigured(
            "The demo database is unavailable. Run 'python manage.py migrate' and "
            "'python manage.py seed_demo_data'."
        ) from exc
    return deepcopy(payload)


def recommend(zone, critical_total):
    """Add the total score and the camera/sensor recommendation to a zone dict."""
    total = zone["ignition"] + zone["fuel"] + zone["people"] + zone["value"]
    zone["total"] = total
    zone["critical"] = total >= critical_total or zone["fuel"] == 3
    zone["recommendation"] = "Camera + heat sensor" if zone["critical"] else "Heat sensor only"
    return zone


def hardware_estimate(zones, price_book, sensors_per_board):
    """Calculate the sample hardware cost for a site's zones."""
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


def _prepare_site(site_data, threshold, price_book, sensors_per_board):
    """Work out scores, device counts, review dates and estimates for a site."""
    if isinstance(site_data.get("hazards_reviewed"), str):
        site_data["hazards_reviewed"] = date.fromisoformat(site_data["hazards_reviewed"])
    for zone in site_data["zones"]:
        recommend(zone, threshold)
    site_data["camera_count"] = sum(1 for zone in site_data["zones"] if zone["critical"])
    site_data["sensor_count"] = len(site_data["zones"])
    site_data["offline_count"] = sum(1 for zone in site_data["zones"] if zone.get("offline"))
    site_data["status_label"] = SITE_STATUS_LABELS[site_data["status"]]
    site_data["hazards_age_days"] = (timezone.localdate() - site_data["hazards_reviewed"]).days
    site_data["hazards_overdue"] = site_data["hazards_age_days"] > 90
    site_data["estimate"] = hardware_estimate(site_data["zones"], price_book, sensors_per_board)


def sites():
    result = _dataset("sites")
    threshold = critical_total()
    price_book = prices()
    board_capacity = sensors_per_board()
    for site_data in result:
        _prepare_site(site_data, threshold, price_book, board_capacity)
    return result


def site(site_id):
    return next((item for item in sites() if item["id"] == site_id), None)


def zone_templates():
    return _dataset("zone_templates")


def hazard_class_names():
    return _dataset("hazard_class_names")


def critical_total():
    return _dataset("critical_total")


def prices():
    return _dataset("prices")


def sensors_per_board():
    return _dataset("sensors_per_board")


def alerts():
    result = _dataset("alerts")
    for alert_data in result:
        alert_data["detection_label"] = DETECTION_LABELS[alert_data["detection"]]
        alert_data["status_label"] = STATUS_LABELS[alert_data["status"]]
    return result


def alert(alert_id):
    return next((item for item in alerts() if item["id"] == alert_id), None)


def alerts_for_site(site_id):
    """Confirmed alerts an owner can see for one site."""
    return [item for item in alerts() if item["site_id"] == site_id and item["status"] in ("guard", "escalated")]


def distance_km(lat1, lng1, lat2, lng2):
    """Straight-line distance between two GPS points, rounded to 0.1 km."""
    earth_radius_km = 6371
    p1, p2 = math.radians(lat1), math.radians(lat2)
    delta_lat, delta_lng = math.radians(lat2 - lat1), math.radians(lng2 - lng1)
    a = math.sin(delta_lat / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(delta_lng / 2) ** 2
    return round(2 * earth_radius_km * math.asin(math.sqrt(a)), 1)


def incidents():
    """Active station escalations, sorted by severity and distance."""
    station_data = station()
    team_data = teams()
    result = _dataset("incidents")
    for incident in result:
        incident["distance_km"] = distance_km(
            station_data["lat"], station_data["lng"], incident["lat"], incident["lng"]
        )
        incident["badges"] = sorted({hazard["hazard_class"] for hazard in incident["hazards"]})
        incident["teams"] = [team["name"] for team in team_data if team["incident"] == incident["id"]]
    return sorted(result, key=lambda item: (SEVERITY_ORDER[item["severity"]], item["distance_km"]))


def teams():
    result = _dataset("teams")
    for team in result:
        team["status"] = "Assigned" if team["incident"] else "Available"
    return result


def station():
    return _dataset("station")


def incident_log():
    return _dataset("incident_log")


def _add_bar_widths(rows):
    """Give each chart row a percentage width, with the largest bar at 100%."""
    top = max(row["value"] for row in rows) or 1
    for row in rows:
        row["pct"] = round(row["value"] * 100 / top)
    return rows


def station_analytics():
    result = _dataset("station_analytics")
    _add_bar_widths(result["by_hazard"])
    _add_bar_widths(result["by_hour"])
    return result


def pending_verifications():
    return _dataset("pending_verifications")


def users():
    return _dataset("users")


def roles():
    return _dataset("roles")


def hazard_classes():
    return _dataset("hazard_classes")


def model_versions():
    result = _dataset("model_versions")
    targets = model_targets()
    for version in result:
        version["meets_target"] = (
            version["recall"] >= targets["recall"] and version["precision"] >= targets["precision"]
        )
    return result


def model_targets():
    return _dataset("model_targets")


def platform_analytics():
    result = _dataset("platform_analytics")
    _add_bar_widths(result["outcomes"])
    return result


def landing():
    """Everything the public landing page needs, read from the database."""
    return {
        "stats": _dataset("problem_stats"),
        "steps": _dataset("steps"),
        "hierarchy": _dataset("hierarchy"),
        "plans": _dataset("plans"),
        "team": _dataset("project_team"),
        "school_estimate": sites()[0]["estimate"]["total"],
    }
