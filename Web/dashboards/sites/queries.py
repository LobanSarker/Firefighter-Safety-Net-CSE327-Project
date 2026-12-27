"""Read sites for the owner pages and the operator's "Guard posts" page. Never changes data.

A "site card" is a dict with everything the owner pages show about one site: zones
with their risk score, hazards, hazard-review age and a cost estimate.
"""
from django.contrib.auth import get_user_model
from django.db.models import Count
from django.urls import reverse
from django.utils import timezone

from ..core import config
from ..core.access import guarded_site_ids, managed_sites
from ..core.display import display_name
from ..core.roles import Role
from ..devices.queries import camera_feeds
from ..models import Device, HazardClass, Site, SiteMembership
from .rules import HAZARD_REVIEW_OVERDUE_DAYS, SITE_STATUS_LABELS, hardware_estimate, recommend


def floor_plan_url(site):
    """Link to the permission-checked floor plan view, or "" when none was uploaded."""
    if site is None or not site.floor_plan:
        return ""
    return reverse("dashboards:site_floor_plan", args=[site.pk])


def _site_card(site, threshold, price_book):
    zones = [
        recommend({
            "id": zone.pk,
            "name": zone.name,
            "ignition": zone.ignition,
            "fuel": zone.fuel,
            "people": zone.people,
            "value": zone.value,
            "offline": zone.offline,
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
        "camera_count": sum(1 for device in site.devices.all() if device.kind == Device.Kind.CAMERA),
        # Live pictures from cameras that upload them, for the mobile app.
        "cameras": camera_feeds(site.devices.all()),
        "floor_plan_url": floor_plan_url(site),
        "floor_plan_is_pdf": site.floor_plan.name.lower().endswith(".pdf") if site.floor_plan else False,
        "relay_address": site.relay_address,
        "alarm_location": site.alarm_location,
        "offline_count": sum(1 for zone in zones if zone["offline"]),
        "estimate": hardware_estimate(zones, price_book),
    }


def _with_details(query):
    return query.prefetch_related("zones", "devices__zone", "hazards__zone", "hazards__hazard_class")


def site_cards(user):
    """Cards for every site the user manages (all sites for a superuser)."""
    threshold, price_book = config.critical_total(), config.prices()
    return [
        _site_card(site, threshold, price_book)
        for site in _with_details(managed_sites(Site.objects.all(), user))
    ]


def guard_site_cards(user):
    """Cards for the sites a guard is assigned to (all sites for a superuser), for the mobile app."""
    query = Site.objects.all()
    if not user.is_superuser:
        query = query.filter(pk__in=guarded_site_ids(user))
    threshold, price_book = config.critical_total(), config.prices()
    return [_site_card(site, threshold, price_book) for site in _with_details(query)]


def site_card(site_id, user):
    """The card for one site, or None when it does not exist or the user may not manage it."""
    site = _with_details(managed_sites(Site.objects.filter(pk=site_id), user)).first()
    if site is None:
        return None
    return _site_card(site, config.critical_total(), config.prices())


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


# ---------------------------------------------------------------------------
# Guard posts (duty operator): which guard is posted at which location
# ---------------------------------------------------------------------------

def guard_accounts_all():
    """Every security guard account, for the "assign a guard" lists. Sorted by name."""
    User = get_user_model()
    guards = (
        User.objects.filter(groups__name=Role.SECURITY_GUARD).distinct()
        .order_by("first_name", "last_name", "username")
    )
    post_counts = dict(
        SiteMembership.objects.filter(role=SiteMembership.Role.GUARD)
        .values("user_id").annotate(n=Count("pk")).values_list("user_id", "n")
    )
    return [
        {"id": user.pk, "name": display_name(user), "username": user.get_username(),
         "active": user.is_active, "posts": post_counts.get(user.pk, 0)}
        for user in guards
    ]


def guard_post_board():
    """Everything the "Guard posts" page shows.

    sites       every approved location with its client company and posted guards
    guards      every guard account (with how many posts each has)
    unposted    guard accounts that are not posted anywhere yet
    """
    guards = guard_accounts_all()
    guards_by_id = {guard["id"]: guard for guard in guards}
    posts = {}
    for site_id, user_id in SiteMembership.objects.filter(
        role=SiteMembership.Role.GUARD,
    ).values_list("site_id", "user_id"):
        if user_id in guards_by_id:
            posts.setdefault(site_id, []).append(guards_by_id[user_id])

    sites = (
        Site.objects.filter(verification_status=Site.VerificationStatus.APPROVED)
        .select_related("owner", "owner__owner_profile").order_by("name")
    )
    rows = []
    for site in sites:
        profile = getattr(site.owner, "owner_profile", None) if site.owner else None
        posted = sorted(posts.get(site.pk, []), key=lambda guard: guard["name"])
        posted_ids = {guard["id"] for guard in posted}
        rows.append({
            "id": site.pk,
            "name": site.name,
            "address": site.address,
            "guard_post": site.guard_post,
            "client": (profile.organization_name if profile and profile.organization_name
                       else display_name(site.owner, default="No owner")),
            "guards": posted,
            # Guards who could still be added here (active and not already posted here).
            "available": [g for g in guards if g["active"] and g["id"] not in posted_ids],
        })
    return {
        "sites": rows,
        "guards": guards,
        "unposted": [guard for guard in guards if guard["posts"] == 0],
    }
