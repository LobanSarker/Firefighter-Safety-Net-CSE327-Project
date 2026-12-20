"""Train the ResNet18 fire classifier on D-Fire plus our own ESP32-CAM clips.

Each training sample is one view of one picture: the whole picture (40% of the time) or
a random piece of 45-75% of its width and height. Before the view is cut, the picture is
made to look like an ESP32-CAM picture (common.esp32_look). The view's label comes from
the D-Fire boxes inside it, so the model learns to judge the website's 5 views.

Validation scores each picture the way the website does: the highest score of its 5
views. The best epoch (by fire + smoke AUC) is saved to <data>/runs/<name>/best.pt.

Usage:
    python train.py <data folder made by prepare_data.py> [--epochs 15] [--name v1]
"""
import argparse
import csv
import json
import math
import random
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import torch
from torch.utils.data import DataLoader, Dataset, WeightedRandomSampler

sys.path.insert(0, str(Path(__file__).parent))
from common import VIEWS, FireResNet, as_camera_frame, cut_view, esp32_look, to_tensor, view_labels  # noqa: E402

ESP32_WEIGHT = 8.0  # our own camera's pictures are few, so each is drawn more often


def read_index(data_dir, split):
    with open(Path(data_dir) / "index.csv", newline="") as f:
        return [r for r in csv.DictReader(f) if r["split"] == split]


class TrainViews(Dataset):
    """Random views of training pictures, made to look like ESP32-CAM pictures."""

    def __init__(self, data_dir, rows):
        self.data_dir, self.rows = Path(data_dir), rows

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, i):
        row = self.rows[i]
        frame = as_camera_frame(cv2.imread(str(self.data_dir / row["path"])))
        frame = esp32_look(frame)
        boxes = json.loads(row["boxes"]) if row["boxes"] else None
        if random.random() < 0.5:  # mirror left-right
            frame = frame[:, ::-1].copy()
            if boxes:
                boxes = [[c, 1 - x2, y1, 1 - x1, y2] for c, x1, y1, x2, y2 in boxes]

        whole_label = None if boxes is not None else [float(row["smoke"] or 0), float(row["fire"] or 0)]
        # A clip labelled fire has no boxes, so we don't know where the flame is: use the
        # whole picture only. Pictures without fire or smoke can be cut anywhere.
        only_whole = whole_label is not None and any(whole_label)
        if only_whole or random.random() < 0.4:
            view = VIEWS[0]
        else:
            w, h = random.uniform(0.45, 0.75), random.uniform(0.45, 0.75)
            x, y = random.uniform(0, 1 - w), random.uniform(0, 1 - h)
            view = (x, y, x + w, y + h)
        labels = whole_label if whole_label is not None else view_labels(boxes or [], view)
        return to_tensor(cut_view(frame, view)), torch.tensor(labels)


class FiveViews(Dataset):
    """For checking: the website's 5 views of each picture, with a fixed ESP32 look per
    picture (seeded), and the picture's own (smoke, fire) label."""

    def __init__(self, data_dir, rows, esp32=True):
        self.data_dir, self.rows, self.esp32 = Path(data_dir), rows, esp32

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, i):
        row = self.rows[i]
        frame = as_camera_frame(cv2.imread(str(self.data_dir / row["path"])))
        if self.esp32 and row["source"] == "dfire":  # our own clips already look like it
            frame = esp32_look(frame, random.Random(i))
        if row["boxes"]:
            classes = {int(b[0]) for b in json.loads(row["boxes"])}
            label = [float(0 in classes), float(1 in classes)]
        else:
            label = [float(row["smoke"] or 0), float(row["fire"] or 0)]
        views = torch.stack([to_tensor(cut_view(frame, v)) for v in VIEWS])
        return views, torch.tensor(label)


def auc(scores, labels):
    """Area under the ROC curve: the chance a random positive scores above a random negative."""
    scores, labels = np.asarray(scores), np.asarray(labels)
    pos, neg = scores[labels == 1], scores[labels == 0]
    if not len(pos) or not len(neg):
        return float("nan")
    order = np.argsort(np.concatenate([pos, neg]))
    ranks = np.empty(len(order))
    ranks[order] = np.arange(1, len(order) + 1)
    return float((ranks[:len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


@torch.no_grad()
def score_pictures(model, loader, device):
    """Each picture's score per class = the highest of its 5 views (as on the website)."""
    model.eval()
    all_scores, all_labels = [], []
    for views, labels in loader:
        b = views.shape[0]
        with torch.autocast("cuda", dtype=torch.bfloat16):
            logits = model(views.view(-1, *views.shape[2:]).to(device, non_blocking=True))
        probs = torch.sigmoid(logits.float()).view(b, len(VIEWS), -1).amax(dim=1)
        all_scores.append(probs.cpu())
        all_labels.append(labels)
    return torch.cat(all_scores).numpy(), torch.cat(all_labels).numpy()


def report(scores, labels, threshold=0.5):
    """Per class: AUC, and at the threshold the share of positives found and of negatives
    wrongly flagged."""
    out = {}
    for c, name in enumerate(("smoke", "fire")):
        s, y = scores[:, c], labels[:, c]
        found = float(((s >= threshold) & (y == 1)).sum() / max((y == 1).sum(), 1))
        false = float(((s >= threshold) & (y == 0)).sum() / max((y == 0).sum(), 1))
        out[name] = {"auc": round(auc(s, y), 4), "found": round(found, 3), "false_alarm": round(false, 3)}
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("data")
    parser.add_argument("--epochs", type=int, default=15)
    parser.add_argument("--batch", type=int, default=96)
    parser.add_argument("--lr", type=float, default=5e-4)
    parser.add_argument("--workers", type=int, default=10)
    parser.add_argument("--name", default="v1")
    parser.add_argument("--start", default="", help="continue from this best.pt")
    args = parser.parse_args()

    device = "cuda"
    torch.backends.cudnn.benchmark = True
    run_dir = Path(args.data) / "runs" / args.name
    run_dir.mkdir(parents=True, exist_ok=True)

    train_rows = read_index(args.data, "train")
    weights = [ESP32_WEIGHT if r["source"].startswith("esp32") else 1.0 for r in train_rows]
    sampler = WeightedRandomSampler(weights, num_samples=len(train_rows), replacement=True)
    train_loader = DataLoader(TrainViews(args.data, train_rows), batch_size=args.batch, sampler=sampler,
                              num_workers=args.workers, pin_memory=True, persistent_workers=True, drop_last=True)
    val_loader = DataLoader(FiveViews(args.data, read_index(args.data, "val")), batch_size=32,
                            num_workers=args.workers, pin_memory=True, persistent_workers=True)
    print(f"training pictures: {len(train_rows)} ({sum(r['source'].startswith('esp32') for r in train_rows)} from our camera)")

    model = FireResNet(pretrained=not args.start).to(device).to(memory_format=torch.channels_last)
    if args.start:
        model.load_state_dict(torch.load(args.start, map_location=device)["model"])
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=1e-4)
    steps = args.epochs * len(train_loader)
    warmup = len(train_loader)  # one epoch of slowly rising learning rate
    scheduler = torch.optim.lr_scheduler.LambdaLR(
        optimizer, lambda s: min(1.0, (s + 1) / warmup) * 0.5 * (1 + math.cos(math.pi * min(s / steps, 1.0))))
    loss_fn = torch.nn.BCEWithLogitsLoss()

    best, history = -1.0, []
    for epoch in range(1, args.epochs + 1):
        model.train()
        started, total, n = time.time(), 0.0, 0
        for views, labels in train_loader:
            views = views.to(device, non_blocking=True).to(memory_format=torch.channels_last)
            labels = labels.to(device, non_blocking=True)
            with torch.autocast("cuda", dtype=torch.bfloat16):
                loss = loss_fn(model(views).float(), labels)
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            optimizer.step()
            scheduler.step()
            total, n = total + loss.item(), n + 1

        scores, labels = score_pictures(model, val_loader, device)
        result = report(scores, labels)
        quality = result["fire"]["auc"] + result["smoke"]["auc"]
        history.append({"epoch": epoch, "loss": round(total / n, 4), **result})
        print(f"epoch {epoch}/{args.epochs}  loss {total / n:.4f}  {time.time() - started:.0f}s  "
              f"fire {result['fire']}  smoke {result['smoke']}", flush=True)
        if quality > best:
            best = quality
            torch.save({"model": model.state_dict(), "epoch": epoch, "val": result}, run_dir / "best.pt")
        (run_dir / "history.json").write_text(json.dumps(history, indent=1))
    print(f"best fire+smoke AUC {best:.4f}; saved {run_dir / 'best.pt'}")


if __name__ == "__main__":  # required on Windows when workers > 0
    main()
