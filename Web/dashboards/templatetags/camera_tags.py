"""{% camera_upload_link camera as url %}: the viewing link for a camera that uploads its
own pictures (an ESP32-CAM), or "" for an ordinary camera. See devices/frames.py.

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
