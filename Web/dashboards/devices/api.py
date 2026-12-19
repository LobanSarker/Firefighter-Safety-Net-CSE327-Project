"""JSON/image endpoints for hardware devices.

upload_frame   POST  /api/devices/<identifier>/frame/      the ESP32-CAM sends a JPEG (and,
                                                           with a DS18B20 wired to it, the
                                                           zone's temperature in the
                                                           X-Temperature-C header)
view_frame     GET   /api/camera-frames/<token>/latest.jpg the monitoring pages show it
view_ai_status GET   /api/camera-frames/<token>/ai.json    the latest AI fire/smoke check

See frames.py for how pictures are stored and how viewing links are signed, and
fire_ai.py for the AI fire detection.
"""
from django.core.exceptions import ValidationError
from django.http import Http404, HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from ..core.http import json_error
from ..models import Device
from . import fire_ai, frames, queries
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
    # The camera board's DS18B20 sensor: its temperature comes with the picture.
    _save_temperature(identifier, request.META.get("HTTP_X_TEMPERATURE_C"))
    # Every few seconds, the AI looks for fire and smoke in the picture (in the background).
    fire_ai.check_frame_if_due(identifier, data)
    return HttpResponse(status=204)


def _save_temperature(camera_identifier, header_value):
    """Save the temperature a camera sent (X-Temperature-C header) on its zone's heat sensor.

    Saved every few seconds (frames.temperature_due), not for every picture. A missing,
    unreadable or impossible value is ignored so the picture itself still gets through.
    """
    if not header_value:
        return  # no sensor connected to this camera board
    try:
        temperature_c = round(float(header_value), 1)
    except ValueError:
        return
    if not frames.temperature_due(camera_identifier):
        return
    heat_sensor = queries.zone_heat_sensor_identifier(camera_identifier)
    if heat_sensor is None:
        return
    try:
        record_reading(heat_sensor, temperature_c=temperature_c)
    except (Device.DoesNotExist, ValidationError):
        pass  # e.g. 200 °C: outside what a DS18B20 can measure, so a wiring fault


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


@require_GET
def view_ai_status(request, token):
    """The camera's latest AI check, for the "AI" badge on the monitoring pages."""
    identifier = frames.identifier_from_token(token)
    if identifier is None:
        raise Http404("This camera link has expired. Reload the page.")
    response = JsonResponse(fire_ai.ai_status(identifier))
    response["Cache-Control"] = "no-store"
    return response
