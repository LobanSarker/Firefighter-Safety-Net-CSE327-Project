"""Who is allowed to do what.

Every permission rule of the website lives in this file, so there is one place to read
or change it:

  Roles       has_role(), and the @role_required / @api_post decorators for views
  Sites       can_manage_site(), can_guard_site() and their query filters
  Stations    user_station(), is_station_member(), can_access_incident()

Used by: the views.py / api.py file of every feature, and by queries that must only
return the current user's records.
"""
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404

from ..models import FireStation, Site, SiteMembership, StationMembership
from .roles import ROLE_NAMES, Role


# ---------------------------------------------------------------------------
# Roles
# ---------------------------------------------------------------------------

def has_role(user, *roles):
    """True when a signed-in user is a superuser or belongs to any of the given roles."""
    return bool(
        user.is_authenticated
        and (user.is_superuser or user.groups.filter(name__in=roles).exists())
    )


def role_of(user):
    """The role shown for an account: "Platform admin" for superusers, else its role group.

    Reads user.groups.all(), so prefetch "groups" when calling this for many users.
    """
    if user.is_superuser:
        return Role.PLATFORM_ADMIN
    names = {group.name for group in user.groups.all()}
    return next((name for name in ROLE_NAMES if name in names), "—")


def role_required(*roles):
    """Decorator for HTML pages: send anonymous users to login, refuse other roles (403)."""
    def decorator(view):
        @login_required(login_url="dashboards:login")
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if not has_role(request.user, *roles):
                raise PermissionDenied("Your account does not have access to this page.")
            return view(request, *args, **kwargs)
        return wrapped
    return decorator


def api_post(*roles):
    """Decorator for JSON write endpoints.

    Checks the method (POST only), sign-in and role, and turns the usual Django errors
    into JSON so the browser script always gets {"error": "..."}:
        PermissionDenied -> 403, Http404 -> 404, ValidationError -> 400.
    """
    def decorate(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if request.method != "POST":
                return JsonResponse(
                    {"error": "This endpoint accepts POST requests only."},
                    status=405,
                    headers={"Allow": "POST"},
                )
            if not request.user.is_authenticated:
                return JsonResponse({"error": "Authentication is required."}, status=401)
            if roles and not has_role(request.user, *roles):
                return JsonResponse({"error": "Your account does not have permission for this action."}, status=403)
            try:
                return view(request, *args, **kwargs)
            except PermissionDenied as exc:
                return JsonResponse(
                    {"error": str(exc) or "Your account does not have permission for this action."},
                    status=403,
                )
            except Http404:
                return JsonResponse({"error": "The requested record was not found."}, status=404)
            except ValidationError as exc:
                messages = exc.messages
                return JsonResponse(
                    {"error": messages[0] if messages else "The submitted data is invalid."},
                    status=400,
                )
        return wrapped
    return decorate


# ---------------------------------------------------------------------------
# Sites (owners and guards)
# ---------------------------------------------------------------------------

def can_manage_site(user, site):
    """Superusers, the site's owner, and owners added through SiteMembership may manage it."""
    if user.is_superuser:
        return True
    return (
        site.owner_id == user.pk
        or SiteMembership.objects.filter(site=site, user=user, role=SiteMembership.Role.OWNER).exists()
    )


def get_managed_site_or_404(user, site_id):
    """Load a site the user manages. Other people's sites look "not found" (404),
    so the page does not even reveal that the site exists."""
    site = get_object_or_404(Site, pk=site_id)
    if not can_manage_site(user, site):
        raise Http404("Site not found")
    return site


def managed_sites(queryset, user):
    """Narrow a Site queryset to the sites `user` may manage (same rule as can_manage_site)."""
    if user.is_superuser:
        return queryset
    return queryset.filter(
        Q(owner=user) | Q(memberships__user=user, memberships__role=SiteMembership.Role.OWNER)
    ).distinct()


def can_guard_site(user, site):
    """Guards may only act on sites they are assigned to through SiteMembership."""
    return user.is_superuser or SiteMembership.objects.filter(
        site=site, user=user, role=SiteMembership.Role.GUARD,
    ).exists()


def guarded_site_ids(user):
    """IDs of the sites a guard is assigned to (use with site_id__in=...)."""
    return SiteMembership.objects.filter(
        user=user, role=SiteMembership.Role.GUARD,
    ).values_list("site_id", flat=True)


# ---------------------------------------------------------------------------
# Fire stations (officers and firefighters)
# ---------------------------------------------------------------------------

def user_station(user):
    """Return the FireStation this account works at (superusers get the first station).

    Raises PermissionDenied when a station role has not been linked to a station yet.
    """
    query = FireStation.objects.all()
    if not user.is_superuser:
        query = query.filter(memberships__user=user).distinct()
    station = query.order_by("name").first()
    if station is None:
        raise PermissionDenied("Ask a platform administrator to assign your account to a fire station.")
    return station


def is_station_member(user, station_id, *, officer_only=False):
    """True if the user works at this station (officer or firefighter, or officer only)."""
    if user.is_superuser:
        return True
    roles = (StationMembership.Role.OFFICER,) if officer_only else (
        StationMembership.Role.OFFICER, StationMembership.Role.FIREFIGHTER,
    )
    return user.station_memberships.filter(station_id=station_id, role__in=roles).exists()


def can_access_incident(user, incident, *, officer_only=False):
    """Incidents are only visible to the station they were sent to."""
    return is_station_member(user, incident.station_id, officer_only=officer_only)
