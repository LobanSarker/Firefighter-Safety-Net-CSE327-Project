"""JSON endpoints for owners (called by static/dashboards/js/app.js).

    create_site     POST /api/sites/                       the site planner's "Submit"
    add_hazard      POST /api/sites/<id>/hazards/          add a hazardous material
    mark_reviewed   POST /api/sites/<id>/reviewed/         "hazard list still correct"

@api_post handles sign-in, role and error replies (see core/access.py).
"""
from django.http import JsonResponse

from ..core.access import api_post, get_managed_site_or_404
from ..core.http import json_body
from ..core.roles import Role
from . import actions
from .forms import HazardForm, SiteSubmissionForm



@api_post(Role.OWNER)
def create_site(request):
    form = SiteSubmissionForm(request.POST, request.FILES)
    if not form.is_valid():
        return JsonResponse({"errors": form.errors.get_json_data()}, status=400)
    site = actions.submit_site(request.user, **form.cleaned_data)
    return JsonResponse({"id": site.pk, "message": "Site submitted for verification."}, status=201)


@api_post(Role.OWNER)
def add_hazard(request, site_id):
    site = get_managed_site_or_404(request.user, site_id)
    form = HazardForm(json_body(request))
    if not form.is_valid():
        return JsonResponse({"errors": form.errors.get_json_data()}, status=400)
    values = form.cleaned_data
    hazard = actions.add_hazard(
        site, material=values["material"], hazard_class=values["hazard_class"],
        quantity=values["quantity"], zone_name=values["zone"], actor=request.user,
    )
    return JsonResponse({"id": hazard.pk, "message": "Hazard material saved."}, status=201)


@api_post(Role.OWNER)
def mark_reviewed(request, site_id):
    site = get_managed_site_or_404(request.user, site_id)
    actions.mark_hazards_reviewed(site, request.user)
    return JsonResponse({"reviewed": site.hazards_reviewed.isoformat(), "message": "Hazard profile marked reviewed."})
