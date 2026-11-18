import json
import logging
from pathlib import Path

from django.conf import settings
from django.contrib.auth import login, logout, get_user_model
from django.contrib.auth.models import Group
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import FileResponse, Http404, JsonResponse
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST, require_http_methods

from . import dashboard_data, verification_documents
from .accounts import (
    ExistingAccountError,
    account_setup_token_hash,
    create_pending_user,
    issue_account_setup,
    prepare_account_invitation,
    send_account_setup_email,
    send_role_change_email,
)
from .forms import AccountSetupForm, CameraStreamForm, DeviceMaintenanceForm, HazardForm, IncidentCloseoutForm, IncidentUpdateForm, InviteFirefighterForm, InviteSecurityGuardForm, InviteUserForm, OwnerSignupForm, SiteSubmissionForm
from .models import AccountSetup, Alert, AuditEvent, Device, DeviceMaintenance, FireStation, Incident, IncidentUpdate, IncidentUpdateAcknowledgement, OwnerProfile, Site, SiteVerification, SiteMembership, StationMembership
from .permissions import ROLE_NAMES, api_post, can_guard_site, can_manage_site, has_role, role_required
from .services import (
    add_hazard,
    apply_alert_action,
    assign_teams,
    close_incident,
    mark_hazards_reviewed,
    review_site,
    submit_site,
)
from .translations import LANGUAGES


logger = logging.getLogger(__name__)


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


@require_http_methods(["GET", "POST"])
def owner_signup(request):
    """Register an owner account, then verify their email through the setup link."""
    form = OwnerSignupForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        email = form.cleaned_data["email"]
        User = get_user_model()
        user = User.objects.filter(email__iexact=email).first()
        can_prepare = user is None or (
            user.username.startswith("setup_")
            and not user.is_active
            and not user.has_usable_password()
            and not user.account_setups.filter(accepted_at__isnull=True, role__gt="").exclude(role="Owner / manager").exists()
        )
        if can_prepare:
            with transaction.atomic():
                if user is None:
                    user = create_pending_user(email)
                user.first_name = form.cleaned_data["first_name"]
                user.last_name = form.cleaned_data["last_name"]
                user.save(update_fields=["first_name", "last_name"])
                _, raw_token = issue_account_setup(
                    user,
                    "Owner / manager",
                    first_name=user.first_name,
                    last_name=user.last_name,
                    organization_name=form.cleaned_data["organization_name"],
                    phone=form.cleaned_data["phone"],
                    verification_document=form.cleaned_data.get("verification_document") or "",
                )
            try:
                send_account_setup_email(request, user, "Owner / manager", raw_token)
            except Exception:
                logger.exception("Could not send owner signup setup email to %s", email)
        return render(request, "dashboards/signup_sent.html", {
            "email": email, "ttl_hours": max(1, settings.ACCOUNT_SETUP_TTL_HOURS),
        })
    return render(request, "dashboards/signup.html", {"form": form})


def complete_account_setup(request, token):
    """Validate a one-time email token, then activate the account and assigned role."""
    token_hash = account_setup_token_hash(token)
    setup = AccountSetup.objects.select_related("user", "station", "site").filter(token_hash=token_hash).first()
    if setup is None:
        raise Http404("Account setup link not found.")

    if setup.accepted_at or setup.expires_at <= timezone.now():
        return render(request, "dashboards/account_setup.html", {
            "form": None, "setup": setup, "invalid_link": True,
        }, status=410)

    owner_account = setup.role == "Owner / manager"
    initial = {
        "username": "",
        "first_name": setup.first_name or setup.user.first_name,
        "last_name": setup.last_name or setup.user.last_name,
        "organization_name": setup.organization_name,
        "phone": setup.phone,
    }
    form = AccountSetupForm(
        setup.user,
        request.POST or None,
        request.FILES or None,
        owner_account=owner_account,
        initial=initial,
    )
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            setup = AccountSetup.objects.select_for_update().select_related("user", "station", "site").get(pk=setup.pk)
            if setup.accepted_at or setup.expires_at <= timezone.now():
                return render(request, "dashboards/account_setup.html", {
                    "form": None, "setup": setup, "invalid_link": True,
                }, status=410)
            if setup.role == "Platform admin" and not (setup.requested_by_id and setup.requested_by.is_superuser):
                return render(request, "dashboards/account_setup.html", {
                    "form": None, "setup": setup, "invalid_link": True,
                }, status=410)

            user = form.save(commit=False)
            user.username = form.cleaned_data["username"]
            user.first_name = form.cleaned_data["first_name"]
            user.last_name = form.cleaned_data["last_name"]
            user.is_active = True
            user.save()

            for role_name in ROLE_NAMES:
                user.groups.remove(*user.groups.filter(name__in=ROLE_NAMES))
            role_group, _ = Group.objects.get_or_create(name=setup.role)
            user.groups.add(role_group)

            if setup.role == "Station officer" and setup.station_id:
                StationMembership.objects.update_or_create(
                    user=user,
                    defaults={"station": setup.station, "role": StationMembership.Role.OFFICER},
                )
            elif setup.role == "Firefighter" and setup.station_id:
                StationMembership.objects.update_or_create(
                    user=user,
                    defaults={"station": setup.station, "role": StationMembership.Role.FIREFIGHTER},
                )
            elif setup.role == "Security guard" and setup.site_id:
                SiteMembership.objects.get_or_create(
                    site=setup.site, user=user, role=SiteMembership.Role.GUARD,
                )

            if owner_account:
                profile, _ = OwnerProfile.objects.get_or_create(user=user)
                profile.organization_name = form.cleaned_data.get("organization_name", setup.organization_name)
                profile.phone = form.cleaned_data.get("phone", setup.phone)
                uploaded_document = form.cleaned_data.get("verification_document")
                if uploaded_document:
                    profile.verification_document = uploaded_document
                elif setup.verification_document:
                    profile.verification_document = setup.verification_document.name
                profile.save()
                # Transfer the file reference to the profile; retain the private file.
                if setup.verification_document:
                    setup.verification_document = ""

            setup.accepted_at = timezone.now()
            setup.save(update_fields=["accepted_at", "verification_document"])
            AuditEvent.objects.create(
                actor=user,
                action="account_setup_completed",
                details={"role": setup.role, "setup_id": setup.pk},
            )

        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        return redirect(_role_home(user))

    return render(request, "dashboards/account_setup.html", {
        "form": form, "setup": setup, "invalid_link": False,
    })


def service_worker(request):
    """Serve the PWA worker at the origin root so it can provide a safe offline shell."""
    worker_path = Path(__file__).resolve().parent / "static" / "dashboards" / "js" / "service-worker.js"
    response = FileResponse(open(worker_path, "rb"), content_type="application/javascript")
    response["Service-Worker-Allowed"] = "/"
    response["Cache-Control"] = "no-cache"
    return response


@role_required("Platform admin")
@require_POST
def invite_user(request):
    """Prepare an inactive account and email the recipient their one-time setup link."""
    form = InviteUserForm(request.POST, allow_platform_admin=request.user.is_superuser)
    if not form.is_valid():
        messages.error(request, "Please correct the invitation form: " + "; ".join(
            error for errors in form.errors.values() for error in errors
        ))
        return redirect("dashboards:admin_panel")

    values = form.cleaned_data
    email = values["email"]
    try:
        with transaction.atomic():
            user, setup, raw_token = prepare_account_invitation(
                email,
                values["role"],
                requested_by=request.user,
                station=values.get("station"),
                site=values.get("site"),
                first_name=values["first_name"],
                last_name=values["last_name"],
                allow_pending_resend=True,
            )
            AuditEvent.objects.create(
                actor=request.user,
                action="account_invited",
                details={"target_email": email, "role": values["role"], "setup_id": setup.pk},
            )
    except ExistingAccountError:
        messages.error(request, "An account already uses that email. Change the role from the Users and roles list.")
        return redirect("dashboards:admin_panel")

    try:
        send_account_setup_email(request, user, values["role"], raw_token)
    except Exception:
        logger.exception("Could not send account setup email to %s", email)
        messages.error(request, "The account is pending, but its email could not be sent. Check email settings and invite again.")
    else:
        messages.success(request, f"Setup email sent to {email}. The link expires in {settings.ACCOUNT_SETUP_TTL_HOURS} hours.")
    return redirect("dashboards:admin_panel")


@role_required("Station officer")
@require_POST
def invite_firefighter(request):
    """Let a station officer invite a firefighter into the officer's current station."""
    form = InviteFirefighterForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Please correct the invitation form: " + "; ".join(
            error for errors in form.errors.values() for error in errors
        ))
        return redirect("dashboards:dispatch")

    station_data = dashboard_data.station(request.user)
    station = get_object_or_404(FireStation, pk=station_data["id"])
    if not request.user.is_superuser and not request.user.station_memberships.filter(
        station=station, role=StationMembership.Role.OFFICER,
    ).exists():
        raise PermissionDenied("Only an officer assigned to this station can invite its firefighters.")

    email = form.cleaned_data["email"]
    try:
        with transaction.atomic():
            user, setup, raw_token = prepare_account_invitation(
                email,
                "Firefighter",
                requested_by=request.user,
                station=station,
                first_name=form.cleaned_data["first_name"],
                last_name=form.cleaned_data["last_name"],
            )
            AuditEvent.objects.create(
                actor=request.user,
                action="firefighter_invited",
                details={"target_email": email, "station_id": station.pk, "setup_id": setup.pk},
            )
    except ExistingAccountError:
        messages.error(request, "An account already uses that email. Ask a platform administrator to update its role.")
        return redirect("dashboards:dispatch")

    try:
        send_account_setup_email(request, user, "Firefighter", raw_token)
    except Exception:
        logger.exception("Could not send firefighter setup email to %s", email)
        messages.error(request, "The firefighter account is pending, but its email could not be sent. Contact a platform administrator.")
    else:
        messages.success(request, f"Firefighter setup email sent to {email} for {station.name}.")
    return redirect("dashboards:dispatch")


@role_required("Platform admin")
def owner_document_download(request, user_id):
    """Stream an owner document only to platform administrators."""
    profile = OwnerProfile.objects.filter(user_id=user_id).first()
    document = profile.verification_document if profile and profile.verification_document else None
    if document is None:
        pending_setup = AccountSetup.objects.filter(
            user_id=user_id, accepted_at__isnull=True, expires_at__gt=timezone.now(),
        ).exclude(verification_document="").order_by("-created_at").first()
        document = pending_setup.verification_document if pending_setup else None
    if not document:
        raise Http404("No supporting document was uploaded.")
    try:
        document_file = document.open("rb")
    except (OSError, ValueError) as exc:
        logger.warning("Owner document for user %s is unavailable: %s", user_id, exc)
        raise Http404("The supporting document is unavailable.") from exc
    return FileResponse(
        document_file,
        as_attachment=True,
        filename=Path(document.name).name,
    )


@role_required("Platform admin")
def verification_document(request, verification_id, slug):
    """Show one supporting document of a verification request (fake template for now)."""
    verification = get_object_or_404(
        SiteVerification.objects.select_related("site", "site__owner"), pk=verification_id,
    )
    context = verification_documents.render_document(verification, slug)
    if context is None:
        raise Http404("Document not found")
    return render(request, "dashboards/verification_document.html", context)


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


@role_required("Security guard")
def guard_monitoring(request):
    """Show a guard the camera feeds and stored heat readings for assigned sites."""
    return render(request, "dashboards/guard_monitoring.html", {
        "active": "guard_monitoring",
        "monitored_sites": dashboard_data.guard_monitoring_sites(request.user),
    })


@role_required("Firefighter")
def firefighter_monitoring(request):
    """Let firefighters select a nearby approved owner site to monitor, at any time."""
    monitoring_sites = dashboard_data.firefighter_monitoring_sites(request.user)
    selected_id = request.GET.get("site", "")
    selected_monitoring = next(
        (entry for entry in monitoring_sites if str(entry["site"].pk) == selected_id),
        None,
    )
    return render(request, "dashboards/site_picker_monitoring.html", {
        "active": "firefighter_monitoring",
        "kicker": "Firefighter",
        "subheading": "Monitor owner locations near your station at any time.",
        "empty_message": "No approved owner locations are available in your station's response area.",
        "sensor_api": "dashboards:api_firefighter_sensor_readings",
        "monitoring_sites": monitoring_sites,
        "selected_monitoring": selected_monitoring,
    })


def _all_sites_monitoring(request, active, kicker):
    """Render the site picker over every approved owner location (operators and officers)."""
    monitoring_sites = dashboard_data.operator_monitoring_sites()
    selected_id = request.GET.get("site", "")
    selected_monitoring = next(
        (entry for entry in monitoring_sites if str(entry["site"].pk) == selected_id),
        None,
    )
    return render(request, "dashboards/site_picker_monitoring.html", {
        "active": active,
        "kicker": kicker,
        "subheading": "Watch the cameras and heat sensors at any owner's location.",
        "empty_message": "No approved owner locations yet.",
        "sensor_api": "dashboards:api_any_site_sensor_readings",
        "monitoring_sites": monitoring_sites,
        "selected_monitoring": selected_monitoring,
    })


@role_required("Duty operator")
def operator_monitoring(request):
    """Control room: pick any approved owner location and watch its cameras."""
    return _all_sites_monitoring(request, "operator_monitoring", "Safety Control Room")


@role_required("Station officer")
def officer_monitoring(request):
    """Station officer: pick any approved owner location and watch its cameras."""
    return _all_sites_monitoring(request, "officer_monitoring", "Station officer")


@role_required("Station officer", "Firefighter")
def dispatch(request):
    station_data = dashboard_data.station(request.user)
    can_assign = request.user.is_superuser or request.user.station_memberships.filter(
        station_id=station_data["id"], role=StationMembership.Role.OFFICER,
    ).exists()
    can_communicate = request.user.is_superuser or request.user.station_memberships.filter(
        station_id=station_data["id"], role__in=(StationMembership.Role.OFFICER, StationMembership.Role.FIREFIGHTER),
    ).exists()
    can_invite_firefighters = request.user.is_superuser or request.user.station_memberships.filter(
        station_id=station_data["id"], role=StationMembership.Role.OFFICER,
    ).exists()
    return render(request, "dashboards/dispatch.html", {
        "active": "dispatch", "station": station_data,
        "incidents": dashboard_data.incidents(station_data["id"], user=request.user),
        "teams": dashboard_data.teams(station_data["id"]),
        "activity": dashboard_data.recent_dispatch_activity(station_data["id"]),
        "can_assign": can_assign,
        "can_invite_firefighters": can_invite_firefighters,
        "can_communicate": can_communicate,
        "incident_outcomes": Incident.Outcome.choices,
    })


@role_required("Station officer", "Firefighter")
def incident_log(request):
    station_data = dashboard_data.station(request.user)
    search = request.GET.get("q", "").strip()[:120]
    return render(request, "dashboards/incident_log.html", {
        "active": "incident_log", "station": station_data,
        "log": dashboard_data.incident_log(station_data["id"], search=search),
        "stats": dashboard_data.station_analytics(station_data["id"]),
        "search": search,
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
    site_model = get_object_or_404(Site, pk=site_id)
    return render(request, "dashboards/owner_site_detail.html", {
        "active": "owner", "site": site,
        "site_alerts": dashboard_data.alerts_for_site(site_id),
        "critical_total": dashboard_data.critical_total(),
        "hazard_classes": dashboard_data.hazard_class_names(),
        "cameras": dashboard_data.camera_devices(site_id),
        "heat_sensors": dashboard_data.heat_sensor_devices(site_id),
        "devices": dashboard_data.site_devices(site_id),
        "maintenance_history": dashboard_data.device_maintenance_history(site_id),
        "guard_access": dashboard_data.site_guard_access(site_id),
        "guard_form": InviteSecurityGuardForm(),
        "camera_form": CameraStreamForm(site_model, require_https=request.is_secure()),
        "maintenance_form": DeviceMaintenanceForm(site_model),
    })


@role_required("Owner / manager")
@require_POST
def log_device_maintenance(request, site_id):
    """Record maintenance for a device belonging to the owner's site."""
    site = get_object_or_404(Site, pk=site_id)
    if not can_manage_site(request.user, site):
        raise Http404("Site not found")
    form = DeviceMaintenanceForm(site, request.POST)
    if not form.is_valid():
        messages.error(request, "Please correct the maintenance record: " + "; ".join(
            error for errors in form.errors.values() for error in errors
        ))
        return redirect("dashboards:owner_site_detail", site_id=site.pk)
    with transaction.atomic():
        record = DeviceMaintenance.objects.create(
            device=form.cleaned_data["device"],
            performed_by=request.user,
            kind=form.cleaned_data["kind"],
            notes=form.cleaned_data["notes"],
        )
        AuditEvent.objects.create(
            actor=request.user,
            site=site,
            action="device_maintenance_logged",
            details={"device": record.device.identifier, "kind": record.get_kind_display(), "notes": record.notes},
        )
    messages.success(request, f"Maintenance record saved for {record.device.identifier}.")
    return redirect("dashboards:owner_site_detail", site_id=site.pk)


@role_required("Owner / manager")
@require_POST
def invite_site_guard(request, site_id):
    """Invite a security guard to one site the owner is allowed to manage."""
    site = get_object_or_404(Site, pk=site_id)
    if not can_manage_site(request.user, site):
        raise Http404("Site not found")
    form = InviteSecurityGuardForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Please correct the guard invitation form: " + "; ".join(
            error for errors in form.errors.values() for error in errors
        ))
        return redirect("dashboards:owner_site_detail", site_id=site.pk)

    email = form.cleaned_data["email"]
    try:
        with transaction.atomic():
            user, setup, raw_token = prepare_account_invitation(
                email,
                "Security guard",
                requested_by=request.user,
                site=site,
                first_name=form.cleaned_data["first_name"],
                last_name=form.cleaned_data["last_name"],
            )
            AuditEvent.objects.create(
                actor=request.user,
                site=site,
                action="guard_invited",
                details={"target_email": email, "setup_id": setup.pk},
            )
    except ExistingAccountError:
        messages.error(request, "An account already uses that email. Ask a platform administrator to update its role.")
        return redirect("dashboards:owner_site_detail", site_id=site.pk)

    try:
        send_account_setup_email(request, user, "Security guard", raw_token)
    except Exception:
        logger.exception("Could not send guard setup email to %s", email)
        messages.error(request, "The guard invitation is pending, but its email could not be sent. Contact a platform administrator.")
    else:
        messages.success(request, f"Guard setup email sent to {email} for {site.name}.")
    return redirect("dashboards:owner_site_detail", site_id=site.pk)


@role_required("Owner / manager")
@require_POST
def configure_camera_stream(request, site_id):
    """Save a camera's browser stream address without exposing other sites' devices."""
    site = get_object_or_404(Site, pk=site_id)
    if not can_manage_site(request.user, site):
        raise Http404("Site not found")
    form = CameraStreamForm(site, request.POST, require_https=request.is_secure())
    if not form.is_valid():
        messages.error(request, "Please correct the camera stream settings: " + "; ".join(
            error for errors in form.errors.values() for error in errors
        ))
        return redirect("dashboards:owner_site_detail", site_id=site.pk)

    device = form.cleaned_data["device"]
    device.stream_url = form.cleaned_data["stream_url"]
    device.stream_type = form.cleaned_data["stream_type"]
    device.save(update_fields=["stream_url", "stream_type"])
    AuditEvent.objects.create(
        actor=request.user,
        site=site,
        action="camera_stream_configured",
        details={"device_id": device.pk, "configured": bool(device.stream_url), "stream_type": device.stream_type},
    )
    messages.success(request, "Camera stream settings saved. Playback requires a reachable browser-compatible camera stream.")
    return redirect("dashboards:owner_site_detail", site_id=site.pk)


@role_required("Owner / manager")
@require_http_methods(["GET"])
def api_site_sensor_readings(request, site_id):
    """Return fresh database readings, scoped to a site the current owner can manage."""
    site = get_object_or_404(Site, pk=site_id)
    if not can_manage_site(request.user, site):
        raise Http404("Site not found")
    return JsonResponse({
        "devices": dashboard_data.site_device_health(site),
        "sensors": dashboard_data.site_sensor_readings(site),
    })


@role_required("Security guard")
@require_http_methods(["GET"])
def api_guard_sensor_readings(request, site_id):
    """Return sensor readings only when the guard is assigned to the requested site."""
    site = get_object_or_404(Site, pk=site_id)
    if not can_guard_site(request.user, site):
        raise Http404("Site not found")
    return JsonResponse({
        "devices": dashboard_data.site_device_health(site),
        "sensors": dashboard_data.site_sensor_readings(site),
    })


@role_required("Duty operator", "Station officer")
@require_http_methods(["GET"])
def api_any_site_sensor_readings(request, site_id):
    """Serve live sensor updates for any approved owner site (operators and station officers)."""
    site = get_object_or_404(Site, pk=site_id, verification_status=Site.VerificationStatus.APPROVED)
    return JsonResponse({
        "devices": dashboard_data.site_device_health(site),
        "sensors": dashboard_data.site_sensor_readings(site),
    })


@role_required("Firefighter")
@require_http_methods(["GET"])
def api_firefighter_sensor_readings(request, site_id):
    """Serve sensor updates for a site in the firefighter's station area, at any time."""
    site = get_object_or_404(Site, pk=site_id)
    station = dashboard_data.firefighter_service_station(request.user, site)
    if station is None:
        raise Http404("Site not found")
    return JsonResponse({
        "devices": dashboard_data.site_device_health(site),
        "sensors": dashboard_data.site_sensor_readings(site),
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
        "stations": FireStation.objects.order_by("name"),
        "sites": Site.objects.order_by("name"),
        "invite_form": InviteUserForm(allow_platform_admin=request.user.is_superuser),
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


def _user_can_access_incident(user, incident):
    """Check station membership before exposing an incident communication or closeout."""
    return user.is_superuser or user.station_memberships.filter(
        station_id=incident.station_id,
        role__in=(StationMembership.Role.OFFICER, StationMembership.Role.FIREFIGHTER),
    ).exists()


@role_required("Station officer", "Firefighter")
@require_POST
def post_incident_update(request, incident_id):
    """Add a timestamped message to an active incident at the user's station."""
    incident = get_object_or_404(Incident, pk=incident_id)
    if not _user_can_access_incident(request.user, incident):
        raise Http404("Incident not found")
    if incident.status != Incident.Status.ACTIVE:
        messages.error(request, "Updates can only be added to an active incident.")
        return redirect("dashboards:dispatch")
    form = IncidentUpdateForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Please enter an incident update of 1,000 characters or fewer.")
        return redirect("dashboards:dispatch")
    with transaction.atomic():
        update = IncidentUpdate.objects.create(
            incident=incident, author=request.user, message=form.cleaned_data["message"],
        )
        author = request.user.get_full_name() or request.user.get_username()
        AuditEvent.objects.create(
            actor=request.user,
            site=incident.site,
            alert=incident.alert,
            incident=incident,
            action="incident_update_posted",
            details={
                "update_id": update.pk,
                "label": "Incident update",
                "description": f"{author}: {update.message}",
            },
        )
    messages.success(request, "Incident update posted.")
    return redirect("dashboards:dispatch")


@role_required("Station officer", "Firefighter")
@require_POST
def acknowledge_incident_update(request, update_id):
    """Record a single read receipt for a message shared with the incident team."""
    update = get_object_or_404(IncidentUpdate.objects.select_related("incident", "incident__site", "incident__alert"), pk=update_id)
    if not _user_can_access_incident(request.user, update.incident):
        raise Http404("Update not found")
    _record_incident_update_acknowledgement(update, request.user)
    return redirect("dashboards:dispatch")


def _record_incident_update_acknowledgement(update, user):
    with transaction.atomic():
        _, created = IncidentUpdateAcknowledgement.objects.get_or_create(update=update, user=user)
        if created:
            author = user.get_full_name() or user.get_username()
            AuditEvent.objects.create(
                actor=user,
                site=update.incident.site,
                alert=update.incident.alert,
                incident=update.incident,
                action="incident_update_acknowledged",
                details={
                    "update_id": update.pk,
                    "label": "Update acknowledged",
                    "description": f"{author} acknowledged an incident update.",
                },
            )
    return created


@api_post("Station officer", "Firefighter")
def api_acknowledge_incident_update(request, update_id):
    """Acknowledge an update without leaving the live dispatch board."""
    update = get_object_or_404(IncidentUpdate.objects.select_related("incident", "incident__site", "incident__alert"), pk=update_id)
    if not _user_can_access_incident(request.user, update.incident):
        raise PermissionDenied
    created = _record_incident_update_acknowledgement(update, request.user)
    return JsonResponse({"acknowledged": True, "created": created})


@role_required("Station officer", "Firefighter")
@require_http_methods(["GET"])
def api_dispatch_incident_updates(request, station_id):
    """Poll the active incident message feed for a station the user belongs to."""
    if not request.user.is_superuser and not request.user.station_memberships.filter(
        station_id=station_id,
        role__in=(StationMembership.Role.OFFICER, StationMembership.Role.FIREFIGHTER),
    ).exists():
        raise Http404("Station not found")
    incidents = dashboard_data.incident_updates(station_id, request.user)
    for incident in incidents:
        for update in incident["updates"]:
            update["ack_form_url"] = reverse("dashboards:acknowledge_incident_update", args=[update["id"]])
            update["ack_api_url"] = reverse("dashboards:api_acknowledge_incident_update", args=[update["id"]])
    return JsonResponse({
        "incidents": incidents,
        "active_incident_ids": [item["incident_id"] for item in incidents],
    })


@role_required("Station officer")
@require_POST
def close_incident_view(request, incident_id):
    """Collect a closeout summary and release the response teams at this station."""
    incident = get_object_or_404(Incident, pk=incident_id)
    if not request.user.is_superuser and not request.user.station_memberships.filter(
        station_id=incident.station_id, role=StationMembership.Role.OFFICER,
    ).exists():
        raise Http404("Incident not found")
    form = IncidentCloseoutForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Complete the closeout outcome and summary before closing the incident.")
        return redirect("dashboards:dispatch")
    try:
        close_incident(
            incident.pk,
            outcome=form.cleaned_data["outcome"],
            summary=form.cleaned_data["summary"],
            after_action_notes=form.cleaned_data["after_action_notes"],
            actor=request.user,
        )
    except ValidationError as exc:
        messages.error(request, _validation_message(exc))
        return redirect("dashboards:dispatch")
    messages.success(request, f"Incident #{incident.pk} closed and added to the review log.")
    return redirect("dashboards:incident_log")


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
    station = None
    site = None
    if role in ("Station officer", "Firefighter"):
        station_id = payload.get("station_id")
        if type(station_id) is not int or station_id <= 0:
            return _api_error("Select a fire station for this role.")
        station = get_object_or_404(FireStation, pk=station_id)
    elif role == "Security guard":
        site_id = payload.get("site_id")
        if type(site_id) is not int or site_id <= 0:
            return _api_error("Select a site for the security guard role.")
        site = get_object_or_404(Site, pk=site_id)
    user = get_object_or_404(get_user_model(), pk=user_id)
    if user.is_superuser and role != "Platform admin":
        return _api_error("A superuser role cannot be changed here.", status=409)
    if user.pk == request.user.pk and role != "Platform admin":
        return _api_error("You cannot remove your own platform-admin role.", status=409)
    existing_roles = list(user.groups.filter(name__in=ROLE_NAMES).values_list("name", flat=True))
    current_role = "Platform admin" if user.is_superuser else next(
        (name for name in ROLE_NAMES if name in existing_roles), "—",
    )
    role_changed = current_role != role
    with transaction.atomic():
        for existing in user.groups.filter(name__in=ROLE_NAMES):
            user.groups.remove(existing)
        group, _ = Group.objects.get_or_create(name=role)
        user.groups.add(group)
        if role in ("Station officer", "Firefighter"):
            user.station_memberships.all().delete()
            user.site_memberships.all().delete()
            StationMembership.objects.create(
                user=user,
                station=station,
                role=(StationMembership.Role.OFFICER if role == "Station officer" else StationMembership.Role.FIREFIGHTER),
            )
        elif role == "Security guard":
            user.station_memberships.all().delete()
            user.site_memberships.all().delete()
            SiteMembership.objects.create(site=site, user=user, role=SiteMembership.Role.GUARD)
        else:
            user.station_memberships.all().delete()
            if role == "Owner / manager":
                user.site_memberships.filter(role=SiteMembership.Role.GUARD).delete()
            else:
                user.site_memberships.all().delete()
        AuditEvent.objects.create(
            actor=request.user,
            action="user_role_changed" if role_changed else "user_role_assignment_updated",
            details={
                "target_user_id": user.pk,
                "target_username": user.get_username(),
                "previous_role": current_role,
                "role": role,
                "station_id": station.pk if station else None,
                "site_id": site.pk if site else None,
            },
        )
    email_sent = False
    if role_changed and user.email:
        try:
            email_sent = bool(send_role_change_email(user, role))
        except Exception:
            logger.exception("Role for user %s was saved but its notification email failed", user.pk)
    return JsonResponse({
        "id": user.pk,
        "role": role,
        "email_sent": email_sent,
        "role_changed": role_changed,
        "message": (
            "Role saved and the user was emailed." if email_sent
            else "Role saved, but no notification email was sent." if role_changed
            else "Account assignment saved."
        ),
    })
