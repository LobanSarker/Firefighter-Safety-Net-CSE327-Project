# Firefighter Safety Net — AI fire and smoke detection

AI component of **Firefighter Safety Net** (CSE327, Section 3, Group 3).
A YOLOv8 model that detects **fire** and **smoke** in camera frames, with a
3-of-5-frame temporal check before raising an alert.

Owner: Ahnaf Tahmidur Rahman (AI and video lead)

## Results

Model: YOLOv8s (11.1M parameters), 640 px, trained on an RTX 3070 in 2.7 hours.
Training stopped early at epoch 81; best model from epoch 61.
Validation set: 3,099 images.

| Class | Precision | Recall | mAP50 | mAP50-95 |
|-------|-----------|--------|-------|----------|
| all   | 0.782 | 0.729 | 0.788 | 0.464 |
| smoke | 0.824 | 0.796 | 0.838 | 0.523 |
| fire  | 0.739 | 0.663 | 0.738 | 0.405 |

Inference speed: 1.4 ms per image (about 2 ms including pre/post-processing) on the RTX 3070.

Graphs and sample predictions are in [`results/`](results/):
- `results.png`: loss and mAP over epochs
- `confusion_matrix.png`: where fire, smoke and background get mixed up
- `val_batch0_pred.jpg`: predictions on validation images

## Repository layout

```
weights/best.pt   trained model (use this for inference)
weights/best.onnx the same model for OpenCV (used by the website)
results/          training graphs and sample predictions
data.yaml         dataset config (classes: 0 = smoke, 1 = fire)
train.py          training script
detect.py         run detection on webcam / video / IP camera, with alerting
export_onnx.py    weights/best.pt -> weights/best.onnx, the copy the website runs
```

## Setup (Windows)

```
py -3.11 -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

For GPU training, install the CUDA build of PyTorch from pytorch.org.

## Run detection

```
python detect.py                         # webcam
python detect.py --source path\to\video.mp4
python detect.py --source rtsp://camera-ip/stream
```

## Two models

The website can use one of two models; the `FIRE_AI_KIND` setting picks which:

- `resnet` (the default): a ResNet18 classifier, `weights/fire_resnet18.onnx`. It says
  whether a picture shows fire or smoke, and copes better with the ESP32-CAM's
  low-quality pictures. It looks at the whole picture and at 4 overlapping quarters
  (a small flame is 4 times bigger in a quarter). Its training scripts are in `resnet/`
  (see below).
- `yolo`: the YOLOv8 detector described below, `weights/best.onnx`. It also finds a box
  around each flame. Set `FIRE_AI_KIND=yolo` (on Render: in the Environment tab) to
  switch back to it; no code change is needed.

## On the website (ESP32-CAM pictures)

With `FIRE_AI_KIND=yolo`, the website runs this model on the pictures the ESP32-CAM uploads
(`Web/dashboards/devices/fire_ai.py`). It uses `weights/best.onnx`, the same model in ONNX
format, exported at 480 px (twice as fast as 640, and it finds a flame as well), so the
server needs only OpenCV, not PyTorch. On one CPU core a check takes about 0.13 s.
Clear fire (50% or more in one check) opens an alert for the duty operator at once;
weaker fire and all smoke keep the 3-of-5-frame rule.

After retraining, export the new weights again and commit `weights/best.onnx`:

```
python export_onnx.py
```

## Retrain

1. Download the D-Fire dataset (Kaggle "ready to use" version, with train/val/test splits).
2. Extract it to `C:\fire-ai\D-fire` and update `path:` in `data.yaml` if needed.
3. `python train.py`

## Dataset credit

Pedro Vinícius Almeida Borges de Venâncio, Adriano Chaves Lisboa, Adriano Vilela Barbosa:
"An automatic fire detection system based on deep convolutional neural networks for
low-power, resource-constrained devices." *Neural Computing and Applications*, 2022.
Dataset: https://github.com/gaiasd/DFireDataset

## ResNet18 classifier (`resnet/`)

Trained on D-Fire with every picture made to look like an ESP32-CAM picture (640x480,
heavy JPEG compression, blur, noise, tinted or washed-out colours, overexposed flames),
in random views of 45-75% of the picture so it learns the website's 4 quarters too.

Results on pictures it never trained on (fire found / false alarms, per picture):

| Test pictures | Old YOLO (480 px, 0.5) | ResNet18 (5 views, 0.4) |
|---|---|---|
| Our ESP32-CAM: 27 fire, 47 no-fire pictures (lighter, match) | 11% / 0% | 93% / 0% |
| D-Fire test, 4,306 pictures made to look like ESP32-CAM ones | 71% / 0.3% | 97% / 3.2% |

Smoke is less certain (ceiling-light glare can look like smoke), so the website only
counts smoke from 0.9. The thresholds are in `THRESHOLDS` in
`Web/dashboards/devices/fire_ai.py`.

A second run that also trained on our own camera's clips (`train.py --start`) found every
fire picture but called an empty wall "fire": every wall picture it trained on had a
flame in it, so it learned the wall instead of the flame. Our own clips must show the
same places with and without fire before they help. The website uses the first run.

To retrain (PyTorch with CUDA, plus `pip install ultralytics pyarrow`):

```
python resnet/prepare_data.py <folder with D-Fire .parquet files> <data folder>
python resnet/train.py <data folder> --epochs 15 --name v1
python resnet/evaluate.py <data folder> <data folder>/runs/v1/best.pt weights/best.pt
python resnet/export_onnx.py <data folder>/runs/v1/best.pt
```

D-Fire as Parquet: https://huggingface.co/datasets/badsaarow/d-fire . Our own clips go
in `<data folder>/esp32/<fire|smoke|nofire>/<clip>/*.jpg`; clips named `test_...` are
only used for testing.

The website shows only the AI's result as a badge on the camera picture (for example
"AI: fire 87%"); it draws no box around the fire, whichever model is used.
