"""AI fire and smoke detection on the pictures an ESP32-CAM uploads.

The ESP32-CAM is far too small to run the model itself (about 0.5 MB of working
memory against an 11-million-parameter network), so it only takes pictures. The website
checks them here, with one of the project's own trained models (AI/), exported to ONNX
so that OpenCV can run it without PyTorch.

Two models; the FIRE_AI_KIND setting picks one:
  - "resnet" (the default): a ResNet18 classifier (AI/resnet/). It answers "is there fire?
    is there smoke?" for a whole picture, and it copes better with the ESP32-CAM's dark,
    blurry, low-quality pictures. It gives no box, so we use a trick: it looks at 5 views
    of every picture, the whole picture and 4 overlapping quarters (see QUARTERS). A small
    flame is 4 times bigger in a quarter than in the whole picture, so it is easier to
    see. The quarter that scores highest also tells roughly WHERE the fire is, and that
    quarter is the box drawn on the monitoring page.
  - "yolo": the YOLOv8s detector (AI/train.py, trained on the D-Fire dataset). It finds
    each flame and puts a tight box around it.

How it works:
  1. devices/api.upload_frame() calls check_frame_if_due() for every uploaded picture.
     At most one picture per camera is checked every FIRE_AI_EVERY_SECONDS, in a
     background thread, so the camera's upload is answered at once.
  2. detect() finds fire and smoke in the picture, with the chosen model.
  3. When to alert:
     - clear fire (at least the model's "instant" value in THRESHOLDS) alerts at once, so
       the duty operator sees it about 2-3 seconds after it appears in front of the camera;
     - anything less sure, and all smoke, uses the 3-of-5 rule from AI/detect.py: an
       alert only when fire or smoke was seen in NEEDED_HITS of the last WINDOW checks,
       so one odd picture (a red jacket, a bright lamp that looks like haze) does not
       wake the control room. Smoke is never instant: bright lights fool the model.
  4. alerts/actions.raise_camera_alert() opens the alert for the duty operator, who
     checks the live picture before anyone is sent.
  5. ai_status() gives the monitoring pages the latest result (the "AI" badge and the
     box drawn around the fire).

Settings (firefighter/settings.py): FIRE_AI_ENABLED, FIRE_AI_KIND, FIRE_AI_MODEL,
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

# Both models' classes, in the order they were trained with (AI/data.yaml).
CLASS_NAMES = ("smoke", "fire")

# How sure the model must be, for each model. The two models score differently, so each
# has its own values:
#   "min":     fire counts as seen (for the 3-of-5 rule and the box) from here.
#   "smoke":   smoke counts as seen from here. Smoke never alerts at once, only by 3-of-5.
#   "instant": fire this sure in a single check alerts at once (no 3-of-5 wait).
THRESHOLDS = {
    # YOLO: AI/detect.py uses 0.4 too. On the live camera a match flame scored 53-82%,
    # an empty room under 35%.
    "yolo": {"min": 0.4, "smoke": 0.4, "instant": 0.5},
    # ResNet: from AI/resnet/evaluate.py on pictures it never trained on.
    #  - Our own ESP32-CAM clips: at 0.4 it found 93% of fire pictures with no false
    #    alarms; at 0.5, 81%; at 0.7 about half. "instant" is 0.6, between the two, so a
    #    clear flame usually alerts at once from a single picture.
    #  - D-Fire's test pictures made to look like ESP32-CAM pictures: at 0.4 it found 97%
    #    of fire pictures with 3% false alarms; at 0.7, 95% with 2%.
    #  - Smoke is much less certain: bright ceiling-light glare scored as smoke in a third
    #    of our camera's pictures at 0.5, but only 1.4% at 0.9 (D-Fire: 88% of smoke found).
    "resnet": {"min": 0.4, "smoke": 0.9, "instant": 0.6},
}

# YOLO: the ONNX model takes square pictures of this size; it must match IMAGE_SIZE in
# AI/export_onnx.py. 480 instead of the 640 the model was trained at: about twice as
# fast on the free server's small CPU, and it still finds a match flame as well.
IMAGE_SIZE = 480

# ResNet: each view is squashed to this size (the size the model was trained at).
RESNET_SIZE = 224
# ResNet: the 4 overlapping quarters it looks at besides the whole picture, as fractions
# of the picture's width and height: (left, top, right, bottom). Each is 60% wide and 60%
# high, so a flame on the middle line is still whole in at least one quarter.
# The order must match the model's training (AI/resnet/): whole picture first, then these.
QUARTERS = (
    (0.0, 0.0, 0.6, 0.6),  # top left
    (0.4, 0.0, 1.0, 0.6),  # top right
    (0.0, 0.4, 0.6, 1.0),  # bottom left
    (0.4, 0.4, 1.0, 1.0),  # bottom right
)

# The 3-of-5 rule: alert when fire/smoke was seen in NEEDED_HITS of the last WINDOW checks.
WINDOW = 5
NEEDED_HITS = 3
# Results older than this are not shown ("AI waiting for pictures").
RESULT_FRESH_SECONDS = 30

# One model per server process, loaded the first time it is needed. They are kept by
# file name, so a different FIRE_AI_MODEL (in tests) loads its own model.
_models = {}
_model_lock = threading.Lock()
_failed_models = set()
# One OpenCV network must not run in two threads at once.
_run_lock = threading.Lock()
# Only one check at a time per process: the free server has very little CPU.
_busy = threading.Lock()


def _store():
    return caches["camera_frames"]


# ---------------------------------------------------------------- the model


def _load_model():
    """The OpenCV network, or None when OpenCV or the model file is missing."""
    path = str(Path(settings.FIRE_AI_MODEL))
    if path in _models or path in _failed_models:
        return _models.get(path)
    with _model_lock:
        if path not in _models and path not in _failed_models:
            try:
                import cv2  # imported here so the website still starts without OpenCV
                _models[path] = cv2.dnn.readNetFromONNX(path)
            except Exception:  # noqa: BLE001 - any failure just turns the AI off
                logger.exception("Fire AI is off: could not load the model %s", path)
                _failed_models.add(path)
    return _models.get(path)


def available():
    """True when AI checks are switched on and the model can be loaded."""
    return settings.FIRE_AI_ENABLED and _load_model() is not None


def _kind():
    """The model in use: "resnet" or "yolo" (the FIRE_AI_KIND setting)."""
    return settings.FIRE_AI_KIND


def min_confidence():
    """Fire counts as seen from this confidence (the model's "min" in THRESHOLDS)."""
    return THRESHOLDS[_kind()]["min"]


def smoke_confidence():
    """Smoke counts as seen from this confidence (the model's "smoke" in THRESHOLDS)."""
    return THRESHOLDS[_kind()]["smoke"]


def instant_fire_confidence():
    """Fire this sure alerts at once (the model's "instant" in THRESHOLDS)."""
    return THRESHOLDS[_kind()]["instant"]


def _decode(jpeg_bytes):
    """The JPEG as an OpenCV picture (height x width x 3, BGR colour order)."""
    import cv2
    import numpy as np

    picture = cv2.imdecode(np.frombuffer(jpeg_bytes, np.uint8), cv2.IMREAD_COLOR)
    if picture is None:
        raise ValueError("The picture could not be decoded.")
    return picture


def detect(jpeg_bytes):
    """Look for fire and smoke in one JPEG picture, with the model FIRE_AI_KIND names.

    Returns {"fire": 0..1, "smoke": 0..1, "box": [x1, y1, x2, y2] or None, "label": ...}:
    the model's highest confidence for each class, and where it saw the more likely one,
    with coordinates as fractions of the picture's width and height (0..1).
    label is "fire", "smoke", or "" when neither reached its threshold (then box is None).
    """
    picture = _decode(jpeg_bytes)
    if _kind() == "yolo":
        return _detect_yolo(picture)
    return _detect_resnet(picture)


def _detect_resnet(picture):
    """detect() with the ResNet18 classifier, which looks at 5 views of the picture."""
    import cv2
    import numpy as np

    height, width = picture.shape[:2]
    # View 0 is the whole picture; views 1-4 are the QUARTERS. Each view is squashed
    # (not padded) to RESNET_SIZE x RESNET_SIZE, the same way as in training.
    views = [cv2.resize(picture, (RESNET_SIZE, RESNET_SIZE), interpolation=cv2.INTER_AREA)]
    for left, top, right, bottom in QUARTERS:
        rows = slice(round(top * height), round(bottom * height))
        columns = slice(round(left * width), round(right * width))
        part = picture[rows, columns]
        views.append(cv2.resize(part, (RESNET_SIZE, RESNET_SIZE), interpolation=cv2.INTER_AREA))
    # One batch of 5: colours 0..1 in RGB order. The model does the rest of the
    # preparation (ImageNet mean and spread) itself.
    blob = cv2.dnn.blobFromImages(views, scalefactor=1 / 255, swapRB=True)

    net = _load_model()
    with _run_lock:
        net.setInput(blob)
        output = net.forward()

    # One row per view, [smoke, fire], each already 0..1.
    scores = np.asarray(output, dtype=np.float32).reshape(len(views), len(CLASS_NAMES))
    result = {"fire": 0.0, "smoke": 0.0, "box": None, "label": ""}
    # Each class's confidence is its best score in any of the 5 views.
    for index, name in enumerate(CLASS_NAMES):
        result[name] = round(float(scores[:, index].max()), 3)

    # Fire comes first; smoke only counts at its own, stricter level (see THRESHOLDS).
    best = ""
    if result["fire"] >= min_confidence():
        best = "fire"
    elif result["smoke"] >= smoke_confidence():
        best = "smoke"
    if best:
        result["label"] = best
        # The box is the quarter where that class scored highest: a rough "where".
        quarter_scores = scores[1:, CLASS_NAMES.index(best)]
        result["box"] = [round(v, 4) for v in QUARTERS[int(quarter_scores.argmax())]]
    return result


def _detect_yolo(picture):
    """detect() with the YOLOv8 detector, which finds a box around each flame."""
    import cv2
    import numpy as np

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
    if scores[best_row, best_class] >= min_confidence():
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
    """True when fire (min_confidence()) or smoke (smoke_confidence()) was seen."""
    return result["fire"] >= min_confidence() or result["smoke"] >= smoke_confidence()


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
    instant = result["fire"] >= instant_fire_confidence()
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
    The box from detect() is not sent: the website shows no box around the fire.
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
        "hits": saved["hits"],
        "window": WINDOW,
        "needed": NEEDED_HITS,
        "seconds_ago": round(now - saved["checked_at"]),
    }
