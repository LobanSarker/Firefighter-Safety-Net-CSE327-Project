"""Run the trained fire/smoke detector on a video, webcam, or IP camera stream.

Implements the temporal check from the proposal: an alert fires only when
fire or smoke appears in at least 3 of the last 5 sampled frames.

Usage (inside the activated venv):
    python detect.py                         # webcam
    python detect.py --source test/fire.mp4  # video file
    python detect.py --source rtsp://...     # IP camera / ESP32-CAM stream
"""
import argparse
from collections import deque
from datetime import datetime

import cv2
from ultralytics import YOLO

WEIGHTS = "weights/best.pt"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", default="0", help="0 = webcam, or a video path / stream URL")
    parser.add_argument("--conf", type=float, default=0.4, help="minimum detection confidence")
    parser.add_argument("--window", type=int, default=5, help="frames in the temporal window")
    parser.add_argument("--needed", type=int, default=3, help="hits needed in the window to alert")
    args = parser.parse_args()

    source = int(args.source) if args.source.isdigit() else args.source
    model = YOLO(WEIGHTS)
    recent = deque(maxlen=args.window)
    alert_on = False

    for result in model.predict(source=source, conf=args.conf, stream=True, verbose=False):
        names = [model.names[int(c)] for c in result.boxes.cls]
        hit = any(n in ("fire", "smoke") for n in names)
        recent.append(hit)

        if sum(recent) >= args.needed and not alert_on:
            alert_on = True
            best = max(result.boxes.conf).item() if len(result.boxes) else 0
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            snapshot = f"alert_{stamp}.jpg"
            cv2.imwrite(snapshot, result.plot())
            print(f"[{stamp}] ALERT: {set(names)} (conf {best:.2f}) -> {snapshot}")
            # TODO: send this event to the Django backend (inference API)
        elif sum(recent) == 0:
            alert_on = False

        cv2.imshow("Fire detection (press q to quit)", result.plot())
        if cv2.waitKey(1) & 0xFF == ord("q"):
            break

    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
