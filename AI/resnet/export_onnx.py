"""Export a trained ResNet18 fire classifier to ONNX for the website.

The website reads it with OpenCV (cv2.dnn), so it needs no PyTorch. The ONNX model:
  input  "images": float32 [5, 3, 224, 224], RGB, values 0..1 (the 5 views, common.VIEWS)
  output "scores": float32 [5, 2], probabilities 0..1 for (smoke, fire) per view
The ImageNet normalization and the sigmoid are inside the model.

After exporting, this script checks that OpenCV gives the same scores as PyTorch.

Usage:
    python export_onnx.py <best.pt> [<output .onnx>]
    (default output: AI/weights/fire_resnet18.onnx)
"""
import sys
from pathlib import Path

import cv2
import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).parent))
from common import VIEW_SIZE, VIEWS, FireResNet  # noqa: E402

DEFAULT_OUT = Path(__file__).resolve().parent.parent / "weights" / "fire_resnet18.onnx"


class WithSigmoid(torch.nn.Module):
    def __init__(self, model):
        super().__init__()
        self.model = model

    def forward(self, x):
        return torch.sigmoid(self.model(x))


def main():
    checkpoint, out = Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv) > 2 else DEFAULT_OUT
    model = FireResNet(pretrained=False)
    model.load_state_dict(torch.load(checkpoint, map_location="cpu")["model"])
    model = WithSigmoid(model).eval()

    example = torch.rand(len(VIEWS), 3, VIEW_SIZE, VIEW_SIZE)
    torch.onnx.export(model, (example,), str(out), input_names=["images"], output_names=["scores"],
                      opset_version=17, dynamo=False)
    print(f"saved {out} ({out.stat().st_size / 1e6:.1f} MB)")

    # The same input through PyTorch and through OpenCV must give the same scores.
    with torch.no_grad():
        expected = model(example).numpy()
    net = cv2.dnn.readNetFromONNX(str(out))
    net.setInput(example.numpy())
    got = net.forward()
    print("largest difference PyTorch vs OpenCV:", float(np.abs(expected - got).max()))


if __name__ == "__main__":
    main()
