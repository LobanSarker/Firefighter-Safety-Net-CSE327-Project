"""Train the YOLOv8 fire and smoke detector on D-Fire.

Usage (inside the activated venv):
    python train.py
"""
from ultralytics import YOLO

DATA = "C:/fire-ai/D-fire/data.yaml"  # change if your dataset is somewhere else

if __name__ == "__main__":  # required on Windows when workers > 0
    model = YOLO("yolov8s.pt")
    model.train(
        data=DATA,
        epochs=100,
        imgsz=640,
        batch=16,
        workers=2,      # 8 workers caused "paging file too small" on Windows
        patience=20,    # stop early if no improvement for 20 epochs
        name="fire_v1",
    )
