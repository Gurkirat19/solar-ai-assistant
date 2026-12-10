"""Grad-CAM saliency for the MobileNetV2 classifier.

Hooks the last convolutional block, weights its feature maps by the
gradient of the predicted class score, and renders a heatmap overlay.
Implemented directly (no extra dependency) so the mechanism is visible
and testable.
"""

from __future__ import annotations

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image


class GradCAM:
    def __init__(self, model: torch.nn.Module):
        self.model = model
        self.activations: torch.Tensor | None = None
        self.gradients: torch.Tensor | None = None
        target = model.features[-1]  # final 1280-channel conv block
        self._handles = [
            target.register_forward_hook(self._save_activation),
            target.register_full_backward_hook(self._save_gradient),
        ]

    def _save_activation(self, _module, _inputs, output):
        self.activations = output.detach()

    def _save_gradient(self, _module, _grad_input, grad_output):
        self.gradients = grad_output[0].detach()

    def close(self) -> None:
        for handle in self._handles:
            handle.remove()

    def __call__(self, input_tensor: torch.Tensor, class_idx: int | None = None) -> tuple[np.ndarray, torch.Tensor]:
        """Return (heatmap in [0,1] at input resolution, class logits)."""
        self.model.zero_grad(set_to_none=True)
        logits = self.model(input_tensor)
        if class_idx is None:
            class_idx = int(logits.argmax(dim=1).item())
        logits[0, class_idx].backward()

        weights = self.gradients.mean(dim=(2, 3), keepdim=True)  # global-average pooled grads
        cam = F.relu((weights * self.activations).sum(dim=1, keepdim=True))
        cam = F.interpolate(cam, size=input_tensor.shape[2:], mode="bilinear", align_corners=False)
        cam = cam[0, 0].cpu().numpy()
        cam = (cam - cam.min()) / (cam.max() - cam.min() + 1e-8)
        return cam, logits.detach()


def _jet_colormap(values: np.ndarray) -> np.ndarray:
    """Small jet-like colormap (blue -> cyan -> yellow -> red), values in [0,1]."""
    stops = np.array(
        [[0, 0, 143], [0, 0, 255], [0, 255, 255], [255, 255, 0], [255, 0, 0], [128, 0, 0]],
        dtype=np.float32,
    )
    pos = np.clip(values, 0, 1) * (len(stops) - 1)
    lo = np.floor(pos).astype(int)
    hi = np.minimum(lo + 1, len(stops) - 1)
    frac = (pos - lo)[..., None]
    return stops[lo] * (1 - frac) + stops[hi] * frac


def overlay_heatmap(image: Image.Image, heatmap: np.ndarray, alpha: float = 0.45) -> Image.Image:
    """Blend the heatmap over the original image."""
    base = np.asarray(image.convert("RGB").resize((heatmap.shape[1], heatmap.shape[0]))).astype(np.float32)
    coloured = _jet_colormap(heatmap)
    blended = base * (1 - alpha) + coloured * alpha
    return Image.fromarray(np.clip(blended, 0, 255).astype(np.uint8))
