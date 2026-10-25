from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404, JsonResponse

from .models import SiteMembership


ROLE_NAMES = (
    "Owner / manager",
    "Duty operator",
    "Security guard",
    "Station officer",
    "Firefighter",
    "Platform admin",
)


def has_role(user, *roles):
    """Return whether an authenticated account has any requested group role."""
    return bool(
        user.is_authenticated
        and (user.is_superuser or user.groups.filter(name__in=roles).exists())
    )


def role_required(*roles):
    def decorator(view):
        @login_required(login_url="dashboards:login")
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if not has_role(request.user, *roles):
                raise PermissionDenied("Your account does not have access to this page.")
            return view(request, *args, **kwargs)
        return wrapped
    return decorator


def can_manage_site(user, site):
    """Superusers, direct owners, and explicitly delegated owners may manage a site."""
    if user.is_superuser:
        return True
    return (
        site.owner_id == user.pk
        or SiteMembership.objects.filter(site=site, user=user, role=SiteMembership.Role.OWNER).exists()
    )


def can_guard_site(user, site):
    """Keep guard actions scoped to sites assigned through SiteMembership."""
    return user.is_superuser or SiteMembership.objects.filter(
        site=site, user=user, role=SiteMembership.Role.GUARD
    ).exists()


def api_post(*roles):
    """Enforce session auth, role, method, and JSON errors consistently for write APIs."""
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
