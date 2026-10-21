"""
Views for the website: the public landing page, sign-in, and one dashboard per role.

For now every view reads from `mock_data`. When the backend is ready, replace the
mock_data calls with real queries (or API calls) that return the same fields.

Buttons that would change data (Confirm, Assign, Approve, ...) are handled in the
browser by `static/dashboards/js/app.js` and only show what would happen. The backend
will turn them into real POST requests.
"""
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme

from . import mock_data
from .translations import LANGUAGES


# ---------------------------------------------------------------------------
# Language switch (EN / বাংলা)
# ---------------------------------------------------------------------------
def set_language(request, lang):
    """
    Remember the chosen language in a cookie for a year, then go back to the page the
    visitor was on (?next=...). context_processors.language reads the cookie.
    """
    next_url = request.GET.get("next", "/")
    # Only redirect to pages on this site, never to an outside address.
    if not url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()},
                                           require_https=request.is_secure()):
        next_url = "/"
    response = redirect(next_url)
    if lang in LANGUAGES:
        response.set_cookie("lang", lang, max_age=365 * 24 * 60 * 60, samesite="Lax")
    return response


# ---------------------------------------------------------------------------
# Public pages
# ---------------------------------------------------------------------------
def home(request):
    """Public landing page: the problem, how the system works, plans and the team."""
    return render(request, "dashboards/home.html", mock_data.landing())


def login_view(request):
    # Placeholder: real authentication (Django auth + roles) comes from the backend.
    # icon / badge: which {% icon %} and colour the role card shows.
    roles = [
        {"label": "Safety Control Room", "url_name": "dashboards:control_room", "hint": "Duty operator",
         "icon": "bell", "badge": "is-teal"},
        {"label": "Fire station officer", "url_name": "dashboards:dispatch", "hint": "Dispatch board",
         "icon": "map", "badge": "is-navy"},
        {"label": "Owner / manager", "url_name": "dashboards:owner_sites", "hint": "Sites and hazards",
         "icon": "building", "badge": "is-fire"},
        {"label": "Platform admin", "url_name": "dashboards:admin_panel", "hint": "Verifications and users",
         "icon": "shield", "badge": "is-gray"},
    ]
    return render(request, "dashboards/login.html", {"roles": roles})


# ---------------------------------------------------------------------------
# Safety Control Room (duty operator)
# ---------------------------------------------------------------------------
def control_room(request):
    alerts = mock_data.alerts()
    open_alerts = [a for a in alerts if a["status"] == "pending"]       # need a verdict
    guard_alerts = [a for a in alerts if a["status"] == "guard"]        # confirmed, guard deciding
    closed_alerts = [a for a in alerts if a["status"] not in ("pending", "guard")]

    # The alert shown on the right: the one in ?alert=<id>, otherwise the first open one.
    selected_id = request.GET.get("alert")
    selected = mock_data.alert(int(selected_id)) if selected_id and selected_id.isdigit() else None
    if selected is None and open_alerts:
        selected = open_alerts[0]

    return render(request, "dashboards/control_room.html", {
        "active": "control_room",
        "open_alerts": open_alerts,
        "guard_alerts": guard_alerts,
        "closed_alerts": closed_alerts,
        "selected": selected,
    })


# ---------------------------------------------------------------------------
# Fire station officer
# ---------------------------------------------------------------------------
def dispatch(request):
    return render(request, "dashboards/dispatch.html", {
        "active": "dispatch",
        "station": mock_data.station(),
        "incidents": mock_data.incidents(),
        "teams": mock_data.teams(),
    })


def incident_log(request):
    return render(request, "dashboards/incident_log.html", {
        "active": "incident_log",
        "station": mock_data.station(),
        "log": mock_data.incident_log(),
        "stats": mock_data.station_analytics(),
    })


# ---------------------------------------------------------------------------
# Owner / manager
# ---------------------------------------------------------------------------
def owner_sites(request):
    sites = mock_data.sites()
    return render(request, "dashboards/owner_sites.html", {
        "active": "owner",
        "sites": sites,
        # Confirmed alerts across all sites, shown as banners at the top of the page.
        "site_alerts": [a for s in sites for a in mock_data.alerts_for_site(s["id"])],
    })


def owner_site_detail(request, site_id):
    site = mock_data.site(site_id)
    if site is None:
        raise Http404("Site not found")
    return render(request, "dashboards/owner_site_detail.html", {
        "active": "owner",
        "site": site,
        "site_alerts": mock_data.alerts_for_site(site_id),
        "critical_total": mock_data.CRITICAL_TOTAL,
        "hazard_classes": mock_data.HAZARD_CLASS_NAMES,
    })


def owner_add_site(request):
    """Register a new site. The scoring and cost are worked out live in the browser."""
    return render(request, "dashboards/owner_add_site.html", {
        "active": "owner_add",
        "templates": mock_data.zone_templates(),
        "prices": mock_data.PRICES,
        "sensors_per_board": mock_data.SENSORS_PER_BOARD,
        "critical_total": mock_data.CRITICAL_TOTAL,
    })


# ---------------------------------------------------------------------------
# Platform admin
# ---------------------------------------------------------------------------
def admin_panel(request):
    return render(request, "dashboards/admin_panel.html", {
        "active": "admin",
        "pending": mock_data.pending_verifications(),
        "users": mock_data.users(),
        "roles": mock_data.roles(),
        "hazard_classes": mock_data.hazard_classes(),
        "models": mock_data.model_versions(),
        "targets": mock_data.model_targets(),
        "stats": mock_data.platform_analytics(),
    })
