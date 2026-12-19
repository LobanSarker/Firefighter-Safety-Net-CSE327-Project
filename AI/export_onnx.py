"""Export the trained model to ONNX, the format the website runs with OpenCV.

The website (Web/dashboards/devices/fire_ai.py) checks the ESP32-CAM's pictures for
fire and smoke with weights/best.onnx, so the server needs OpenCV but not PyTorch.
Run this again after retraining (inside the activated venv):

    python export_onnx.py        # weights/best.pt -> weights/best.onnx
"""
from ultralytics import YOLO

# Must match IMAGE_SIZE in Web/dashboards/devices/fire_ai.py. The model was trained at
# 640; the website runs it at 480, which is about twice as fast on the free server.
IMAGE_SIZE = 480

YOLO("weights/best.pt").export(format="onnx", imgsz=IMAGE_SIZE, opset=12, simplify=True, dynamic=False)
