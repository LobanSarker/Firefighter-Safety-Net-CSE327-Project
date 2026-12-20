"""Compare the ResNet18 fire classifier with the old YOLO model on the same pictures.

Two test sets:
  dfire   D-Fire's test split (4,306 pictures), each made to look like an ESP32-CAM
          picture with a fixed random seed, so both models see exactly the same picture
  esp32   our own camera clips whose folder name starts with "test_" (never trained on)

For each model and class it prints, at several thresholds, the share of pictures with
fire that were found and the share of pictures without fire that were wrongly flagged,
and suggests the website's two thresholds for the ResNet:
  min      a picture "sees fire" (the 3-of-5 rule): at most 5% false alarms per picture
  instant  alert at once from one picture: at most 1% false alarms per picture

Usage:
    python evaluate.py <data folder> <resnet best.pt> [<yolo best.pt>]
"""
import json
import random
import sys
from pathlib import Path

import cv2
import numpy as np
import torch
from torch.utils.data import DataLoader

sys.path.insert(0, str(Path(__file__).parent))
from common import as_camera_frame, esp32_look  # noqa: E402
from common import FireResNet  # noqa: E402
from train import FiveViews, auc, read_index, score_pictures  # noqa: E402

THRESHOLDS = (0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9)


def yolo_scores(weights, data_dir, rows):
    """The YOLO model's best smoke and fire confidence per picture, at the website's 480 px."""
    from ultralytics import YOLO

    model = YOLO(weights)
    scores = []
    for i, row in enumerate(rows):
        frame = as_camera_frame(cv2.imread(str(Path(data_dir) / row["path"])))
        if row["source"] == "dfire":
            frame = esp32_look(frame, random.Random(i))  # the same look FiveViews gives it
        result = model.predict(frame, imgsz=480, conf=0.01, verbose=False)[0]
        best = [0.0, 0.0]
        for cls, conf in zip(result.boxes.cls.tolist(), result.boxes.conf.tolist()):
            best[int(cls)] = max(best[int(cls)], conf)
        scores.append(best)
    return np.array(scores)


def labels_of(rows):
    out = []
    for row in rows:
        if row["boxes"]:
            classes = {int(b[0]) for b in json.loads(row["boxes"])}
            out.append([float(0 in classes), float(1 in classes)])
        else:
            out.append([float(row["smoke"] or 0), float(row["fire"] or 0)])
    return np.array(out)


def table(name, scores, labels):
    print(f"\n{name}")
    for c, cls in enumerate(("smoke", "fire")):
        s, y = scores[:, c], labels[:, c]
        pos, neg = (y == 1).sum(), (y == 0).sum()
        print(f"  {cls}: AUC {auc(s, y):.3f}  ({pos} with, {neg} without)")
        for t in THRESHOLDS:
            found = ((s >= t) & (y == 1)).sum() / max(pos, 1)
            false = ((s >= t) & (y == 0)).sum() / max(neg, 1)
            print(f"    >= {t:.1f}: found {found:6.1%}   false alarms {false:6.1%}")


def suggest(scores, labels):
    """The lowest fire threshold with at most 5% / 1% false alarms on pictures without fire."""
    s, y = scores[:, 1], labels[:, 1]
    neg = s[y == 0]
    out = {}
    for key, rate in (("min", 0.05), ("instant", 0.01)):
        t = float(np.quantile(neg, 1 - rate)) if len(neg) else 0.5
        out[key] = round(min(max(t, 0.3), 0.95), 2)
        out[key + "_found"] = round(float((s[y == 1] >= out[key]).mean()) if (y == 1).any() else float("nan"), 3)
    return out


def main():
    data_dir, resnet_path = sys.argv[1], sys.argv[2]
    yolo_path = sys.argv[3] if len(sys.argv) > 3 else None
    model = FireResNet(pretrained=False).cuda()
    model.load_state_dict(torch.load(resnet_path, map_location="cuda")["model"])

    sets = {
        "dfire": [r for r in read_index(data_dir, "test") if r["source"] == "dfire"],
        "esp32": [r for r in read_index(data_dir, "test") if r["source"].startswith("esp32")],
    }
    for set_name, rows in sets.items():
        if not rows:
            print(f"\n[{set_name}] no pictures yet")
            continue
        labels = labels_of(rows)
        loader = DataLoader(FiveViews(data_dir, rows), batch_size=32, num_workers=8)
        resnet, _ = score_pictures(model, loader, "cuda")
        table(f"[{set_name}] ResNet18, 5 views", resnet, labels)
        print("  suggested website thresholds:", suggest(resnet, labels))
        if yolo_path:
            table(f"[{set_name}] YOLO (old model), 480 px", yolo_scores(yolo_path, data_dir, rows), labels)


if __name__ == "__main__":
    main()
