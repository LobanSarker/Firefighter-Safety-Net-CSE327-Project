"""Live pictures from cameras that upload them (the ESP32-CAM in Hardware/esp32cam/).

How it works:
  1. The camera POSTs a JPEG about once a second to /api/devices/<identifier>/frame/,
     with its secret key in the X-Device-Token header (keys: settings.CAMERA_TOKENS).
  2. store_frame() keeps only the newest picture, in the "camera_frames" cache: a folder
     on the server's disk, so the database is not touched for every picture.
  3. The monitoring pages show the camera through a signed link (frame_link) that stays
     valid for VIEW_LINK_HOURS; the page reloads the picture every second.

Nothing here writes to the database. The device's "online / last seen" heartbeat goes
through devices/readings.record_reading(), like every other hardware report.
"""
import hmac
import time

from django.conf import settings
from django.core import signing
from django.core.cache import caches

# A JPEG file always starts with these two bytes.
JPEG_START = b"\xff\xd8"
# An ESP32-CAM picture at 640x480 is about 20-60 KB; anything far bigger is not one.
MAX_FRAME_BYTES = 400 * 1024
# A picture older than this means the camera has stopped sending ("waiting for camera").
FRAME_FRESH_SECONDS = 20
# How long a viewing link from a monitoring page keeps working.
VIEW_LINK_HOURS = 12
# Save the online/last-seen heartbeat at most this often (not for every picture).
HEARTBEAT_EVERY_SECONDS = 30
# Save the temperature the camera sends with its pictures at most this often.
TEMPERATURE_EVERY_SECONDS = 5

_SIGNING_SALT = "dashboards.camera-frame"


def _store():
    return caches["camera_frames"]


def uploads_pictures(identifier):
    """True when this camera sends its own pictures (it has a key in CAMERA_TOKENS)."""
    return identifier in settings.CAMERA_TOKENS


def key_matches(identifier, presented_key):
    """True when the key a camera sent is the one configured for it."""
    expected = settings.CAMERA_TOKENS.get(identifier)
    if not expected or not presented_key:
        return False
    return hmac.compare_digest(expected.encode(), presented_key.encode())


def frame_problem(data):
    """Why these bytes cannot be stored as a picture, or "" when they can."""
    if not data:
        return "The picture is empty."
    if len(data) > MAX_FRAME_BYTES:
        return f"The picture is larger than {MAX_FRAME_BYTES // 1024} KB."
    if not data.startswith(JPEG_START):
        return "Send the picture as a JPEG."
    return ""


def store_frame(identifier, data, now=None):
    """Keep this picture as the camera's newest. Returns True when a heartbeat is due."""
    now = now or time.time()
    store = _store()
    store.set(f"frame:{identifier}", (now, data), timeout=FRAME_FRESH_SECONDS * 3)
    # add() only succeeds when no heartbeat was recorded in the last HEARTBEAT_EVERY_SECONDS.
    return store.add(f"heartbeat:{identifier}", now, timeout=HEARTBEAT_EVERY_SECONDS)


def temperature_due(identifier):
    """True when the temperature sent with this picture should be saved (every few seconds).

    The camera sends its sensor's temperature with every picture, about once a second;
    saving it every TEMPERATURE_EVERY_SECONDS is plenty and keeps database writes low.
    """
    return _store().add(f"temperature:{identifier}", True, timeout=TEMPERATURE_EVERY_SECONDS)


def latest_frame(identifier, now=None):
    """The camera's newest picture as bytes, or None when it has not sent one recently."""
    entry = _store().get(f"frame:{identifier}")
    if not entry:
        return None
    taken_at, data = entry
    if (now or time.time()) - taken_at > FRAME_FRESH_SECONDS:
        return None
    return data


def frame_link_token(identifier):
    """A signed, time-limited token naming one camera (used in the viewing link)."""
    return signing.dumps(identifier, salt=_SIGNING_SALT, compress=True)


def identifier_from_token(token):
    """The camera a viewing token names, or None if it is forged or expired."""
    try:
        return signing.loads(token, salt=_SIGNING_SALT, max_age=VIEW_LINK_HOURS * 3600)
    except signing.BadSignature:
        return None
