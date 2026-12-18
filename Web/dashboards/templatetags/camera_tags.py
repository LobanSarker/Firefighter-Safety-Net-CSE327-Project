"""Links for cameras that upload their own pictures (an ESP32-CAM). See devices/frames.py.

{% camera_upload_link camera as url %}  the camera's newest picture, or "" for an ordinary camera
{% camera_ai_link camera as url %}      its latest AI fire/smoke check (devices/fire_ai.py), or ""

Only pages that already checked the viewer may see this site render the tag, so the
signed link itself is the permission to watch (it stops working after a few hours).
"""
from django import template
from django.urls import reverse

from ..devices import frames

register = template.Library()


@register.simple_tag
def camera_upload_link(camera):
    if not frames.uploads_pictures(camera.identifier):
        return ""
    return reverse("dashboards:camera_frame", args=[frames.frame_link_token(camera.identifier)])


@register.simple_tag
def camera_ai_link(camera):
    if not frames.uploads_pictures(camera.identifier):
        return ""
    return reverse("dashboards:camera_ai_status", args=[frames.frame_link_token(camera.identifier)])
