"""Read sites for the owner pages. Never changes data.

A "site card" is a dict with everything the owner pages show about one site: zones
with their camera recommendation, hazards, hazard-review age and a cost estimate.
"""
from django.utils import timezone

from ..core import config
from ..core.access import guarded_site_ids, managed_sites
from ..core.display import display_name
from ..models import HazardClass, Site, SiteMembership
from .rules import HAZARD_REVIEW_OVERDUE_DAYS, SITE_STATUS_LABELS, hardware_estimate, recommend


def _site_card(site, threshold, price_book, board_capacity):
    zones = [
        recommend({
            "id": zone.pk,
            "name": zone.name,
            "ignition": zone.ignition,
            "fuel": zone.fuel,
            "people": zone.people,
            "value": zone.value,
            "temp": zone.temperature,
            "offline": zone.offline,
            "simulated": zone.simulated,
        }, threshold)
        for zone in site.zones.all()
    ]
    hazards = [
        {
            "id": hazard.pk,
            "material": hazard.material,
            "hazard_class": hazard.hazard_class.name,
            "quantity": hazard.quantity,
            "zone": hazard.zone.name if hazard.zone_id else "—",
        }
        for hazard in site.hazards.all()
    ]
    reviewed = site.hazards_reviewed or timezone.localdate()
    age_days = max(0, (timezone.localdate() - reviewed).days)
    return {
        "id": site.pk,
        "name": site.name,
        "type": site.site_type,
        "address": site.address,
        "lat": site.lat,
        "lng": site.lng,
        "guard_post": site.guard_post,
        "status": site.status,
        "status_label": SITE_STATUS_LABELS[site.status],
        "verification_status": site.verification_status,
        "hazards_reviewed": reviewed,
        "hazards_age_days": age_days,
        "hazards_overdue": age_days > HAZARD_REVIEW_OVERDUE_DAYS,
        "zones": zones,
        "hazards": hazards,
        "camera_count": sum(1 for zone in zones if zone["critical"]),
        "sensor_count": len(zones),
        "offline_count": sum(1 for zone in zones if zone["offline"]),
        "estimate": hardware_estimate(zones, price_book, board_capacity),
    }


def _with_details(query):
    return query.prefetch_related("zones", "hazards__zone", "hazards__hazard_class")


def site_cards(user):
    """Cards for every site the user manages (all sites for a superuser)."""
    threshold, price_book, board_capacity = config.critical_total(), config.prices(), config.sensors_per_board()
    return [
        _site_card(site, threshold, price_book, board_capacity)
        for site in _with_details(managed_sites(Site.objects.all(), user))
    ]


def guard_site_cards(user):
    """Cards for the sites a guard is assigned to (all sites for a superuser), for the mobile app."""
    query = Site.objects.all()
    if not user.is_superuser:
        query = query.filter(pk__in=guarded_site_ids(user))
    threshold, price_book, board_capacity = config.critical_total(), config.prices(), config.sensors_per_board()
    return [_site_card(site, threshold, price_book, board_capacity) for site in _with_details(query)]


def site_card(site_id, user):
    """The card for one site, or None when it does not exist or the user may not manage it."""
    site = _with_details(managed_sites(Site.objects.filter(pk=site_id), user)).first()
    if site is None:
        return None
    return _site_card(site, config.critical_total(), config.prices(), config.sensors_per_board())


def guard_accounts(site_id):
    """The guard accounts assigned to one site, for the owner's "guards" panel."""
    memberships = SiteMembership.objects.filter(
        site_id=site_id, role=SiteMembership.Role.GUARD,
    ).select_related("user").order_by("user__last_name", "user__first_name", "user__username")
    return {
        "active": [
            {"name": display_name(item.user), "username": item.user.get_username(),
             "email": item.user.email, "active": item.user.is_active}
            for item in memberships
        ],
    }


def hazard_class_names():
    """Names of the hazard classes an owner may choose from."""
    return list(HazardClass.objects.filter(active=True).values_list("name", flat=True))
