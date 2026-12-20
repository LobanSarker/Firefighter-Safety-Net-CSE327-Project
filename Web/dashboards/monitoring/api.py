"""Live camera status JSON (online / stale / offline), one endpoint per role so each
can apply its own site rule.

    owner_site_readings         GET /owner/sites/<id>/device-status/
    guard_site_readings         GET /guard/sites/<id>/device-status/
    any_site_readings           GET /monitoring/sites/<id>/device-status/    operators + officers
    firefighter_site_readings   GET /firefighter/sites/<id>/device-status/

All return devices/queries.live_readings(site). A site the user may not watch is "not found".
"""
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_http_methods

from ..core.access import can_guard_site, get_managed_site_or_404, role_required
from ..core.roles import Role
from ..devices.queries import live_readings
from ..models import Site
from .queries import firefighter_may_watch


@role_required(Role.OWNER)
@require_http_methods(["GET"])
def owner_site_readings(request, site_id):
    return JsonResponse(live_readings(get_managed_site_or_404(request.user, site_id)))


@role_required(Role.SECURITY_GUARD)
@require_http_methods(["GET"])
def guard_site_readings(request, site_id):
    site = get_object_or_404(Site, pk=site_id)
    if not can_guard_site(request.user, site):
        raise Http404("Site not found")
    return JsonResponse(live_readings(site))


@role_required(Role.DUTY_OPERATOR, Role.STATION_OFFICER)
@require_http_methods(["GET"])
def any_site_readings(request, site_id):
    site = get_object_or_404(Site, pk=site_id, verification_status=Site.VerificationStatus.APPROVED)
    return JsonResponse(live_readings(site))


@role_required(Role.FIREFIGHTER)
@require_http_methods(["GET"])
def firefighter_site_readings(request, site_id):
    site = get_object_or_404(Site, pk=site_id)
    if not firefighter_may_watch(request.user, site):
        raise Http404("Site not found")
    return JsonResponse(live_readings(site))
