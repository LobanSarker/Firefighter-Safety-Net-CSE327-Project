"""Small helpers for views.py and api.py files: reading requests and building replies.

Nothing here touches the database; it only deals with HTTP details.
"""
import json

from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.utils.http import url_has_allowed_host_and_scheme


def safe_next_url(request, candidate):
    """Return `candidate` only if it points back to this website; otherwise "".

    Stops "?next=https://evil.example" style redirects after login.
    """
    if candidate and url_has_allowed_host_and_scheme(
        candidate, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return candidate
    return ""


def json_body(request):
    """Parse a JSON object from the request body, or raise ValidationError."""
    if request.content_type != "application/json" and not (request.content_type or "").endswith("+json"):
        raise ValidationError("Content-Type must be application/json.")
    try:
        value = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValidationError("Request body must contain valid JSON.") from exc
    if not isinstance(value, dict):
        raise ValidationError("Request body must be a JSON object.")
    return value


def json_error(message, status=400):
    """A JSON error reply in the shape every browser script expects."""
    return JsonResponse({"error": str(message)}, status=status)


def first_error(error):
    """The first message of a ValidationError, for a short reply."""
    return error.messages[0] if error.messages else "Invalid request."


def form_error_text(form):
    """Join every error of a form into one line for a flash message."""
    return "; ".join(error for errors in form.errors.values() for error in errors)
