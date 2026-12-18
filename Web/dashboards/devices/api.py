"""JSON/image endpoints for hardware devices.

upload_frame   POST  /api/devices/<identifier>/frame/      the ESP32-CAM sends a JPEG
view_frame     GET   /api/camera-frames/<token>/latest.jpg the monitoring pages show it

See frames.py for how pictures are stored and how viewing links are signed.
"""
from django.core.exceptions import ValidationError
from django.http import Http404, HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from ..core.http import json_error
from ..models import Device
from . import frames
from .readings import record_reading


@csrf_exempt  # sent by the camera itself, which proves who it is with its device key
@require_POST
def upload_frame(request, identifier):
    if not frames.key_matches(identifier, request.META.get("HTTP_X_DEVICE_TOKEN", "")):
        return json_error("Wrong or missing X-Device-Token header.", status=403)
    data = request.body
    problem = frames.frame_problem(data)
    if problem:
        return json_error(problem)

    if frames.store_frame(identifier, data):
        # About every 30 seconds: mark the camera online on the monitoring pages.
        try:
            record_reading(identifier)
        except (Device.DoesNotExist, ValidationError):
            return json_error("This camera is not registered on the website.", status=404)
    return HttpResponse(status=204)


@require_GET
def view_frame(request, token):
    """The camera's newest picture. The signed token in the link is the permission."""
    identifier = frames.identifier_from_token(token)
    if identifier is None:
        raise Http404("This camera link has expired. Reload the page.")
    data = frames.latest_frame(identifier)
    if data is None:
        raise Http404("The camera has not sent a picture recently.")
    response = HttpResponse(data, content_type="image/jpeg")
    response["Cache-Control"] = "no-store"
    return response
