"""AI fire and smoke detection on the pictures an ESP32-CAM uploads.

The ESP32-CAM is far too small to run the model itself (about 0.5 MB of working
memory against an 11-million-parameter network), so it only takes pictures. The website
checks them here, with the project's own trained model (AI/, YOLOv8s trained on the
D-Fire dataset), exported to ONNX so that OpenCV can run it without PyTorch.

How it works:
  1. devices/api.upload_frame() calls check_frame_if_due() for every uploaded picture.
     At most one picture per camera is checked every FIRE_AI_EVERY_SECONDS, in a
     background thread, so the camera's upload is answered at once.
  2. detect() finds fire and smoke in the picture.
  3. When to alert:
     - clear fire (at least INSTANT_FIRE_CONFIDENCE sure) alerts at once, so the duty
       operator sees it about 2-3 seconds after it appears in front of the camera;
     - anything less sure, and all smoke, uses the 3-of-5 rule from AI/detect.py: an
       alert only when fire or smoke was seen in NEEDED_HITS of the last WINDOW checks,
       so one odd picture (a red jacket, a bright lamp that looks like haze) does not
       wake the control room. Smoke is never instant: bright lights fool the model.
  4. alerts/actions.raise_camera_alert() opens the alert for the duty operator, who
     checks the live picture before anyone is sent.
  5. ai_status() gives the monitoring pages the latest result (the "AI" badge and the
     box drawn around the fire).

Settings (firefighter/settings.py): FIRE_AI_ENABLED, FIRE_AI_MODEL,
FIRE_AI_EVERY_SECONDS, FIRE_AI_IN_BACKGROUND.
"""
import logging
import os
import threading
import time
from pathlib import Path

from django.conf import settings
from django.core.cache import caches
from django.db import connection

from ..alerts.actions import raise_camera_alert

logger = logging.getLogger(__name__)

# The model's classes, in the order it was trained with (AI/data.yaml).
CLASS_NAMES = ("smoke", "fire")
# The ONNX model takes square pictures of this size; it must match IMAGE_SIZE in
# AI/export_onnx.py. 480 instead of the 640 the model was trained at: about twice as
# fast on the free server's small CPU, and it still finds a match flame as well.
IMAGE_SIZE = 480
# A detection counts when the model is at least this sure (AI/detect.py uses 0.4 too).
MIN_CONFIDENCE = 0.4
# The 3-of-5 rule: alert when fire/smoke was seen in NEEDED_HITS of the last WINDOW checks.
WINDOW = 5
NEEDED_HITS = 3
# Fire seen at least this sure in a single check alerts at once (no 3-of-5 wait).
# In tests on the live camera a match flame scored 53-82%, an empty room under 35%.
INSTANT_FIRE_CONFIDENCE = 0.5
# Results older than this are not shown ("AI waiting for pictures").
RESULT_FRESH_SECONDS = 30

# One model per server process, loaded the first time it is needed.
_model = None
_model_lock = threading.Lock()
_model_failed = False
# One OpenCV network must not run in two threads at once.
_run_lock = threading.Lock()
# Only one check at a time per process: the free server has very little CPU.
_busy = threading.Lock()


def _store():
    return caches["camera_frames"]


# ---------------------------------------------------------------- the model


def _load_model():
    """The OpenCV network, or None when OpenCV or the model file is missing."""
    global _model, _model_failed
    if _model is not None or _model_failed:
        return _model
    with _model_lock:
        if _model is None and not _model_failed:
            path = Path(settings.FIRE_AI_MODEL)
            try:
                import cv2  # imported here so the website still starts without OpenCV
                _model = cv2.dnn.readNetFromONNX(str(path))
            except Exception:  # noqa: BLE001 - any failure just turns the AI off
                logger.exception("Fire AI is off: could not load the model %s", path)
                _model_failed = True
    return _model


def available():
    """True when AI checks are switched on and the model can be loaded."""
    return settings.FIRE_AI_ENABLED and _load_model() is not None


def detect(jpeg_bytes):
    """Look for fire and smoke in one JPEG picture.

    Returns {"fire": 0..1, "smoke": 0..1, "box": [x1, y1, x2, y2] or None, "label": ...}:
    the model's highest confidence for each class, and the most confident box, with
    coordinates as fractions of the picture's width and height (0..1).
    """
    import cv2
    import numpy as np

    picture = cv2.imdecode(np.frombuffer(jpeg_bytes, np.uint8), cv2.IMREAD_COLOR)
    if picture is None:
        raise ValueError("The picture could not be decoded.")
    height, width = picture.shape[:2]

    # "Letterbox": shrink the picture to fit IMAGE_SIZE and pad the rest with grey,
    # the same way the model saw its training pictures.
    scale = min(IMAGE_SIZE / width, IMAGE_SIZE / height)
    new_w, new_h = round(width * scale), round(height * scale)
    pad_x, pad_y = (IMAGE_SIZE - new_w) // 2, (IMAGE_SIZE - new_h) // 2
    square = np.full((IMAGE_SIZE, IMAGE_SIZE, 3), 114, np.uint8)
    square[pad_y:pad_y + new_h, pad_x:pad_x + new_w] = cv2.resize(picture, (new_w, new_h))
    blob = cv2.dnn.blobFromImage(square, scalefactor=1 / 255, swapRB=True)

    net = _load_model()
    with _run_lock:
        net.setInput(blob)
        output = net.forward()

    # YOLOv8 output: one row per candidate box, [centre x, centre y, width, height,
    # smoke score, fire score], in IMAGE_SIZE pixels.
    rows = output[0].T
    scores = rows[:, 4:4 + len(CLASS_NAMES)]
    result = {"fire": 0.0, "smoke": 0.0, "box": None, "label": ""}
    if not len(rows):
        return result
    # Each candidate box is the class it scores highest (as in YOLO itself); a class's
    # confidence is its best score among its own boxes.
    winners = scores.argmax(axis=1)
    for index, name in enumerate(CLASS_NAMES):
        own = scores[winners == index, index]
        result[name] = round(float(own.max()), 3) if len(own) else 0.0

    best_row, best_class = np.unravel_index(scores.argmax(), scores.shape)
    if scores[best_row, best_class] >= MIN_CONFIDENCE:
        cx, cy, w, h = (float(v) for v in rows[best_row, :4])
        # Undo the letterbox, then turn pixels into fractions of the original picture.
        x1 = ((cx - w / 2) - pad_x) / scale / width
        y1 = ((cy - h / 2) - pad_y) / scale / height
        x2 = ((cx + w / 2) - pad_x) / scale / width
        y2 = ((cy + h / 2) - pad_y) / scale / height
        result["box"] = [round(min(max(float(v), 0.0), 1.0), 4) for v in (x1, y1, x2, y2)]
        result["label"] = CLASS_NAMES[int(best_class)]
    return result


def sees_fire(result):
    """True when fire or smoke was seen with at least MIN_CONFIDENCE."""
    return result["fire"] >= MIN_CONFIDENCE or result["smoke"] >= MIN_CONFIDENCE


# ---------------------------------------------------------------- checking uploads


def check_frame_if_due(identifier, jpeg_bytes):
    """Check this picture if the camera has not been checked for FIRE_AI_EVERY_SECONDS.

    Returns True when a check was started. cache.add() only succeeds when the key is
    missing, so of many uploads arriving together only one is checked.
    """
    if not settings.FIRE_AI_ENABLED or not _this_process_runs_the_ai():
        return False
    if not available():
        return False
    if not _store().add(f"ai-due:{identifier}", True, timeout=settings.FIRE_AI_EVERY_SECONDS):
        return False
    if settings.FIRE_AI_IN_BACKGROUND:
        threading.Thread(
            target=_check_in_background, args=(identifier, jpeg_bytes), daemon=True, name="fire-ai",
        ).start()
    else:
        check_frame(identifier, jpeg_bytes)
    return True


# The model needs about 120 MB, and the free server has 512 MB for all its web processes,
# so only one process (the first to claim it) loads the model and checks pictures.
AI_PROCESS_CLAIM_SECONDS = 120


def _this_process_runs_the_ai():
    store = _store()
    pid = os.getpid()
    if store.add("ai-process", pid, timeout=AI_PROCESS_CLAIM_SECONDS) or store.get("ai-process") == pid:
        store.touch("ai-process", timeout=AI_PROCESS_CLAIM_SECONDS)  # still alive: keep the claim
        return True
    return False


def _check_in_background(identifier, jpeg_bytes):
    if not _busy.acquire(blocking=False):
        return  # the previous check is still running; skip this picture
    try:
        check_frame(identifier, jpeg_bytes)
    except Exception:  # noqa: BLE001 - a failed check must never stop the next one
        logger.exception("Fire AI check failed for camera %s", identifier)
    finally:
        _busy.release()
        connection.close()  # this thread's own database connection


def check_frame(identifier, jpeg_bytes, now=None):
    """Run the AI on one picture, apply the alert rules (see top), and raise an alert if needed.

    Returns the saved result (see ai_status()).
    """
    now = now if now is not None else time.time()
    started = time.perf_counter()
    result = detect(jpeg_bytes)
    seconds = round(time.perf_counter() - started, 2)

    store = _store()
    recent = list(store.get(f"ai-recent:{identifier}") or [])[-(WINDOW - 1):] + [sees_fire(result)]
    store.set(f"ai-recent:{identifier}", recent, timeout=120)
    hits = sum(recent)

    alert_id = None
    instant = result["fire"] >= INSTANT_FIRE_CONFIDENCE
    if instant or hits >= NEEDED_HITS:
        what = "fire" if result["fire"] >= result["smoke"] else "smoke"
        seen = f"AI saw {what} ({max(result['fire'], result['smoke']):.0%}) on camera {identifier}"
        alert = raise_camera_alert(
            identifier,
            fire_confidence=result["fire"],
            smoke_confidence=result["smoke"],
            summary=(f"{seen}." if instant else f"{seen} in {hits} of the last {len(recent)} checks."),
        )
        if alert is not None:
            alert_id = alert.pk
            logger.warning("Fire AI raised alert %s for camera %s", alert.pk, identifier)

    saved = {**result, "hits": hits, "checks": len(recent), "checked_at": now,
             "seconds": seconds, "alert_id": alert_id}
    store.set(f"ai-result:{identifier}", saved, timeout=RESULT_FRESH_SECONDS * 4)
    return saved


def ai_status(identifier, now=None):
    """What the monitoring page shows in the camera's "AI" badge.

    state is one of: "off" (no model), "waiting" (no recent check), "clear", "smoke", "fire".
    """
    if not available():
        return {"state": "off"}
    now = now if now is not None else time.time()
    saved = _store().get(f"ai-result:{identifier}")
    if not saved or now - saved["checked_at"] > RESULT_FRESH_SECONDS:
        return {"state": "waiting"}
    state = "clear"
    if sees_fire(saved):
        state = "fire" if saved["fire"] >= saved["smoke"] else "smoke"
    return {
        "state": state,
        "fire": saved["fire"],
        "smoke": saved["smoke"],
        "box": saved["box"],
        "hits": saved["hits"],
        "window": WINDOW,
        "needed": NEEDED_HITS,
        "seconds_ago": round(now - saved["checked_at"]),
    }
