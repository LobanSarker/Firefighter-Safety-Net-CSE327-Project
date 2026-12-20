"""Shared pieces of the ResNet18 fire classifier: the model, the 5 views the website
checks, and the "make it look like an ESP32-CAM picture" effects used in training.

The website (Web/dashboards/devices/fire_ai.py) must cut views exactly like VIEWS below
and feed RGB 0..1 pictures of VIEW_SIZE x VIEW_SIZE; the model does the rest.
"""
import random

import cv2
import numpy as np
import torch
from torch import nn
from torchvision import models

CLASS_NAMES = ("smoke", "fire")   # output order, the same as the YOLO model's
VIEW_SIZE = 224                   # ResNet's usual input size
FRAME_SIZE = (640, 480)           # what the ESP32-CAM sends (width, height)

# The 5 views the website checks, as fractions (x1, y1, x2, y2) of the picture: the whole
# picture, then 4 overlapping quarters. A small flame is 4x bigger in its quarter.
VIEWS = (
    (0.0, 0.0, 1.0, 1.0),
    (0.0, 0.0, 0.6, 0.6), (0.4, 0.0, 1.0, 0.6),
    (0.0, 0.4, 0.6, 1.0), (0.4, 0.4, 1.0, 1.0),
)

IMAGENET_MEAN = (0.485, 0.456, 0.406)
IMAGENET_STD = (0.229, 0.224, 0.225)


# ---------------------------------------------------------------- the model


class FireResNet(nn.Module):
    """ResNet18 with 2 outputs (smoke, fire). Takes RGB pictures scaled 0..1 and does the
    ImageNet normalization itself, so the website only has to divide by 255."""

    def __init__(self, pretrained=True):
        super().__init__()
        weights = models.ResNet18_Weights.IMAGENET1K_V1 if pretrained else None
        self.net = models.resnet18(weights=weights)
        self.net.fc = nn.Linear(self.net.fc.in_features, len(CLASS_NAMES))
        self.register_buffer("mean", torch.tensor(IMAGENET_MEAN).view(1, 3, 1, 1))
        self.register_buffer("std", torch.tensor(IMAGENET_STD).view(1, 3, 1, 1))

    def forward(self, x):
        return self.net((x - self.mean) / self.std)  # logits; apply sigmoid for probabilities


# ---------------------------------------------------------------- views and labels


def cut_view(frame, view):
    """Cut one view (fractions x1, y1, x2, y2) out of a picture and resize it to VIEW_SIZE."""
    h, w = frame.shape[:2]
    x1, y1, x2, y2 = view
    piece = frame[round(y1 * h):round(y2 * h), round(x1 * w):round(x2 * w)]
    return cv2.resize(piece, (VIEW_SIZE, VIEW_SIZE), interpolation=cv2.INTER_AREA)


def view_labels(boxes, view):
    """(smoke, fire) for one view: 1 when a box of that class is mostly inside the view.

    A box counts when at least 40% of it is inside, or when the part inside fills at least
    15% of the view (a big fire cut off at the edge is still fire).
    """
    vx1, vy1, vx2, vy2 = view
    view_area = (vx2 - vx1) * (vy2 - vy1)
    labels = [0.0, 0.0]
    for cls, x1, y1, x2, y2 in boxes:
        box_area = max((x2 - x1) * (y2 - y1), 1e-6)
        inside = max(0.0, min(x2, vx2) - max(x1, vx1)) * max(0.0, min(y2, vy2) - max(y1, vy1))
        if inside / box_area >= 0.4 or inside / view_area >= 0.15:
            labels[int(cls)] = 1.0
    return labels


def to_tensor(view_bgr):
    """A BGR uint8 view -> RGB float tensor 0..1, shape (3, VIEW_SIZE, VIEW_SIZE)."""
    rgb = cv2.cvtColor(view_bgr, cv2.COLOR_BGR2RGB)
    return torch.from_numpy(rgb).permute(2, 0, 1).float().div(255.0)


# ---------------------------------------------------------------- ESP32-CAM look


def esp32_look(frame, rng=random):
    """Make a clean photo look like a cheap ESP32-CAM picture.

    Applied at 640x480, before the views are cut, the same order as on the real camera.
    Each effect is random, so the model sees every mix: dull or tinted colours, too bright
    (flames turn white), blur, sensor noise, low resolution and heavy JPEG compression.
    """
    img = frame.astype(np.float32)
    if rng.random() < 0.6:  # exposure: too dark or too bright (bright flames clip to white)
        img = img * rng.uniform(0.6, 1.9) + rng.uniform(-25, 35)
    if rng.random() < 0.5:  # cheap sensor colour cast (often green or purple)
        img = img * np.array([rng.uniform(0.85, 1.15) for _ in range(3)], np.float32)
    if rng.random() < 0.4:  # washed-out colours
        grey = img.mean(axis=2, keepdims=True)
        img = img + (grey - img) * rng.uniform(0.1, 0.5)
    if rng.random() < 0.5:  # sensor noise
        img = img + np.random.default_rng(rng.randrange(1 << 30)).normal(0, rng.uniform(2, 12), img.shape)
    img = np.clip(img, 0, 255).astype(np.uint8)
    if rng.random() < 0.4:  # blur (cheap lens, focus, movement)
        k = rng.choice((3, 5))
        img = cv2.GaussianBlur(img, (k, k), 0)
    if rng.random() < 0.35:  # lower real resolution, scaled back up
        s = rng.uniform(0.35, 0.8)
        small = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
        img = cv2.resize(small, (img.shape[1], img.shape[0]), interpolation=cv2.INTER_LINEAR)
    if rng.random() < 0.9:  # heavy JPEG compression (the camera uses quality 12 of 63)
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, rng.randint(8, 45)])
        if ok:
            img = cv2.imdecode(buf, cv2.IMREAD_COLOR)
    return img


def as_camera_frame(picture):
    """Squash any picture to the camera's 640x480, as the website receives it."""
    return cv2.resize(picture, FRAME_SIZE, interpolation=cv2.INTER_AREA)
