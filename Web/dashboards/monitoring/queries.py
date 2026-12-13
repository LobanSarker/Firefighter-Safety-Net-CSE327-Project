"""Which sites each role may watch, with their cameras and heat sensors. Never changes data.

Each entry in a returned list is {"site": Site, "cameras": [...], "heat_sensors": [...]}
(plus "owner_name" for the operator/officer list).
"""
from django.db.models import Prefetch

from ..core.access import guarded_site_ids
from ..core.display import display_name
from ..core.geo import nearest_station
from ..devices.queries import split_by_kind, with_health
from ..models import Device, FireStation, Site, StationMembership


def _with_devices(sites):
    return sites.prefetch_related(
        Prefetch("devices", queryset=Device.objects.select_related("zone").order_by("identifier"))
    ).order_by("name")


def _entry(site, **extra):
    cameras, heat_sensors = split_by_kind(with_health(list(site.devices.all())))
    return {"site": site, "cameras": cameras, "heat_sensors": heat_sensors, **extra}


def _approved_sites():
    return Site.objects.filter(verification_status=Site.VerificationStatus.APPROVED)


def guard_sites(user):
    """Sites assigned to this guard (every site for a superuser)."""
    sites = Site.objects.all() if user.is_superuser else Site.objects.filter(pk__in=guarded_site_ids(user))
    return [_entry(site) for site in _with_devices(sites)]


def all_approved_sites():
    """Every approved owner site, for duty operators and station officers.

    Pending or rejected sites are left out because they are not live yet.
    """
    sites = _with_devices(_approved_sites().select_related("owner"))
    return [_entry(site, owner_name=display_name(site.owner)) for site in sites]


def firefighter_station_ids(user):
    """IDs of the stations a firefighter works at (every station for a superuser)."""
    if user.is_superuser:
        return set(FireStation.objects.values_list("pk", flat=True))
    return set(user.station_memberships.filter(
        role=StationMembership.Role.FIREFIGHTER,
    ).values_list("station_id", flat=True))


def firefighter_may_watch(user, site, *, station_ids=None, stations=None):
    """True if the site is approved and its nearest station is one the firefighter works at."""
    if site.verification_status != Site.VerificationStatus.APPROVED:
        return False
    station_ids = firefighter_station_ids(user) if station_ids is None else station_ids
    nearest = nearest_station(site.lat, site.lng, stations)
    return nearest is not None and nearest.pk in station_ids


def firefighter_sites(user):
    """Approved sites in the firefighter's response area (cameras stay available at all times)."""
    station_ids = firefighter_station_ids(user)
    stations = list(FireStation.objects.all())
    if not station_ids or not stations:
        return []
    return [
        _entry(site)
        for site in _with_devices(_approved_sites())
        if firefighter_may_watch(user, site, station_ids=station_ids, stations=stations)
    ]
