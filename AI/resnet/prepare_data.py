"""Turn the D-Fire dataset (and our own ESP32-CAM clips) into training pictures for the
ResNet18 fire classifier.

D-Fire comes as Parquet files from Hugging Face (badsaarow/d-fire). Each row has a JPEG
and its YOLO boxes ("class cx cy w h" per line; class 0 = smoke, 1 = fire). This script:

1. shrinks every picture so its longer side is at most 640 px (the size the ESP32-CAM
   sends) and saves it as a JPEG,
2. writes index.csv with one row per picture: path, split, and its boxes as corner
   fractions. train.py uses the boxes to label each crop it cuts ("is there fire in
   this piece?"), so the model learns the same 5 views the website checks.

Our own camera clips go in  <out>/esp32/<fire|smoke|nofire>/<clip name>/*.jpg . They have
no boxes, only a label for the whole clip. Clips whose name starts with "test_" are kept
for testing only and are never trained on.

Usage:
    python prepare_data.py <folder with the .parquet files> <output folder>
"""
import csv
import hashlib
import io
import json
import sys
from multiprocessing import Pool
from pathlib import Path

import pyarrow.parquet as pq
from PIL import Image

MAX_SIDE = 640          # the ESP32-CAM sends 640x480 pictures
VAL_PERCENT = 10        # share of D-Fire's train split kept for validation
ESP32_LABELS = {"fire": (0, 1), "smoke": (1, 0), "nofire": (0, 0)}  # (smoke, fire)


def parse_boxes(label_text):
    """YOLO lines "class cx cy w h" -> [[class, x1, y1, x2, y2], ...] as fractions."""
    boxes = []
    for line in (label_text or "").splitlines():
        parts = line.split()
        if len(parts) != 5:
            continue
        cls, cx, cy, w, h = int(parts[0]), *map(float, parts[1:])
        boxes.append([cls, round(cx - w / 2, 4), round(cy - h / 2, 4), round(cx + w / 2, 4), round(cy + h / 2, 4)])
    return boxes


def split_for(filename, parquet_split):
    """D-Fire's test split stays test; its train split is cut into train/val by a stable hash."""
    if parquet_split == "test":
        return "test"
    bucket = int(hashlib.md5(filename.encode()).hexdigest(), 16) % 100
    return "val" if bucket < VAL_PERCENT else "train"


def save_picture(jpeg_bytes, path):
    """Shrink to MAX_SIDE and save. Returns False when the picture can't be read."""
    try:
        picture = Image.open(io.BytesIO(jpeg_bytes)).convert("RGB")
    except Exception:  # noqa: BLE001 - skip broken pictures
        return False
    picture.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
    path.parent.mkdir(parents=True, exist_ok=True)
    picture.save(path, "JPEG", quality=92)
    return True


def convert_parquet(job):
    """Convert one Parquet file. Returns its index rows."""
    parquet_path, out_dir = job
    parquet_split = "test" if Path(parquet_path).name.startswith("test") else "train"
    table = pq.read_table(parquet_path)
    rows = []
    for record in table.to_pylist():
        filename = record["filename"]
        split = split_for(filename, parquet_split)
        relative = Path("dfire") / split / filename
        if save_picture(record["image"]["bytes"], Path(out_dir) / relative):
            rows.append({
                "path": relative.as_posix(), "split": split, "source": "dfire",
                "boxes": json.dumps(parse_boxes(record["label"])), "smoke": "", "fire": "",
            })
    print(f"{Path(parquet_path).name}: {len(rows)} pictures", flush=True)
    return rows


def esp32_rows(out_dir):
    """Index our own camera clips (whole-picture labels, no boxes)."""
    rows = []
    for label, (smoke, fire) in ESP32_LABELS.items():
        for picture in sorted((Path(out_dir) / "esp32" / label).glob("*/*.jpg")):
            clip = picture.parent.name
            rows.append({
                "path": picture.relative_to(out_dir).as_posix(),
                "split": "test" if clip.startswith("test_") else "train",
                "source": f"esp32:{clip}", "boxes": "", "smoke": smoke, "fire": fire,
            })
    return rows


def main():
    parquet_dir, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
    out_dir.mkdir(parents=True, exist_ok=True)
    jobs = [(str(p), str(out_dir)) for p in sorted(parquet_dir.glob("*.parquet"))]
    rows = []
    if not (out_dir / "dfire").exists():  # D-Fire is converted once; re-runs only re-index clips
        with Pool(6) as pool:  # each worker holds one Parquet file (up to ~0.5 GB) in memory
            for part in pool.imap_unordered(convert_parquet, jobs):
                rows += part
        with open(out_dir / "dfire_index.csv", "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    else:
        with open(out_dir / "dfire_index.csv", newline="") as f:
            rows = list(csv.DictReader(f))
    rows += esp32_rows(out_dir)

    with open(out_dir / "index.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["path", "split", "source", "boxes", "smoke", "fire"])
        writer.writeheader()
        writer.writerows(rows)
    for split in ("train", "val", "test"):
        part = [r for r in rows if r["split"] == split]
        with_fire = sum(1 for r in part if (r["boxes"] and '[1,' in r["boxes"].replace(" ", "")) or str(r["fire"]) == "1")
        print(f"{split}: {len(part)} pictures, {with_fire} with fire")


if __name__ == "__main__":  # required on Windows for multiprocessing
    main()
