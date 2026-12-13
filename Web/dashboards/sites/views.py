"""Owner / manager pages.

    owner_sites               /owner/                           list of my sites
    owner_add_site            /owner/sites/new/                 the zone planner
    owner_site_detail         /owner/sites/<id>/                one site: zones, devices, alerts
    log_device_maintenance    /owner/sites/<id>/maintenance/    form post from the site page
    configure_camera_stream   /owner/sites/<id>/camera-stream/  form post from the site page

Flow: check role (decorator) -> check the owner manages this site (core/access.py)
-> read with queries / change with devices/actions.py -> render or redirect.
"""
from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from ..accounts.forms import AddSecurityGuardForm
from ..alerts import queries as alert_queries
from ..core import config
from ..core.access import get_managed_site_or_404, role_required
from ..core.http import form_error_text
from ..core.roles import Role
from ..devices import actions as device_actions
from ..devices import queries as device_queries
from ..devices.forms import CameraStreamForm, DeviceMaintenanceForm
from ..models import Site
from . import queries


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
        "sensors_per_board": config.sensors_per_board(),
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
        "heat_sensors": device_queries.site_heat_sensors(site_id),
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
