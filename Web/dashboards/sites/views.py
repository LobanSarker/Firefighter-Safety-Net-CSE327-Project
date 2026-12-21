"""Owner / manager pages.

    owner_sites               /owner/                           list of my sites
    owner_add_site            /owner/sites/new/                 the zone planner
    owner_site_detail         /owner/sites/<id>/                one site: zones, devices, alerts
    log_device_maintenance    /owner/sites/<id>/maintenance/    form post from the site page
    configure_camera_stream   /owner/sites/<id>/camera-stream/  form post from the site page
    guard_posts               /control-room/guards/             duty operator: which guard is at which site
    post_guard                /control-room/guards/sites/<id>/post/                 form post: add a guard
    remove_guard_post         /control-room/guards/sites/<id>/remove/<user id>/     form post: remove a guard
    site_floor_plan           /sites/<id>/floor-plan/           the uploaded floor plan (owner, control room, crews, admin)

Flow: check role (decorator) -> check the owner manages this site (core/access.py)
-> read with queries / change with devices/actions.py -> render or redirect.
"""
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from pathlib import Path

from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from ..accounts.forms import AddSecurityGuardForm
from ..alerts import queries as alert_queries
from ..core import config
from ..core.access import can_manage_site, get_managed_site_or_404, has_role, role_required
from ..core.display import display_name
from ..core.http import form_error_text
from ..core.roles import Role
from ..devices import actions as device_actions
from ..devices import queries as device_queries
from ..devices.forms import CameraStreamForm, DeviceMaintenanceForm
from ..models import Site
from . import actions as site_actions
from . import queries
from .forms import GuardPostForm


@role_required(Role.OWNER)
def owner_sites(request):
    return render(request, "dashboards/owner_sites.html", {
        "active": "owner", "sites": queries.site_cards(request.user),
    })


@role_required(Role.OWNER)
def owner_add_site(request):
    return render(request, "dashboards/owner_add_site.html", {
        "active": "owner_add",
        "templates": config.zone_templates(),
        "prices": config.prices(),
        "critical_total": config.critical_total(),
    })


@role_required(Role.OWNER)
def owner_site_detail(request, site_id):
    site_card = queries.site_card(site_id, request.user)
    if site_card is None:
        raise Http404("Site not found")
    site = get_object_or_404(Site, pk=site_id)
    return render(request, "dashboards/owner_site_detail.html", {
        "active": "owner",
        "site": site_card,
        "site_alerts": alert_queries.alerts_for_site(site_id),
        "critical_total": config.critical_total(),
        "hazard_classes": queries.hazard_class_names(),
        "cameras": device_queries.site_cameras(site_id),
        "devices": device_queries.site_devices(site_id),
        "maintenance_history": device_queries.maintenance_history(site_id),
        "guard_access": queries.guard_accounts(site_id),
        "guard_form": AddSecurityGuardForm(),
        "camera_form": CameraStreamForm(site, require_https=request.is_secure()),
        "maintenance_form": DeviceMaintenanceForm(site),
    })


@role_required(Role.OWNER)
@require_POST
def log_device_maintenance(request, site_id):
    """Record maintenance for a device belonging to the owner's site."""
    site = get_managed_site_or_404(request.user, site_id)
    form = DeviceMaintenanceForm(site, request.POST)
    if not form.is_valid():
        messages.error(request, "Please correct the maintenance record: " + form_error_text(form))
        return redirect("dashboards:owner_site_detail", site_id=site.pk)
    record = device_actions.log_maintenance(site, request.user, **form.cleaned_data)
    messages.success(request, f"Maintenance record saved for {record.device.identifier}.")
    return redirect("dashboards:owner_site_detail", site_id=site.pk)


@role_required(Role.OWNER)
@require_POST
def configure_camera_stream(request, site_id):
    """Save a camera's browser stream address without exposing other sites' devices."""
    site = get_managed_site_or_404(request.user, site_id)
    form = CameraStreamForm(site, request.POST, require_https=request.is_secure())
    if not form.is_valid():
        messages.error(request, "Please correct the camera stream settings: " + form_error_text(form))
        return redirect("dashboards:owner_site_detail", site_id=site.pk)
    device_actions.configure_camera_stream(site, request.user, **form.cleaned_data)
    messages.success(request, "Camera stream settings saved. Playback requires a reachable browser-compatible camera stream.")
    return redirect("dashboards:owner_site_detail", site_id=site.pk)


# ---------------------------------------------------------------------------
# Guard posts (duty operator)
# ---------------------------------------------------------------------------

@role_required(Role.DUTY_OPERATOR)
def guard_posts(request):
    """Every location with its posted guards; the operator adds or removes guards here."""
    return render(request, "dashboards/guard_posts.html", {
        "active": "guard_posts", **queries.guard_post_board(),
    })


@role_required(Role.DUTY_OPERATOR)
@require_POST
def post_guard(request, site_id):
    site = get_object_or_404(Site, pk=site_id, verification_status=Site.VerificationStatus.APPROVED)
    form = GuardPostForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Choose a guard to post at " + site.name + ".")
        return redirect("dashboards:guard_posts")
    guard = form.cleaned_data["guard"]
    try:
        site_actions.post_guard(request.user, site, guard)
    except ValidationError as exc:
        messages.error(request, exc.messages[0])
    else:
        messages.success(request, f"{display_name(guard)} is now posted at {site.name}.")
    return redirect(f"{reverse('dashboards:guard_posts')}#site-{site.pk}")


@role_required(Role.DUTY_OPERATOR)
@require_POST
def remove_guard_post(request, site_id, user_id):
    site = get_object_or_404(Site, pk=site_id)
    guard = get_object_or_404(get_user_model(), pk=user_id)
    try:
        site_actions.remove_guard_post(request.user, site, guard)
    except ValidationError as exc:
        messages.error(request, exc.messages[0])
    else:
        messages.success(request, f"{display_name(guard)} is no longer posted at {site.name}.")
    return redirect(f"{reverse('dashboards:guard_posts')}#site-{site.pk}")


@role_required(Role.OWNER, Role.DUTY_OPERATOR, Role.STATION_OFFICER, Role.FIREFIGHTER, Role.PLATFORM_ADMIN)
def site_floor_plan(request, site_id):
    """Show a site's floor plan to its owner, the control room, fire crews and admins."""
    site = get_object_or_404(Site, pk=site_id)
    staff = has_role(request.user, Role.DUTY_OPERATOR, Role.STATION_OFFICER, Role.FIREFIGHTER, Role.PLATFORM_ADMIN)
    if not staff and not can_manage_site(request.user, site):
        raise PermissionDenied("This floor plan belongs to another owner.")
    if not site.floor_plan:
        raise Http404("No floor plan was uploaded for this site.")
    try:
        plan = site.floor_plan.open("rb")
    except (OSError, ValueError) as exc:
        raise Http404("The floor plan is unavailable.") from exc
    return FileResponse(plan, filename=Path(site.floor_plan.name).name)
