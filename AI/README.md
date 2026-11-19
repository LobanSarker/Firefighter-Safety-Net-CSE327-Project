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
results/          training graphs and sample predictions
data.yaml         dataset config (classes: 0 = smoke, 1 = fire)
train.py          training script
detect.py         run detection on webcam / video / IP camera, with alerting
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

## Retrain

1. Download the D-Fire dataset (Kaggle "ready to use" version, with train/val/test splits).
2. Extract it to `C:\fire-ai\D-fire` and update `path:` in `data.yaml` if needed.
3. `python train.py`

## Dataset credit

Pedro Vinícius Almeida Borges de Venâncio, Adriano Chaves Lisboa, Adriano Vilela Barbosa:
"An automatic fire detection system based on deep convolutional neural networks for
low-power, resource-constrained devices." *Neural Computing and Applications*, 2022.
Dataset: https://github.com/gaiasd/DFireDataset
