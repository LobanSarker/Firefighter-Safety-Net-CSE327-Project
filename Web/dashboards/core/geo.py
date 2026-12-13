"""Map maths: distance between two points and the nearest fire station.

The rule "a site is served by its nearest fire station" is used when an alert becomes
an incident (alerts/, incidents/) and to decide which sites a firefighter may watch
(monitoring/). Keeping it here means the rule only exists once.
"""
import math

from ..models import FireStation

EARTH_RADIUS_KM = 6371


def distance_km(lat1, lng1, lat2, lng2):
    """Great-circle (haversine) distance in kilometres, rounded to 0.1 km."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a)), 1)


def nearest_station(lat, lng, stations=None):
    """Return the FireStation closest to (lat, lng), or None when there are no stations.

    Pass `stations` (a list) when checking many points, to avoid one query per point.
    """
    if stations is None:
        stations = list(FireStation.objects.all())
    if not stations:
        return None
    return min(stations, key=lambda station: distance_km(lat, lng, station.lat, station.lng))
