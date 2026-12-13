"""Monitoring pages: pick a site, watch its cameras and heat sensors.

    guard_monitoring         /guard/monitoring/              my assigned sites
    operator_monitoring      /control-room/monitoring/       every approved site
    officer_monitoring       /station/monitoring/            every approved site
    firefighter_monitoring   /firefighter/monitoring/        sites near my station

The page polls monitoring/api.py for fresh readings.
"""
from django.shortcuts import render

from ..core.access import role_required
from ..core.roles import Role
from . import queries


def _picker_page(request, *, sites, active, kicker, subheading, empty_message, sensor_api):
    """Render the shared "pick a site" page; ?site=<id> opens that site's panel."""
    selected_id = request.GET.get("site", "")
    selected = next((entry for entry in sites if str(entry["site"].pk) == selected_id), None)
    return render(request, "dashboards/site_picker_monitoring.html", {
        "active": active,
        "kicker": kicker,
        "subheading": subheading,
        "empty_message": empty_message,
        "sensor_api": sensor_api,
        "monitoring_sites": sites,
        "selected_monitoring": selected,
    })


@role_required(Role.SECURITY_GUARD)
def guard_monitoring(request):
    """Show a guard the camera feeds and stored heat readings for assigned sites."""
    return render(request, "dashboards/guard_monitoring.html", {
        "active": "guard_monitoring",
        "monitored_sites": queries.guard_sites(request.user),
    })


@role_required(Role.DUTY_OPERATOR)
def operator_monitoring(request):
    """Control room: pick any approved owner location and watch its cameras."""
    return _picker_page(
        request, sites=queries.all_approved_sites(), active="operator_monitoring",
        kicker="Safety Control Room",
        subheading="Watch the cameras and heat sensors at any owner's location.",
        empty_message="No approved owner locations yet.",
        sensor_api="dashboards:api_any_site_sensor_readings",
    )


@role_required(Role.STATION_OFFICER)
def officer_monitoring(request):
    """Station officer: pick any approved owner location and watch its cameras."""
    return _picker_page(
        request, sites=queries.all_approved_sites(), active="officer_monitoring",
        kicker=Role.STATION_OFFICER,
        subheading="Watch the cameras and heat sensors at any owner's location.",
        empty_message="No approved owner locations yet.",
        sensor_api="dashboards:api_any_site_sensor_readings",
    )


@role_required(Role.FIREFIGHTER)
def firefighter_monitoring(request):
    """Let firefighters select a nearby approved owner site to monitor, at any time."""
    return _picker_page(
        request, sites=queries.firefighter_sites(request.user), active="firefighter_monitoring",
        kicker=Role.FIREFIGHTER,
        subheading="Monitor owner locations near your station at any time.",
        empty_message="No approved owner locations are available in your station's response area.",
        sensor_api="dashboards:api_firefighter_sensor_readings",
    )
