"""The admin panel's "change role" endpoint (called by static/dashboards/js/app.js).

    change_user_role   POST /api/users/<id>/role/   {"role": "...", "station_id": 3 | "site_id": 5}
"""
from django.contrib.auth import get_user_model
from django.http import JsonResponse
from django.shortcuts import get_object_or_404

from ..core.access import api_post
from ..core.http import json_body, json_error
from ..core.roles import ROLE_NAMES, STATION_ROLES, Role
from ..models import FireStation, Site
from . import actions


def _positive_int(value):
    return type(value) is int and value > 0


@api_post(Role.PLATFORM_ADMIN)
def change_user_role(request, user_id):
    payload = json_body(request)
    role = payload.get("role")
    if role not in ROLE_NAMES:
        return json_error("Choose a valid role.")

    # Station roles need a station and guards need a site; other roles need neither.
    station = site = None
    if role in STATION_ROLES:
        if not _positive_int(payload.get("station_id")):
            return json_error("Select a fire station for this role.")
        station = get_object_or_404(FireStation, pk=payload["station_id"])
    elif role == Role.SECURITY_GUARD:
        if not _positive_int(payload.get("site_id")):
            return json_error("Select a site for the security guard role.")
        site = get_object_or_404(Site, pk=payload["site_id"])

    user = get_object_or_404(get_user_model(), pk=user_id)
    try:
        role_changed = actions.change_role(request.user, user, role, station=station, site=site)
    except actions.RoleChangeConflict as exc:
        return json_error(exc, status=409)
    return JsonResponse({
        "id": user.pk,
        "role": role,
        "role_changed": role_changed,
        "message": "Role saved." if role_changed else "Account assignment saved.",
    })
