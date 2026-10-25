import json

from django.contrib.auth import login, logout, get_user_model
from django.contrib.auth.models import Group
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from . import dashboard_data
from .forms import HazardForm, SiteSubmissionForm
from .models import Alert, AuditEvent, Incident, Site, SiteVerification, StationMembership
from .permissions import ROLE_NAMES, api_post, can_guard_site, can_manage_site, has_role, role_required
from .services import (
    add_hazard,
    apply_alert_action,
    assign_teams,
    mark_hazards_reviewed,
    review_site,
    submit_site,
)
from .translations import LANGUAGES


def _safe_next(request, candidate):
    if candidate and url_has_allowed_host_and_scheme(
        candidate, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return candidate
    return ""


def _role_home(user):
    if user.is_superuser or has_role(user, "Platform admin"):
        return "dashboards:admin_panel"
    if has_role(user, "Duty operator"):
        return "dashboards:control_room"
    if has_role(user, "Station officer", "Firefighter"):
        return "dashboards:dispatch"
    if has_role(user, "Security guard"):
        return "dashboards:guard_dashboard"
    if has_role(user, "Owner / manager"):
        return "dashboards:owner_sites"
    # A valid account may have no dashboard role yet; return it to the public page
    # instead of redirecting /login/ back to itself forever.
    return "dashboards:home"


def _json_body(request):
    if request.content_type != "application/json" and not (request.content_type or "").endswith("+json"):
        raise ValidationError("Content-Type must be application/json.")
    try:
        value = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValidationError("Request body must contain valid JSON.") from exc
    if not isinstance(value, dict):
        raise ValidationError("Request body must be a JSON object.")
    return value


def _api_error(message, status=400):
    return JsonResponse({"error": str(message)}, status=status)


def _validation_message(error):
    return error.messages[0] if error.messages else "Invalid request."


def set_language(request, lang):
    next_url = _safe_next(request, request.GET.get("next", "/")) or "/"
    response = redirect(next_url)
    if lang in LANGUAGES:
        response.set_cookie("lang", lang, max_age=365 * 24 * 60 * 60, samesite="Lax")
    return response


def home(request):
    return render(request, "dashboards/home.html", dashboard_data.landing())


def login_view(request):
    if request.user.is_authenticated:
        return redirect(_role_home(request.user))
    form = AuthenticationForm(request, data=request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.get_user()
        login(request, user)
        return redirect(_safe_next(request, request.POST.get("next")) or _role_home(user))
    return render(request, "dashboards/login.html", {"form": form, "next": _safe_next(request, request.GET.get("next", ""))})


@require_POST
def logout_view(request):
    logout(request)
    return redirect("dashboards:login")


@role_required("Duty operator")
def control_room(request):
    alerts = dashboard_data.alerts()
    open_alerts = sorted(
        (item for item in alerts if item["status"] == Alert.Status.PENDING),
        key=lambda item: item["detected_at"],
    )
    guard_alerts = sorted(
        (item for item in alerts if item["status"] == Alert.Status.GUARD),
        key=lambda item: item["detected_at"],
    )
    closed_alerts = sorted(
        (item for item in alerts if item["status"] not in (Alert.Status.PENDING, Alert.Status.GUARD)),
        key=lambda item: item["updated_at"], reverse=True,
    )
    selected_id = request.GET.get("alert")
    selected = dashboard_data.alert(int(selected_id)) if selected_id and selected_id.isdigit() else None
    if selected is None and open_alerts:
        selected = open_alerts[0]
    return render(request, "dashboards/control_room.html", {
        "active": "control_room", "open_alerts": open_alerts,
        "guard_alerts": guard_alerts, "closed_alerts": closed_alerts, "selected": selected,
        "metrics": dashboard_data.control_room_metrics(),
    })


@role_required("Security guard")
def guard_dashboard(request):
    return render(request, "dashboards/guard_dashboard.html", {
        "active": "guard", "alerts": dashboard_data.alerts_for_guard(request.user),
    })


@role_required("Station officer", "Firefighter")
def dispatch(request):
    station_data = dashboard_data.station(request.user)
    can_assign = has_role(request.user, "Station officer")
    return render(request, "dashboards/dispatch.html", {
        "active": "dispatch", "station": station_data,
        "incidents": dashboard_data.incidents(station_data["id"]),
        "teams": dashboard_data.teams(station_data["id"]),
        "activity": dashboard_data.recent_dispatch_activity(station_data["id"]),
        "can_assign": can_assign,
    })


@role_required("Station officer", "Firefighter")
def incident_log(request):
    station_data = dashboard_data.station(request.user)
    return render(request, "dashboards/incident_log.html", {
        "active": "incident_log", "station": station_data,
        "log": dashboard_data.incident_log(station_data["id"]),
        "stats": dashboard_data.station_analytics(station_data["id"]),
    })


@role_required("Owner / manager")
def owner_sites(request):
    return render(request, "dashboards/owner_sites.html", {
        "active": "owner", "sites": dashboard_data.sites(request.user),
    })


@role_required("Owner / manager")
def owner_site_detail(request, site_id):
    site = dashboard_data.site(site_id, request.user)
    if site is None:
        raise Http404("Site not found")
    return render(request, "dashboards/owner_site_detail.html", {
        "active": "owner", "site": site,
        "site_alerts": dashboard_data.alerts_for_site(site_id),
        "critical_total": dashboard_data.critical_total(),
        "hazard_classes": dashboard_data.hazard_class_names(),
    })


@role_required("Owner / manager")
def owner_add_site(request):
    return render(request, "dashboards/owner_add_site.html", {
        "active": "owner_add", "templates": dashboard_data.zone_templates(),
        "prices": dashboard_data.prices(), "sensors_per_board": dashboard_data.sensors_per_board(),
        "critical_total": dashboard_data.critical_total(),
    })


@role_required("Platform admin")
def admin_panel(request):
    return render(request, "dashboards/admin_panel.html", {
        "active": "admin", "pending": dashboard_data.pending_verifications(),
        "users": dashboard_data.users(), "roles": ROLE_NAMES,
        "hazard_classes": dashboard_data.hazard_classes(), "models": dashboard_data.model_versions(),
        "targets": dashboard_data.model_targets(), "stats": dashboard_data.platform_analytics(),
    })


@api_post("Owner / manager")
def api_create_site(request):
    form = SiteSubmissionForm(request.POST)
    if not form.is_valid():
        return JsonResponse({"errors": form.errors.get_json_data()}, status=400)
    values = form.cleaned_data
    try:
        site = submit_site(
            request.user,
            name=values["name"], site_type=values["site_type"], camera_setup=values["camera_setup"], address=values["address"],
            guard_post=values["guard_post"], lat=values["lat"], lng=values["lng"], zones=values["zones"],
        )
    except ValidationError as exc:
        return _api_error(_validation_message(exc))
    return JsonResponse({"id": site.pk, "message": "Site submitted for verification."}, status=201)


@api_post()
def api_alert_action(request, alert_id):
    try:
        payload = _json_body(request)
        action = payload.get("action")
        alert = get_object_or_404(Alert.objects.select_related("site"), pk=alert_id)
        if action == "owner_escalate":
            if not has_role(request.user, "Owner / manager") or not alert.site_id or not can_manage_site(request.user, alert.site):
                raise PermissionDenied
        elif action == "cancel":
            if not has_role(request.user, "Security guard") or not alert.site_id or not can_guard_site(request.user, alert.site):
                raise PermissionDenied
        elif action in ("confirm", "monitor", "false_alarm", "escalate", "override"):
            if not has_role(request.user, "Duty operator"):
                raise PermissionDenied
        else:
            return _api_error("Unknown alert action.")
        updated = apply_alert_action(alert.pk, action, request.user)
    except ValidationError as exc:
        return _api_error(_validation_message(exc))
    return JsonResponse({"id": updated.pk, "status": updated.status, "message": "Alert updated."})


@api_post("Station officer")
def api_assign_teams(request, incident_id):
    try:
        payload = _json_body(request)
        ids = payload.get("team_ids")
        if not isinstance(ids, list) or len(ids) > 30 or any(type(value) is not int or value <= 0 for value in ids):
            return _api_error("team_ids must be a list of positive integer IDs.")
        get_object_or_404(Incident, pk=incident_id)
        station_ids = request.user.station_memberships.filter(
            role=StationMembership.Role.OFFICER
        ).values_list("station_id", flat=True)
        if not request.user.is_superuser and not _incident_belongs_to_station(incident_id, station_ids):
            raise PermissionDenied
        teams = assign_teams(incident_id, ids, request.user)
    except ValidationError as exc:
        return _api_error(_validation_message(exc))
    return JsonResponse({"team_ids": [team.pk for team in teams], "message": "Team assignments saved."})


def _incident_belongs_to_station(incident_id, station_ids):
    return Incident.objects.filter(pk=incident_id, station_id__in=station_ids).exists()


@api_post("Owner / manager")
def api_add_hazard(request, site_id):
    site = get_object_or_404(Site, pk=site_id)
    if not can_manage_site(request.user, site):
        raise Http404("Site not found")
    try:
        payload = _json_body(request)
    except ValidationError as exc:
        return _api_error(_validation_message(exc))
    form = HazardForm(payload)
    if not form.is_valid():
        return JsonResponse({"errors": form.errors.get_json_data()}, status=400)
    try:
        hazard = add_hazard(site, **{
            "material": form.cleaned_data["material"],
            "hazard_class": form.cleaned_data["hazard_class"],
            "quantity": form.cleaned_data["quantity"],
            "zone_name": form.cleaned_data["zone"],
            "actor": request.user,
        })
    except ValidationError as exc:
        return _api_error(_validation_message(exc))
    return JsonResponse({"id": hazard.pk, "message": "Hazard material saved."}, status=201)


@api_post("Owner / manager")
def api_mark_reviewed(request, site_id):
    site = get_object_or_404(Site, pk=site_id)
    if not can_manage_site(request.user, site):
        raise Http404("Site not found")
    mark_hazards_reviewed(site, request.user)
    return JsonResponse({"reviewed": site.hazards_reviewed.isoformat(), "message": "Hazard profile marked reviewed."})


@api_post("Platform admin")
def api_review_verification(request, verification_id):
    try:
        payload = _json_body(request)
        decision = payload.get("decision")
        note = str(payload.get("note", ""))[:255]
        get_object_or_404(SiteVerification, pk=verification_id)
        verification = review_site(verification_id, decision, request.user, note)
    except ValidationError as exc:
        return _api_error(_validation_message(exc))
    return JsonResponse({"id": verification.pk, "status": verification.status, "message": "Verification decision saved."})


@api_post("Platform admin")
def api_change_user_role(request, user_id):
    try:
        payload = _json_body(request)
    except ValidationError as exc:
        return _api_error(_validation_message(exc))
    role = payload.get("role")
    if role not in ROLE_NAMES:
        return _api_error("Choose a valid role.")
    if role == "Platform admin" and not request.user.is_superuser:
        raise PermissionDenied("Only a superuser can grant platform-admin access.")
    user = get_object_or_404(get_user_model(), pk=user_id)
    if user.is_superuser and role != "Platform admin":
        return _api_error("A superuser role cannot be changed here.", status=409)
    if user.pk == request.user.pk and role != "Platform admin":
        return _api_error("You cannot remove your own platform-admin role.", status=409)
    with transaction.atomic():
        for existing in user.groups.filter(name__in=ROLE_NAMES):
            user.groups.remove(existing)
        group, _ = Group.objects.get_or_create(name=role)
        user.groups.add(group)
        AuditEvent.objects.create(
            actor=request.user,
            action="user_role_changed",
            details={
                "target_user_id": user.pk,
                "target_username": user.get_username(),
                "role": role,
            },
        )
    return JsonResponse({"id": user.pk, "role": role, "message": "Role saved."})
