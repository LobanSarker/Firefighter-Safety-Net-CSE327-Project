"""Sign in requests that carry the mobile app's token, and answer CORS for /api/.

Token requests:
    A request with "Authorization: Bearer <token>" is treated as that token's user,
    instead of the browser session. A bad or expired token gets 401 straight away (it
    never falls back to a session cookie). Token requests skip Django's CSRF check:
    CSRF attacks ride on cookies a browser sends by itself, and a token is never sent
    by itself, so there is nothing for CSRF to protect.

CORS (only needed when the Flutter app runs in a web browser):
    Origins listed in settings.API_CORS_ALLOWED_ORIGINS may call /api/ paths. Cookies
    are never allowed cross-site, so only token requests work from those origins.

Must come after AuthenticationMiddleware in settings.MIDDLEWARE.
"""
from django.conf import settings
from django.http import HttpResponse, JsonResponse
from django.utils.cache import patch_vary_headers

from .actions import user_for_token

API_PREFIX = "/api/"


def bearer_token(request):
    """The token text from the Authorization header, or None."""
    header = request.META.get("HTTP_AUTHORIZATION", "")
    if header[:7].lower() == "bearer ":
        return header[7:].strip()
    return None


class TokenAuthMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Browser pre-flight check before a cross-site API call.
        if request.method == "OPTIONS" and request.path.startswith(API_PREFIX):
            return self._add_cors(request, HttpResponse(status=204))

        raw = bearer_token(request)
        if raw is not None:
            user = user_for_token(raw)
            if user is None:
                response = JsonResponse({"error": "Your sign-in has expired. Please sign in again."}, status=401)
                return self._add_cors(request, response)
            request.user = user
            request.api_token = raw
            request._dont_enforce_csrf_checks = True  # see the module notes above

        return self._add_cors(request, self.get_response(request))

    @staticmethod
    def _add_cors(request, response):
        origin = request.META.get("HTTP_ORIGIN")
        allowed = getattr(settings, "API_CORS_ALLOWED_ORIGINS", ())
        if origin and request.path.startswith(API_PREFIX) and ("*" in allowed or origin in allowed):
            response["Access-Control-Allow-Origin"] = origin
            response["Access-Control-Allow-Headers"] = "Authorization, Content-Type"
            response["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
            response["Access-Control-Max-Age"] = "600"
            patch_vary_headers(response, ("Origin",))
        return response
