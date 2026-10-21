"""
Sample data for the frontend, used until the backend is ready.

Every function here returns plain Python dicts/lists. When the backend team adds the
real models and API, each view only needs to swap its `mock_data.xxx()` call for a real
query; the templates stay the same as long as the field names match.

The sample story (all names, places and quantities are made up for the demo):
  * Abdul Karim owns three sites: the sample school from the proposal deck, a chemical
    godown in Chawkbazar and a grocery store.
  * The Safety Control Room has three alerts waiting for a verdict and one alert in the
    guard's 60 s countdown (at the grocery store).
  * Lalbagh Fire Station (Station 07) is handling four escalations at once, like the
    multi-location dispatch board on slide 13.

Sections in this file:
  1. Critical-point framework (zone scoring) and hardware prices
  2. Owner sites
  3. Control-room alerts
  4. Fire station: incidents, teams, incident log and analytics
  5. Platform admin
  6. Public website (landing page) content
"""
import math
from datetime import date

# The "today" used by the sample data, so day counts stay the same whenever the demo runs.
TODAY = date(2026, 10, 21)


# ===========================================================================
# 1. Critical-point framework (slides 14-18)
#    Rate each zone 1-3 on four factors. Total >= 9, or fuel and hazard == 3
#    -> camera + heat sensor; every other zone -> heat sensor only.
# ===========================================================================
CRITICAL_TOTAL = 9

# Hardware prices from slide 18 (BDTronics / TechShopBD, Oct 2026). "~" means estimate.
PRICES = {
    "camera_node": 1310,    # ESP32-CAM + DS18B20 heat sensor, one per critical zone
    "heat_sensor": 210,     # DS18B20, one per heat-only zone
    "sensor_board": 490,    # ESP32 board that reads several heat sensors on one cable
    "guard_box": 800,       # ~ ESP32 + Cancel button + buzzer at the guard post
    "cables": 2000,         # ~ cables, power adapters, mounting
}
SENSORS_PER_BOARD = 4       # one ESP32 board per wing; we assume ~4 heat sensors per board


def recommend(zone):
    """Add the total score and the camera/sensor recommendation to a zone dict."""
    total = zone["ignition"] + zone["fuel"] + zone["people"] + zone["value"]
    zone["total"] = total
    zone["critical"] = total >= CRITICAL_TOTAL or zone["fuel"] == 3
    zone["recommendation"] = "Camera + heat sensor" if zone["critical"] else "Heat sensor only"
    return zone


def hardware_estimate(zones):
    """
    Hardware cost for a site, worked out the same way as slide 18.
    Returns a list of line items and the total, so the template can show a small table.
    """
    cameras = sum(1 for z in zones if z["critical"])
    heat_only = len(zones) - cameras
    boards = math.ceil(heat_only / SENSORS_PER_BOARD)

    items = [
        {"item": "Camera + heat node (ESP32-CAM + DS18B20)", "qty": cameras, "unit": PRICES["camera_node"]},
        {"item": "Heat sensor (DS18B20)", "qty": heat_only, "unit": PRICES["heat_sensor"]},
        {"item": "ESP32 board for heat sensors", "qty": boards, "unit": PRICES["sensor_board"]},
        {"item": "Guard-post box (button + buzzer)", "qty": 1, "unit": PRICES["guard_box"], "estimate": True},
        {"item": "Cables, power adapters, mounting", "qty": 1, "unit": PRICES["cables"], "estimate": True},
    ]
    for line in items:
        line["total"] = line["qty"] * line["unit"]
    return {"items": items, "total": sum(line["total"] for line in items)}


# Starting zone lists per business type (slide 15). The "Add site" page offers these as
# templates so an owner doesn't start from an empty form. Scores are suggestions only.
ZONE_TEMPLATES = {
    "School": [
        {"name": "Main entrance & staircase", "ignition": 2, "fuel": 1, "people": 3, "value": 3},
        {"name": "Electrical room", "ignition": 3, "fuel": 2, "people": 1, "value": 3},
        {"name": "Generator room", "ignition": 3, "fuel": 3, "people": 1, "value": 2},
        {"name": "Science lab & chemical store", "ignition": 2, "fuel": 3, "people": 2, "value": 2},
        {"name": "Canteen kitchen", "ignition": 3, "fuel": 3, "people": 2, "value": 2},
        {"name": "Computer lab", "ignition": 2, "fuel": 1, "people": 2, "value": 3},
        {"name": "Library", "ignition": 1, "fuel": 2, "people": 2, "value": 2},
        {"name": "Classroom 1", "ignition": 1, "fuel": 1, "people": 3, "value": 1},
        {"name": "Classroom 2", "ignition": 1, "fuel": 1, "people": 3, "value": 1},
        {"name": "Classroom 3", "ignition": 1, "fuel": 1, "people": 3, "value": 1},
        {"name": "Staff room", "ignition": 1, "fuel": 1, "people": 1, "value": 2},
        {"name": "Storeroom", "ignition": 1, "fuel": 2, "people": 1, "value": 1},
    ],
    "Warehouse": [
        {"name": "Chemical / flammable storage", "ignition": 2, "fuel": 3, "people": 1, "value": 3},
        {"name": "Battery & forklift charging", "ignition": 3, "fuel": 2, "people": 1, "value": 3},
        {"name": "Electrical panel & generator", "ignition": 3, "fuel": 2, "people": 1, "value": 3},
        {"name": "Loading bay", "ignition": 2, "fuel": 2, "people": 2, "value": 3},
        {"name": "Racking aisles", "ignition": 1, "fuel": 2, "people": 1, "value": 2},
        {"name": "Packing area", "ignition": 1, "fuel": 2, "people": 2, "value": 1},
        {"name": "Office", "ignition": 1, "fuel": 1, "people": 1, "value": 1},
    ],
    "Grocery store": [
        {"name": "Electrical panel & fridge compressors", "ignition": 3, "fuel": 2, "people": 1, "value": 3},
        {"name": "LPG cylinder / cooking area", "ignition": 3, "fuel": 3, "people": 1, "value": 2},
        {"name": "Back storeroom (oil, aerosols, matches)", "ignition": 1, "fuel": 3, "people": 1, "value": 2},
        {"name": "Sales aisles", "ignition": 1, "fuel": 2, "people": 3, "value": 2},
        {"name": "Checkout counter", "ignition": 2, "fuel": 1, "people": 2, "value": 1},
        {"name": "Small office", "ignition": 1, "fuel": 1, "people": 1, "value": 1},
    ],
}

# Hazard classes an owner can pick from (managed by the admin, see HAZARD_CLASSES below).
HAZARD_CLASS_NAMES = [
    "Flammable liquid", "Flammable gas", "Flammable solid", "Oxidizer", "Corrosive", "Toxic",
    "Water-reactive", "Ordinary goods",
]


# ===========================================================================
# 2. Owner sites
#    status: "normal", "review" (control room is checking an alert),
#            "guard" (fire confirmed, guard countdown running), "escalated"
#    Each zone: four scores (1-3), the latest temperature, and whether its devices
#    are online. "simulated" marks the demo zone played by a simulated sensor.
# ===========================================================================
SITES = [
    {
        "id": 1,
        "name": "Sunrise School (sample)",
        "type": "School",
        "address": "Road 7, Dhanmondi, Dhaka",
        "lat": 23.7465, "lng": 90.3760,
        "guard_post": "Main gate",
        "status": "review",
        "hazards_reviewed": date(2026, 9, 2),
        "zones": [
            {"name": "Main entrance & staircase", "ignition": 2, "fuel": 1, "people": 3, "value": 3, "temp": 29.5},
            {"name": "Electrical room", "ignition": 3, "fuel": 2, "people": 1, "value": 3, "temp": 33.0},
            {"name": "Generator room", "ignition": 3, "fuel": 3, "people": 1, "value": 2, "temp": 35.2},
            {"name": "Science lab & chemical store", "ignition": 2, "fuel": 3, "people": 2, "value": 2, "temp": 61.4},
            {"name": "Canteen kitchen", "ignition": 3, "fuel": 3, "people": 2, "value": 2, "temp": 31.8},
            {"name": "Computer lab", "ignition": 2, "fuel": 1, "people": 2, "value": 3, "temp": 28.9},
            {"name": "Library", "ignition": 1, "fuel": 2, "people": 2, "value": 2, "temp": 27.6},
            {"name": "Classroom 1", "ignition": 1, "fuel": 1, "people": 3, "value": 1, "temp": 28.1},
            {"name": "Classroom 2", "ignition": 1, "fuel": 1, "people": 3, "value": 1, "temp": 28.4},
            {"name": "Classroom 3", "ignition": 1, "fuel": 1, "people": 3, "value": 1, "temp": 44.7, "simulated": True},
            {"name": "Staff room", "ignition": 1, "fuel": 1, "people": 1, "value": 2, "temp": 27.9},
            {"name": "Storeroom", "ignition": 1, "fuel": 2, "people": 1, "value": 1, "temp": 27.2},
        ],
        "hazards": [
            {"material": "Ethanol", "hazard_class": "Flammable liquid", "quantity": "10 L", "zone": "Science lab & chemical store"},
            {"material": "Hydrochloric acid", "hazard_class": "Corrosive", "quantity": "5 L", "zone": "Science lab & chemical store"},
            {"material": "LPG cylinder", "hazard_class": "Flammable gas", "quantity": "2 × 12 kg", "zone": "Canteen kitchen"},
            {"material": "Diesel", "hazard_class": "Flammable liquid", "quantity": "60 L", "zone": "Generator room"},
        ],
    },
    {
        "id": 2,
        "name": "Karim Traders Godown",
        "type": "Warehouse",
        "address": "Chawkbazar, Old Dhaka",
        "lat": 23.7178, "lng": 90.3967,
        "guard_post": "Loading bay gate",
        "status": "escalated",
        "hazards_reviewed": date(2026, 6, 14),   # older than 90 days -> review reminder
        "zones": [
            {"name": "Chemical storage zone", "ignition": 2, "fuel": 3, "people": 1, "value": 3, "temp": 118.0},
            {"name": "Forklift charging area", "ignition": 3, "fuel": 2, "people": 1, "value": 3, "temp": 46.4},
            {"name": "Electrical panel & generator", "ignition": 3, "fuel": 2, "people": 1, "value": 3, "temp": 34.0},
            {"name": "Loading bay", "ignition": 2, "fuel": 2, "people": 2, "value": 3, "temp": 33.6},
            {"name": "Racking aisles", "ignition": 1, "fuel": 2, "people": 1, "value": 2, "temp": 31.3},
            {"name": "Packing area", "ignition": 1, "fuel": 2, "people": 2, "value": 1, "temp": 29.8},
            {"name": "Office", "ignition": 1, "fuel": 1, "people": 1, "value": 1, "temp": 27.5},
        ],
        "hazards": [
            {"material": "Hydrogen peroxide", "hazard_class": "Oxidizer", "quantity": "~20 drums", "zone": "Chemical storage zone"},
            {"material": "Paint thinner", "hazard_class": "Flammable liquid", "quantity": "~40 L", "zone": "Chemical storage zone"},
            {"material": "Lead-acid batteries", "hazard_class": "Corrosive", "quantity": "6 units", "zone": "Forklift charging area"},
        ],
    },
    {
        "id": 3,
        "name": "Karim General Store",
        "type": "Grocery store",
        "address": "Moulvibazar, Old Dhaka",
        "lat": 23.7160, "lng": 90.4020,
        "guard_post": "Front shutter",
        "status": "guard",
        "hazards_reviewed": date(2026, 10, 1),
        "zones": [
            {"name": "Electrical panel & fridge compressors", "ignition": 3, "fuel": 2, "people": 1, "value": 3, "temp": 34.8},
            {"name": "LPG cylinder / cooking area", "ignition": 3, "fuel": 3, "people": 1, "value": 2, "temp": 72.5},
            {"name": "Back storeroom (oil, aerosols, matches)", "ignition": 1, "fuel": 3, "people": 1, "value": 2, "temp": 31.2},
            {"name": "Sales aisles", "ignition": 1, "fuel": 2, "people": 3, "value": 2, "temp": 29.4},
            {"name": "Checkout counter", "ignition": 2, "fuel": 1, "people": 2, "value": 1, "temp": 29.0},
            {"name": "Small office", "ignition": 1, "fuel": 1, "people": 1, "value": 1, "temp": None, "offline": True},
        ],
        "hazards": [
            {"material": "LPG cylinders", "hazard_class": "Flammable gas", "quantity": "3 × 12 kg", "zone": "LPG cylinder / cooking area"},
            {"material": "Soybean oil", "hazard_class": "Flammable liquid", "quantity": "~200 L", "zone": "Back storeroom (oil, aerosols, matches)"},
            {"material": "Aerosol sprays", "hazard_class": "Flammable gas", "quantity": "~150 cans", "zone": "Back storeroom (oil, aerosols, matches)"},
        ],
    },
]

SITE_STATUS_LABELS = {
    "normal": "All normal",
    "review": "Control room checking",
    "guard": "Fire confirmed · guard checking",
    "escalated": "Fire service on the way",
}


def _prepare_site(s):
    """Work out the numbers each site page shows (scores, device counts, review date)."""
    for zone in s["zones"]:
        recommend(zone)
    s["camera_count"] = sum(1 for z in s["zones"] if z["critical"])
    s["sensor_count"] = len(s["zones"])          # every zone has a heat sensor
    s["offline_count"] = sum(1 for z in s["zones"] if z.get("offline"))
    s["status_label"] = SITE_STATUS_LABELS[s["status"]]
    s["hazards_age_days"] = (TODAY - s["hazards_reviewed"]).days
    s["hazards_overdue"] = s["hazards_age_days"] > 90    # 90-day review reminder (slide 8)
    s["estimate"] = hardware_estimate(s["zones"])


for _site in SITES:
    _prepare_site(_site)


def sites():
    return SITES


def site(site_id):
    return next((s for s in SITES if s["id"] == site_id), None)


def zone_templates():
    return ZONE_TEMPLATES


# ===========================================================================
# 3. Control room: the live alert queue
#    detection: "camera_heat" (both agree), "heat_only", "camera_only"
#    status:    "pending" (waiting for operator), "guard" (confirmed, guard countdown running),
#               "false_alarm", "cancelled" (guard cancelled), "escalated"
# ===========================================================================
ALERTS = [
    {
        "id": 101, "site_id": 1, "site": "Sunrise School (sample)", "zone": "Science lab & chemical store",
        "detection": "camera_heat", "confidence": 0.91, "temp": 61.4, "temp_trend": "+9.8 °C / min",
        "severity": "High", "spreading": True, "status": "pending", "seconds_left": 22,
        "detected": "17:42:05", "camera": "CAM-LAB-01", "nearest_camera": None,
    },
    {
        "id": 102, "site_id": 1, "site": "Sunrise School (sample)", "zone": "Classroom 3",
        "detection": "heat_only", "confidence": None, "temp": 44.7, "temp_trend": "+6.1 °C / min",
        "severity": "Medium", "spreading": False, "status": "pending", "seconds_left": 27,
        "detected": "17:42:40", "camera": None, "nearest_camera": "CAM-STAIR-01 (main staircase)",
    },
    {
        "id": 103, "site_id": None, "site": "Bismillah Electronics", "zone": "Repair bench",
        "detection": "camera_only", "confidence": 0.58, "temp": 30.6, "temp_trend": "stable",
        "severity": "Low", "spreading": False, "status": "pending", "seconds_left": 30,
        "detected": "17:43:02", "camera": "CAM-BENCH-01", "nearest_camera": None,
    },
    {
        "id": 104, "site_id": 3, "site": "Karim General Store", "zone": "LPG cylinder / cooking area",
        "detection": "camera_heat", "confidence": 0.86, "temp": 72.5, "temp_trend": "+7.2 °C / min",
        "severity": "High", "spreading": False, "status": "guard", "seconds_left": 0, "guard_seconds_left": 41,
        "detected": "17:41:30", "camera": "CAM-LPG-01", "nearest_camera": None,
        "verdict_by": "Operator 1", "verdict_at": "17:41:44",
    },
    # ---- closed alerts (shown under "Recently closed") ----
    {
        "id": 97, "site_id": 2, "site": "Karim Traders Godown", "zone": "Chemical storage zone",
        "detection": "camera_heat", "confidence": 0.94, "temp": 118.0, "temp_trend": "+14 °C / min",
        "severity": "High", "spreading": True, "status": "escalated", "seconds_left": 0,
        "detected": "17:36:12", "camera": "CAM-CHEM-01", "nearest_camera": None,
        "verdict_by": "Operator 2", "verdict_at": "17:36:25",
    },
    {
        "id": 98, "site_id": 2, "site": "Karim Traders Godown", "zone": "Packing area",
        "detection": "camera_only", "confidence": 0.47, "temp": 29.8, "temp_trend": "stable",
        "severity": "Low", "spreading": False, "status": "false_alarm", "seconds_left": 0,
        "detected": "16:10:31", "camera": "CAM-PACK-01", "nearest_camera": None,
        "verdict_by": "Operator 1", "verdict_at": "16:10:43", "note": "Sunlight on a red signboard",
    },
    {
        "id": 94, "site_id": None, "site": "Nur Grocery", "zone": "Cooking area",
        "detection": "camera_heat", "confidence": 0.71, "temp": 39.0, "temp_trend": "+2.0 °C / min",
        "severity": "Low", "spreading": False, "status": "cancelled", "seconds_left": 0,
        "detected": "15:02:10", "camera": "CAM-COOK-01", "nearest_camera": None,
        "verdict_by": "Operator 2", "verdict_at": "15:02:28", "note": "Guard: cooking smoke, no fire",
    },
]

DETECTION_LABELS = {
    "camera_heat": "Camera + heat",
    "heat_only": "Heat warning",       # heat-only zones raise a "heat warning" (slide 15)
    "camera_only": "Camera only",
}

STATUS_LABELS = {
    "pending": "Waiting for operator",
    "guard": "Guard countdown",
    "false_alarm": "False alarm",
    "cancelled": "Cancelled by guard",
    "escalated": "Sent to fire station",
}


def alerts():
    for a in ALERTS:
        a["detection_label"] = DETECTION_LABELS[a["detection"]]
        a["status_label"] = STATUS_LABELS[a["status"]]
    return ALERTS


def alert(alert_id):
    return next((a for a in alerts() if a["id"] == alert_id), None)


def alerts_for_site(site_id):
    """Alerts an owner can see: only those the control room has already confirmed (slide 6)."""
    return [a for a in alerts() if a["site_id"] == site_id and a["status"] in ("guard", "escalated")]


# ===========================================================================
# 4. Fire station: dispatch board, teams, incident log and analytics
# ===========================================================================
STATION = {"name": "Lalbagh Fire Station", "code": "Station 07", "lat": 23.7189, "lng": 90.3880}


def distance_km(lat1, lng1, lat2, lng2):
    """Straight-line distance between two GPS points (haversine formula), rounded to 0.1 km."""
    r = 6371  # Earth's radius in km
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.asin(math.sqrt(a)), 1)


# Each incident carries the hazard briefing that the assigned teams' phones receive.
INCIDENTS = [
    {
        "id": 501, "site": "Karim Traders Godown", "type": "Chemical godown", "zone": "Chemical storage zone",
        "lat": 23.7178, "lng": 90.3967, "severity": "High", "spreading": True,
        "minutes_since": 6, "source": "Control room confirmed",
        "hazards": [
            {"material": "Hydrogen peroxide", "hazard_class": "Oxidizer", "quantity": "~20 drums", "zone": "Chemical storage zone"},
            {"material": "Paint thinner", "hazard_class": "Flammable liquid", "quantity": "~40 L", "zone": "Chemical storage zone"},
            {"material": "Lead-acid batteries", "hazard_class": "Corrosive", "quantity": "6 units", "zone": "Forklift charging area"},
        ],
        "exits": "Loading bay gate (south), side door (east)",
    },
    {
        "id": 502, "site": "Rahim Textiles", "type": "Textile shop", "zone": "Fabric store, 2nd floor",
        "lat": 23.7226, "lng": 90.4105, "severity": "Medium", "spreading": False,
        "minutes_since": 14, "source": "Guard did not cancel in 60 s",
        "hazards": [
            {"material": "Cotton and synthetic fabric", "hazard_class": "Ordinary goods", "quantity": "~3 tonnes", "zone": "Fabric store, 2nd floor"},
        ],
        "exits": "Front stairs (Bangabazar lane), roof door",
    },
    {
        "id": 503, "site": "Meghna Warehouse", "type": "Warehouse", "zone": "Zone B",
        "lat": 23.7105, "lng": 90.3815, "severity": "Medium", "spreading": False,
        "minutes_since": 21, "source": "Control room confirmed",
        "hazards": [
            {"material": "LPG cylinders", "hazard_class": "Flammable gas", "quantity": "~60 × 12 kg", "zone": "Zone B"},
        ],
        "exits": "Main gate (north), truck ramp (west)",
    },
    {
        "id": 504, "site": "Islambagh Plastic Godown", "type": "Plastic godown", "zone": "Ground floor store",
        "lat": 23.7152, "lng": 90.3832, "severity": "High", "spreading": False,
        "minutes_since": 1, "source": "Owner pressed Emergency escalate",
        "hazards": [
            {"material": "Plastic granules", "hazard_class": "Flammable solid", "quantity": "~8 tonnes", "zone": "Ground floor store"},
            {"material": "Diesel", "hazard_class": "Flammable liquid", "quantity": "40 L", "zone": "Generator corner"},
        ],
        "exits": "Shutter on Islambagh Road only",
    },
]

# "incident" is the id of the incident the team is assigned to (None = available at the station).
TEAMS = [
    {"name": "Team A", "members": 5, "incident": 501},
    {"name": "Team B", "members": 4, "incident": 501},
    {"name": "Team C", "members": 5, "incident": 502},
    {"name": "Team D", "members": 4, "incident": 503},
    {"name": "Team E", "members": 5, "incident": None},
    {"name": "Team F", "members": 4, "incident": None},
]

SEVERITY_ORDER = {"High": 0, "Medium": 1, "Low": 2}


def incidents():
    """
    Active escalations for the station, sorted by severity, then distance (FR7).
    Adds the distance from the station, hazard badges and the teams assigned to each one.
    """
    for inc in INCIDENTS:
        inc["distance_km"] = distance_km(STATION["lat"], STATION["lng"], inc["lat"], inc["lng"])
        inc["badges"] = sorted({h["hazard_class"] for h in inc["hazards"]})
        inc["teams"] = [t["name"] for t in TEAMS if t["incident"] == inc["id"]]
    return sorted(INCIDENTS, key=lambda i: (SEVERITY_ORDER[i["severity"]], i["distance_km"]))


def teams():
    for t in TEAMS:
        t["status"] = "Assigned" if t["incident"] else "Available"
    return TEAMS


def station():
    return STATION


# Incident log (FR10): every incident's timeline from detection to closure.
INCIDENT_LOG = [
    {
        "id": 501, "site": "Karim Traders Godown", "zone": "Chemical storage zone", "status": "Active",
        "severity": "High", "teams": "Team A, Team B",
        "timeline": [
            ("17:36:12", "Detected", "Camera + heat, AI confidence 0.94, 96 °C"),
            ("17:36:25", "Confirmed", "Operator 2 confirmed in 13 s"),
            ("17:36:25", "Guard and owner alerted", "Siren at loading bay gate; owner notified"),
            ("17:37:25", "Escalated", "Guard did not cancel in 60 s"),
            ("17:37:51", "Teams assigned", "Team A, Team B; hazard briefing sent"),
            ("17:38:02", "Acknowledged", "Team A and Team B leaders tapped Acknowledge"),
        ],
    },
    {
        "id": 502, "site": "Rahim Textiles", "zone": "Fabric store, 2nd floor", "status": "Active",
        "severity": "Medium", "teams": "Team C",
        "timeline": [
            ("17:28:40", "Detected", "Camera + heat, AI confidence 0.88"),
            ("17:28:58", "Confirmed", "Operator 1 confirmed in 18 s"),
            ("17:29:58", "Escalated", "Guard did not cancel in 60 s"),
            ("17:30:20", "Teams assigned", "Team C; hazard briefing sent"),
        ],
    },
    {
        "id": 488, "site": "Hazi Rice Mill", "zone": "Dryer room", "status": "Closed",
        "severity": "Medium", "teams": "Team E",
        "timeline": [
            ("09:12:03", "Detected", "Camera + heat"),
            ("09:12:21", "Confirmed", "Operator 3 confirmed in 18 s"),
            ("09:13:21", "Escalated", "Guard did not cancel in 60 s"),
            ("09:13:40", "Teams assigned", "Team E"),
            ("10:05:00", "Closed", "Fire out, no injuries"),
        ],
    },
]

# Last 30 days at this station. Sample numbers for the analytics panel.
STATION_ANALYTICS = {
    "escalations": 23,
    "median_to_dispatch": "94 s",      # detection -> station alerted (target ~95 s, slide 6)
    "median_assign": "26 s",           # escalation -> first team assigned
    "with_hazard_profile": "100%",     # objective 3 on slide 7
    "by_hazard": [                     # incidents by main hazard class
        {"label": "Flammable liquid", "value": 9},
        {"label": "Ordinary goods", "value": 6},
        {"label": "Flammable gas", "value": 4},
        {"label": "Oxidizer", "value": 2},
        {"label": "Corrosive", "value": 2},
    ],
    "by_hour": [                       # escalations by time of day
        {"label": "00–06", "value": 3},
        {"label": "06–12", "value": 4},
        {"label": "12–18", "value": 7},
        {"label": "18–24", "value": 9},
    ],
}


def _add_bar_widths(rows):
    """Give each row a percentage width for the simple CSS bar charts (largest = 100%)."""
    top = max(r["value"] for r in rows) or 1
    for r in rows:
        r["pct"] = round(r["value"] * 100 / top)
    return rows


def incident_log():
    return INCIDENT_LOG


def station_analytics():
    _add_bar_widths(STATION_ANALYTICS["by_hazard"])
    _add_bar_widths(STATION_ANALYTICS["by_hour"])
    return STATION_ANALYTICS


# ===========================================================================
# 5. Platform admin
# ===========================================================================
PENDING_VERIFICATIONS = [
    {"id": 1, "kind": "Premises", "name": "Rahman Grocery", "detail": "Mirpur 10 · owner: A. Rahman · 6 zones", "submitted": "Today, 11:20"},
    {"id": 2, "kind": "Premises", "name": "Green Valley School", "detail": "Uttara Sector 4 · 18 zones", "submitted": "Yesterday"},
    {"id": 3, "kind": "Fire station", "name": "Mohammadpur Fire Station", "detail": "Officer: S. Hossain", "submitted": "2 days ago"},
]

ROLES = ["Owner / manager", "Duty operator", "Security guard", "Station officer", "Firefighter", "Platform admin"]

USERS = [
    {"name": "Abdul Karim", "role": "Owner / manager", "site": "3 sites", "active": True},
    {"name": "Nasrin Akter", "role": "Owner / manager", "site": "Green Valley School", "active": True},
    {"name": "Jamal Uddin", "role": "Security guard", "site": "Sunrise School (sample)", "active": True},
    {"name": "Operator 1", "role": "Duty operator", "site": "Safety Control Room", "active": True},
    {"name": "Lt. Faruk Ahmed", "role": "Station officer", "site": "Lalbagh Fire Station", "active": True},
    {"name": "Rafiq Islam", "role": "Firefighter", "site": "Lalbagh · Team A", "active": True},
    {"name": "Old Test User", "role": "Owner / manager", "site": "—", "active": False},
]

# Hazard-class catalogue: the list owners pick from when they add a material.
HAZARD_CLASSES = [
    {"name": "Flammable liquid", "examples": "Petrol, diesel, paint thinner, ethanol, cooking oil", "materials": 41},
    {"name": "Flammable gas", "examples": "LPG cylinders, aerosol cans", "materials": 27},
    {"name": "Flammable solid", "examples": "Plastic granules, foam, matches", "materials": 9},
    {"name": "Oxidizer", "examples": "Hydrogen peroxide, nitrates", "materials": 6},
    {"name": "Corrosive", "examples": "Acids, lead-acid batteries", "materials": 12},
    {"name": "Toxic", "examples": "Pesticides, some dyes", "materials": 4},
    {"name": "Water-reactive", "examples": "Calcium carbide, sodium", "materials": 1,
     "note": "Reacts with water: flagged in red on every briefing"},
    {"name": "Ordinary goods", "examples": "Fabric, paper, cartons, furniture", "materials": 58},
]

# AI model versions (YOLOv8 trained on D-Fire + local clips). Sample numbers.
# Targets from the non-functional requirements (slide 22): recall >= 90%, precision >= 85%.
MODEL_VERSIONS = [
    {"version": "fire-yolov8n v0.3", "trained": "18 Oct 2026", "data": "D-Fire + 412 local clips + 124 false-alarm labels",
     "recall": 91.2, "precision": 86.4, "status": "Live"},
    {"version": "fire-yolov8n v0.2", "trained": "4 Oct 2026", "data": "D-Fire + 210 local clips",
     "recall": 88.5, "precision": 82.0, "status": "Retired"},
    {"version": "fire-yolov8n v0.1", "trained": "20 Sep 2026", "data": "D-Fire only",
     "recall": 84.1, "precision": 79.3, "status": "Retired"},
]
MODEL_TARGETS = {"recall": 90, "precision": 85}

PLATFORM_ANALYTICS = {
    "sites_live": 37, "cameras_online": "112 / 115", "sensors_online": "268 / 270", "stations": 3,
    "alerts_30d": 412, "false_filtered": "86%", "median_verify": "17 s",
    # What happened to the alerts of the last 30 days (adds up to alerts_30d)
    "outcomes": [
        {"label": "False alarm (operator)", "value": 318},
        {"label": "Monitor only", "value": 41},
        {"label": "Cancelled by guard", "value": 30},
        {"label": "Sent to fire station", "value": 23},
    ],
}


def pending_verifications():
    return PENDING_VERIFICATIONS


def users():
    return USERS


def roles():
    return ROLES


def hazard_classes():
    return HAZARD_CLASSES


def model_versions():
    for m in MODEL_VERSIONS:
        m["meets_target"] = m["recall"] >= MODEL_TARGETS["recall"] and m["precision"] >= MODEL_TARGETS["precision"]
    return MODEL_VERSIONS


def model_targets():
    return MODEL_TARGETS


def platform_analytics():
    _add_bar_widths(PLATFORM_ANALYTICS["outcomes"])
    return PLATFORM_ANALYTICS


# ===========================================================================
# 6. Public website content (landing page). Figures come from the proposal deck,
#    which lists the original sources.
# ===========================================================================
PROBLEM_STATS = [
    {"value": "26,659", "label": "fires attended by the fire service in 2024", "note": "≈ 73 fires every day"},
    {"value": "Tk 446 crore", "label": "estimated property lost in 2024", "note": "Tk 792 crore in 2023"},
    {"value": "140", "label": "people killed, 341 injured", "note": "including 2 firefighters killed on duty"},
    {"value": "34%", "label": "of fires started by electrical faults", "note": "the single largest cause"},
]

# The five steps of the loop (slide 5).
STEPS = [
    {"title": "Detect", "text": "AI watches the IP camera feed and a heat sensor; together they confirm a fire."},
    {"title": "Verify", "text": "Our Safety Control Room operator checks the snapshot, live feed and temperature within 30 s."},
    {"title": "Alert guard", "text": "A siren sounds at the guard post; the guard can cancel a false alarm within 60 s. The owner is alerted at the same time."},
    {"title": "Dispatch", "text": "If nobody cancels in 60 s, the nearest station is alerted and the officer assigns teams."},
    {"title": "Brief", "text": "Each team's phone gets its own site's hazard card: chemicals, zones, floor plan, live snapshot."},
]

# Who acts, and in what order (slide 6).
HIERARCHY = [
    {"who": "AI (camera + heat)", "what": "Detects fire; sends snapshot and temperature to the control room", "time": "Within 5 s"},
    {"who": "Safety Control Room", "what": "Checks snapshot, feed and temperature; marks False alarm or Confirmed", "time": "30 s"},
    {"who": "Security guard", "what": "Siren at the guard post; guard checks and can press Cancel", "time": "60 s"},
    {"who": "Owner", "what": "Alerted with the guard; sees the verdict and can escalate in one tap", "time": "Same time as guard"},
    {"who": "Firefighters", "what": "Dispatched if the guard doesn't cancel, or when anyone escalates", "time": "~95 s after detection"},
]

# Proposed pricing (slide 33). Plans are shown only; there are no live payments.
PLANS = [
    {"name": "Fire service", "price": "Free", "per": "partnership", "includes": ["Officer dispatch board", "Crew app with hazard briefings", "Incident log and analytics"]},
    {"name": "Starter", "price": "Tk 499", "per": "/ month", "includes": ["1 site", "2 cameras + heat sensors", "24/7 control-room verification"], "featured": True},
    {"name": "Business", "price": "Tk 1,499", "per": "/ month", "includes": ["3 sites", "10 cameras + sensors", "Multi-site overview"]},
    {"name": "Enterprise", "price": "Custom", "per": "", "includes": ["Godown clusters and factories", "Market association bulk plans", "API access"]},
]

TEAM = [
    {"name": "Ahnaf Tahmidur Rahman", "id": "2221119642", "role": "AI and video lead"},
    {"name": "Soomaiya Chowdhury", "id": "2211856042", "role": "Frontend and mobile lead"},
    {"name": "Mutasim Fuad Sarker", "id": "2221460042", "role": "Backend and infrastructure lead"},
]


def landing():
    """Everything the public landing page needs, in one dict."""
    return {
        "stats": PROBLEM_STATS,
        "steps": STEPS,
        "hierarchy": HIERARCHY,
        "plans": PLANS,
        "team": TEAM,
        "school_estimate": SITES[0]["estimate"]["total"],
    }
