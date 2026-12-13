"""Sign-in, sign-up and the "create an account" form posts.

    login_view       /login/                               anyone
    logout_view      /logout/                              POST only
    owner_signup     /signup/owner/                        public owner sign-up
    create_user      /admin-panel/users/new/               platform admin, any role
    add_firefighter  /dispatch/firefighters/new/           station officer, own station
    add_site_guard   /owner/sites/<id>/guards/new/         owner, one of own sites

Flow: form validates -> accounts/actions.py saves + audits -> flash message -> redirect.
"""
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST, require_http_methods

from ..core.access import get_managed_site_or_404, has_role, is_station_member, role_required, user_station
from ..core.http import form_error_text, safe_next_url
from ..core.roles import Role
from . import actions
from .forms import AddFirefighterForm, AddSecurityGuardForm, CreateUserForm, OwnerSignupForm

# Where each role lands after signing in, checked from top to bottom.
HOME_PAGE_BY_ROLE = (
    (Role.PLATFORM_ADMIN, "dashboards:admin_panel"),
    (Role.DUTY_OPERATOR, "dashboards:control_room"),
    (Role.STATION_OFFICER, "dashboards:dispatch"),
    (Role.FIREFIGHTER, "dashboards:dispatch"),
    (Role.SECURITY_GUARD, "dashboards:guard_dashboard"),
    (Role.OWNER, "dashboards:owner_sites"),
)


def home_page_for(user):
    """The URL name of the user's own dashboard."""
    for role, url_name in HOME_PAGE_BY_ROLE:
        if has_role(user, role):
            return url_name
    # An account with no role yet goes to the public page instead of looping on /login/.
    return "dashboards:home"


def login_view(request):
    if request.user.is_authenticated:
        return redirect(home_page_for(request.user))
    form = AuthenticationForm(request, data=request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.get_user()
        login(request, user)
        return redirect(safe_next_url(request, request.POST.get("next")) or home_page_for(user))
    return render(request, "dashboards/login.html", {
        "form": form, "next": safe_next_url(request, request.GET.get("next", "")),
    })


@require_POST
def logout_view(request):
    logout(request)
    return redirect("dashboards:login")


@require_http_methods(["GET", "POST"])
def owner_signup(request):
    """Public owner / manager sign-up; the account is active and signed in straight away."""
    form = OwnerSignupForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        user = actions.sign_up_owner(form.cleaned_data)
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        messages.success(request, "Your owner account is ready.")
        return redirect(home_page_for(user))
    return render(request, "dashboards/signup.html", {"form": form})


@role_required(Role.PLATFORM_ADMIN)
@require_POST
def create_user(request):
    """Platform admin creates an account of any role with a password they assign."""
    form = CreateUserForm(request.POST, allow_platform_admin=request.user.is_superuser)
    if not form.is_valid():
        messages.error(request, "Please correct the new account form: " + form_error_text(form))
        return redirect("dashboards:admin_panel")
    user = actions.create_account_as_admin(request.user, form.cleaned_data)
    messages.success(
        request,
        f"Account \"{user.username}\" created as {form.cleaned_data['role']}. Share the username and password with them.",
    )
    return redirect("dashboards:admin_panel")


@role_required(Role.STATION_OFFICER)
@require_POST
def add_firefighter(request):
    """Station officer adds a firefighter. The station is always the officer's own."""
    form = AddFirefighterForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Please correct the firefighter form: " + form_error_text(form))
        return redirect("dashboards:dispatch")
    station = user_station(request.user)
    if not is_station_member(request.user, station.pk, officer_only=True):
        raise PermissionDenied("Only an officer assigned to this station can add its firefighters.")
    user = actions.add_firefighter(request.user, station, form.cleaned_data)
    messages.success(request, f"Firefighter account \"{user.username}\" created for {station.name}.")
    return redirect("dashboards:dispatch")


@role_required(Role.OWNER)
@require_POST
def add_site_guard(request, site_id):
    """Owner creates a security guard account for one site they manage."""
    site = get_managed_site_or_404(request.user, site_id)
    form = AddSecurityGuardForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Please correct the guard form: " + form_error_text(form))
        return redirect("dashboards:owner_site_detail", site_id=site.pk)
    user = actions.add_site_guard(request.user, site, form.cleaned_data)
    messages.success(request, f"Guard account \"{user.username}\" created for {site.name}.")
    return redirect("dashboards:owner_site_detail", site_id=site.pk)
