"""
Sample data for the frontend, used until the backend is ready.

Every function here returns plain Python dicts/lists. When the backend team adds the
real models and API, each view only needs to swap its `mock_data.xxx()` call for a real
query; the templates stay the same as long as the field names match.
"""

# ---------------------------------------------------------------------------
# Critical-point framework (slides 13-18): rate each zone 1-3 on four factors.
# Total >= 9, or fuel and hazard == 3  ->  camera + heat sensor; otherwise heat sensor only.
# ---------------------------------------------------------------------------
CRITICAL_TOTAL = 9


def recommend(zone):
    """Add total score and the camera/sensor recommendation to a zone dict."""
    total = zone["ignition"] + zone["fuel"] + zone["people"] + zone["value"]
    zone["total"] = total
    zone["critical"] = total >= CRITICAL_TOTAL or zone["fuel"] == 3
    zone["recommendation"] = "Camera + heat sensor" if zone["critical"] else "Heat sensor only"
    return zone


SITES = [
    {
        "id": 1,
        "name": "Sunrise School (sample)",
        "type": "School",
        "address": "Road 7, Dhanmondi, Dhaka",
        "lat": 23.7465, "lng": 90.3760,
        "guard_post": "Main gate",
        "status": "alert",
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
            {"material": "Ethanol", "hazard_class": "Flammable", "quantity": "10 L", "zone": "Science lab & chemical store"},
            {"material": "Hydrochloric acid", "hazard_class": "Corrosive", "quantity": "5 L", "zone": "Science lab & chemical store"},
            {"material": "LPG cylinder", "hazard_class": "Explosive", "quantity": "2 × 12 kg", "zone": "Canteen kitchen"},
            {"material": "Diesel", "hazard_class": "Flammable", "quantity": "60 L", "zone": "Generator room"},
        ],
    },
    {
        "id": 2,
        "name": "Karim Traders Godown",
        "type": "Warehouse",
        "address": "Chawkbazar, Old Dhaka",
        "lat": 23.7178, "lng": 90.3967,
        "guard_post": "Loading bay gate",
        "status": "normal",
        "zones": [
            {"name": "Chemical storage zone", "ignition": 2, "fuel": 3, "people": 1, "value": 3, "temp": 30.1},
            {"name": "Forklift charging area", "ignition": 3, "fuel": 2, "people": 1, "value": 2, "temp": 32.4},
            {"name": "Electrical panel", "ignition": 3, "fuel": 1, "people": 1, "value": 3, "temp": 31.0},
            {"name": "Loading bay", "ignition": 2, "fuel": 2, "people": 2, "value": 3, "temp": 30.6},
            {"name": "Racking aisles", "ignition": 1, "fuel": 2, "people": 1, "value": 2, "temp": 29.3},
            {"name": "Packing area", "ignition": 1, "fuel": 2, "people": 2, "value": 1, "temp": 29.8},
            {"name": "Office", "ignition": 1, "fuel": 1, "people": 1, "value": 1, "temp": 27.5},
        ],
        "hazards": [
            {"material": "Hydrogen peroxide", "hazard_class": "Oxidizer", "quantity": "~20 drums", "zone": "Chemical storage zone"},
            {"material": "Paint thinner", "hazard_class": "Flammable", "quantity": "~40 L", "zone": "Chemical storage zone"},
            {"material": "Lead-acid batteries", "hazard_class": "Corrosive", "quantity": "6 units", "zone": "Forklift charging area"},
        ],
    },
]

for _site in SITES:
    for _zone in _site["zones"]:
        recommend(_zone)
    _site["camera_count"] = sum(1 for z in _site["zones"] if z["critical"])
    _site["sensor_count"] = len(_site["zones"])


def sites():
    return SITES


def site(site_id):
    return next((s for s in SITES if s["id"] == site_id), None)


# ---------------------------------------------------------------------------
# Control room: the live alert queue
# detection: "camera_heat" (both agree), "heat_only", "camera_only"
# status:    "pending" (waiting for operator), "guard" (confirmed, guard countdown running),
#            "false_alarm", "escalated"
# ---------------------------------------------------------------------------
ALERTS = [
    {
        "id": 101, "site_id": 1, "site": "Sunrise School (sample)", "zone": "Science lab & chemical store",
        "detection": "camera_heat", "confidence": 0.91, "temp": 61.4, "temp_trend": "+9.8 °C / min",
        "severity": "High", "spreading": True, "status": "pending", "seconds_left": 22,
        "detected": "17:42:05", "camera": "CAM-LAB-01",
    },
    {
        "id": 102, "site_id": 1, "site": "Sunrise School (sample)", "zone": "Classroom 3",
        "detection": "heat_only", "confidence": None, "temp": 44.7, "temp_trend": "+6.1 °C / min",
        "severity": "Medium", "spreading": False, "status": "pending", "seconds_left": 27,
        "detected": "17:42:40", "camera": None,
    },
    {
        "id": 103, "site_id": 2, "site": "Karim Traders Godown", "zone": "Loading bay",
        "detection": "camera_only", "confidence": 0.58, "temp": 30.6, "temp_trend": "stable",
        "severity": "Low", "spreading": False, "status": "pending", "seconds_left": 30,
        "detected": "17:43:02", "camera": "CAM-BAY-02",
    },
    {
        "id": 98, "site_id": 2, "site": "Karim Traders Godown", "zone": "Packing area",
        "detection": "camera_only", "confidence": 0.47, "temp": 29.8, "temp_trend": "stable",
        "severity": "Low", "spreading": False, "status": "false_alarm", "seconds_left": 0,
        "detected": "16:10:31", "camera": "CAM-PACK-01",
    },
]

DETECTION_LABELS = {
    "camera_heat": "Camera + heat",
    "heat_only": "Heat only",
    "camera_only": "Camera only",
}


STATUS_LABELS = {
    "pending": "Waiting for operator",
    "guard": "Guard countdown",
    "false_alarm": "False alarm",
    "escalated": "Sent to fire station",
}


def alerts():
    for a in ALERTS:
        a["detection_label"] = DETECTION_LABELS[a["detection"]]
        a["status_label"] = STATUS_LABELS[a["status"]]
    return ALERTS


def alert(alert_id):
    return next((a for a in alerts() if a["id"] == alert_id), None)


# ---------------------------------------------------------------------------
# Fire station dispatch board
# ---------------------------------------------------------------------------
STATION = {"name": "Lalbagh Fire Station", "lat": 23.7189, "lng": 90.3880}

INCIDENTS = [
    {
        "id": 501, "site": "Karim Traders Godown", "zone": "Chemical storage zone",
        "lat": 23.7178, "lng": 90.3967, "severity": "High", "spreading": True,
        "distance_km": 1.0, "minutes_since": 3, "badges": ["Oxidizer", "Flammable"],
        "teams": ["Team A", "Team B"],
    },
    {
        "id": 502, "site": "Sunrise School (sample)", "zone": "Science lab & chemical store",
        "lat": 23.7465, "lng": 90.3760, "severity": "Medium", "spreading": False,
        "distance_km": 3.3, "minutes_since": 1, "badges": ["Flammable", "Corrosive"],
        "teams": [],
    },
]

TEAMS = [
    {"name": "Team A", "status": "Assigned", "members": 5, "incident": 501},
    {"name": "Team B", "status": "Assigned", "members": 4, "incident": 501},
    {"name": "Team C", "status": "Available", "members": 5, "incident": None},
    {"name": "Team D", "status": "Available", "members": 4, "incident": None},
]


def incidents():
    return INCIDENTS


def teams():
    return TEAMS


def station():
    return STATION


# ---------------------------------------------------------------------------
# Platform admin
# ---------------------------------------------------------------------------
PENDING_VERIFICATIONS = [
    {"kind": "Premises", "name": "Rahman Grocery", "detail": "Mirpur 10 · owner: A. Rahman", "submitted": "Today, 11:20"},
    {"kind": "Premises", "name": "Green Valley School", "detail": "Uttara Sector 4 · 18 zones", "submitted": "Yesterday"},
    {"kind": "Fire station", "name": "Mohammadpur Fire Station", "detail": "Officer: S. Hossain", "submitted": "2 days ago"},
]

USERS = [
    {"name": "Abdul Karim", "role": "Owner", "site": "Karim Traders Godown", "active": True},
    {"name": "Nasrin Akter", "role": "Owner", "site": "Sunrise School (sample)", "active": True},
    {"name": "Jamal Uddin", "role": "Security guard", "site": "Sunrise School (sample)", "active": True},
    {"name": "Operator 1", "role": "Duty operator", "site": "Safety Control Room", "active": True},
    {"name": "Lt. Faruk Ahmed", "role": "Station officer", "site": "Lalbagh Fire Station", "active": True},
    {"name": "Rafiq Islam", "role": "Firefighter", "site": "Lalbagh · Team A", "active": True},
    {"name": "Old Test User", "role": "Owner", "site": "—", "active": False},
]


def pending_verifications():
    return PENDING_VERIFICATIONS


def users():
    return USERS
