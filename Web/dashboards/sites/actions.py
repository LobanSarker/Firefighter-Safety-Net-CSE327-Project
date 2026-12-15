"""Changes to sites. Each function is one transaction and writes the audit log.

Called by: sites/api.py, sites/views.py (guard posts), and refresh_site_status() also by alerts/, incidents/ and
admin_panel/ whenever an alert or verification changes.
"""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from ..core import audit, config
from ..core.display import display_name
from ..core.roles import Role
from ..devices.actions import add_zone_devices
from ..models import HazardClass, Site, SiteMembership, SiteVerification, Zone
from .rules import is_critical_zone, site_status_for


def refresh_site_status(site):
    """Recalculate a site's status badge from its alerts and save it if it changed."""
    if site is None:
        return
    status = site_status_for(site.alerts.values_list("status", flat=True))
    if site.status != status:
        site.status = status
        site.save(update_fields=["status", "updated_at"])


@transaction.atomic
def submit_site(owner, *, name, site_type, camera_setup, address, guard_post, lat, lng, zones):
    """Save a new site from the site planner and send it to the admin for verification.

    Every zone gets a heat sensor; with the camera kit, critical zones also get a camera.
    """
    site = Site.objects.create(
        owner=owner,
        name=name,
        site_type=site_type,
        camera_setup=camera_setup,
        address=address,
        guard_post=guard_post,
        lat=lat,
        lng=lng,
        status=Site.Status.REVIEW,
        verification_status=Site.VerificationStatus.PENDING,
        hazards_reviewed=timezone.localdate(),
    )
    threshold = config.critical_total()
    for zone_data in zones:
        zone = Zone.objects.create(site=site, **zone_data)
        with_camera = site.camera_setup == "kit" and is_critical_zone(
            ignition=zone.ignition, fuel=zone.fuel, people=zone.people, value=zone.value,
            threshold=threshold,
        )
        add_zone_devices(site, zone, with_camera=with_camera)
    SiteVerification.objects.create(
        site=site,
        kind="Premises",
        name=site.name,
        detail=f"{site.address} · owner: {display_name(owner)} · {len(zones)} zones",
    )
    audit.record("site_submitted", actor=owner, site=site, to_status=Site.VerificationStatus.PENDING)
    return site


@transaction.atomic
def add_hazard(site, *, material, hazard_class, quantity, zone_name, actor):
    """Record a hazardous material stored in one of the site's zones."""
    zone = Zone.objects.filter(site=site, name=zone_name).first()
    if zone is None:
        raise ValidationError("Choose a zone belonging to this site.")
    hazard_class_record = HazardClass.objects.filter(name=hazard_class, active=True).first()
    if hazard_class_record is None:
        raise ValidationError("Choose an active hazard class.")
    hazard = site.hazards.create(zone=zone, material=material, hazard_class=hazard_class_record, quantity=quantity)
    audit.record("hazard_added", actor=actor, site=site, details={"material": material})
    return hazard


@transaction.atomic
def mark_hazards_reviewed(site, actor):
    """The owner confirms today that the hazard list is still correct."""
    site.hazards_reviewed = timezone.localdate()
    site.save(update_fields=["hazards_reviewed", "updated_at"])
    audit.record("hazards_reviewed", actor=actor, site=site)


# ---------------------------------------------------------------------------
# Guard posts: the duty operator decides which guard watches which location
# ---------------------------------------------------------------------------

def _check_guard(guard):
    if not guard.is_active or not guard.groups.filter(name=Role.SECURITY_GUARD).exists():
        raise ValidationError("Choose an active security guard account.")


@transaction.atomic
def post_guard(actor, site, guard):
    """Post a security guard at a site. A guard may be posted at several sites."""
    _check_guard(guard)
    _, created = SiteMembership.objects.get_or_create(site=site, user=guard, role=SiteMembership.Role.GUARD)
    if not created:
        raise ValidationError(f"{display_name(guard)} is already posted at {site.name}.")
    audit.record("guard_posted", actor=actor, site=site, details={
        "target_user_id": guard.pk, "target_username": guard.get_username(),
    })


@transaction.atomic
def remove_guard_post(actor, site, guard):
    """Take a guard off a site. Their account stays; they just stop seeing this site."""
    deleted, _ = SiteMembership.objects.filter(site=site, user=guard, role=SiteMembership.Role.GUARD).delete()
    if not deleted:
        raise ValidationError(f"{display_name(guard)} is not posted at {site.name}.")
    audit.record("guard_post_removed", actor=actor, site=site, details={
        "target_user_id": guard.pk, "target_username": guard.get_username(),
    })
