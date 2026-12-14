"""JSON endpoints for the mobile app.

    login              POST /api/v1/auth/login/      {"username", "password", "device"} -> {"token", "user"}
    logout             POST /api/v1/auth/logout/     deletes the token that made the request
    state              GET  /api/v1/state/           everything the user's screen shows (mobile/queries.py)
    process_deadlines  GET or POST /api/v1/tasks/process-deadlines/
                       called every minute by an outside scheduler (cron-job.org) with the
                       header "X-Cron-Secret: <CRON_SECRET>"; escalates alerts whose timer ran out

The app's buttons use the website's own endpoints (see mobile/__init__.py), which accept
the same token.
"""
import hmac

from django.conf import settings
from django.contrib.auth import authenticate
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from ..alerts.deadlines import process_alert_deadlines
from ..core.http import first_error, json_body, json_error
from . import throttle
from .actions import issue_token, revoke_token
from .queries import app_role, app_state, user_summary

WEBSITE_ONLY = "This account's role works on the website only. Please sign in there."


def _client_address(request):
    return request.META.get("REMOTE_ADDR", "")


# csrf_exempt: this endpoint never uses the session cookie (it returns a token instead),
# so there is no cookie for a CSRF attack to borrow.
@csrf_exempt
@require_http_methods(["POST"])
def login(request):
    try:
        body = json_body(request)
    except ValidationError as exc:
        return json_error(first_error(exc))
    username, password = body.get("username"), body.get("password")
    device = body.get("device") if isinstance(body.get("device"), str) else ""
    if not isinstance(username, str) or not isinstance(password, str) or not username.strip() or not password:
        return json_error("Enter your username and password.")

    address = _client_address(request)
    if throttle.is_locked(username, address):
        return json_error("Too many wrong passwords. Please wait 15 minutes and try again.", status=429)

    user = authenticate(request, username=username.strip(), password=password)
    if user is None:
        throttle.record_failure(username, address)
        return json_error("Wrong username or password.", status=401)
    throttle.clear(username, address)
    if app_role(user) is None:
        return json_error(WEBSITE_ONLY, status=403)

    return JsonResponse({"token": issue_token(user, device), "user": user_summary(user)})


@require_http_methods(["POST"])
def logout(request):
    token = getattr(request, "api_token", None)
    if token is None:
        return json_error("Sign out needs the app's token.", status=401)
    revoke_token(token)
    return JsonResponse({"signed_out": True})


@require_http_methods(["GET"])
def state(request):
    if not request.user.is_authenticated:
        return json_error("Authentication is required.", status=401)
    if app_role(request.user) is None:
        return json_error(WEBSITE_ONLY, status=403)
    try:
        return JsonResponse(app_state(request.user))
    except PermissionDenied as exc:  # e.g. a firefighter not yet linked to a station
        return json_error(str(exc) or "Your account is not set up yet.", status=403)


@csrf_exempt  # called by a scheduler, protected by the shared secret instead
@require_http_methods(["GET", "POST"])
def process_deadlines(request):
    secret = getattr(settings, "CRON_SECRET", "")
    if not secret:
        raise Http404("Not configured")  # the endpoint does not exist until a secret is set
    given = request.META.get("HTTP_X_CRON_SECRET", "")
    if not hmac.compare_digest(given.encode("utf-8"), secret.encode("utf-8")):
        return json_error("Wrong or missing X-Cron-Secret header.", status=403)
    return JsonResponse({"escalated": process_alert_deadlines()})
