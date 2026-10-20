"""
Views for the web dashboards.

For now every view reads from `mock_data`. When the backend is ready, replace the
mock_data calls with real queries (or API calls) that return the same fields.
"""
from django.http import Http404
from django.shortcuts import render

from . import mock_data


def login_view(request):
    # Placeholder: real authentication (Django auth + roles) comes from the backend.
    roles = [
        {"label": "Safety Control Room", "url_name": "dashboards:control_room", "hint": "Duty operator"},
        {"label": "Fire station officer", "url_name": "dashboards:dispatch", "hint": "Dispatch board"},
        {"label": "Owner / manager", "url_name": "dashboards:owner_sites", "hint": "Sites and hazards"},
        {"label": "Platform admin", "url_name": "dashboards:admin_panel", "hint": "Verifications and users"},
    ]
    return render(request, "dashboards/login.html", {"roles": roles})


def control_room(request):
    alerts = mock_data.alerts()
    open_alerts = [a for a in alerts if a["status"] in ("pending", "guard")]
    closed_alerts = [a for a in alerts if a["status"] not in ("pending", "guard")]

    selected_id = request.GET.get("alert")
    selected = mock_data.alert(int(selected_id)) if selected_id and selected_id.isdigit() else None
    if selected is None and open_alerts:
        selected = open_alerts[0]

    return render(request, "dashboards/control_room.html", {
        "active": "control_room",
        "open_alerts": open_alerts,
        "closed_alerts": closed_alerts,
        "selected": selected,
    })


def dispatch(request):
    return render(request, "dashboards/dispatch.html", {
        "active": "dispatch",
        "station": mock_data.station(),
        "incidents": mock_data.incidents(),
        "teams": mock_data.teams(),
    })


def owner_sites(request):
    return render(request, "dashboards/owner_sites.html", {
        "active": "owner",
        "sites": mock_data.sites(),
    })


def owner_site_detail(request, site_id):
    site = mock_data.site(site_id)
    if site is None:
        raise Http404("Site not found")
    return render(request, "dashboards/owner_site_detail.html", {
        "active": "owner",
        "site": site,
        "critical_total": mock_data.CRITICAL_TOTAL,
    })


def admin_panel(request):
    return render(request, "dashboards/admin_panel.html", {
        "active": "admin",
        "pending": mock_data.pending_verifications(),
        "users": mock_data.users(),
    })
