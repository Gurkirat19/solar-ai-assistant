"""Clean inference API for the Solar AI Assistant FastAPI service.

Usage from the service (with ``solar-ai-assistant/`` on ``sys.path``)::

    from ml import load_model, predict

    load_model()                       # once, at service startup
    result = predict(image_bytes)      # per request
    # {"label": "crack", "confidence": 0.93,
    #  "class_probs": {"clean": ..., "crack": ..., ...},
    #  "saliency_png_base64": "...", "latency_ms": 41.2, ...}

``predict`` is thread-safe: a lock serialises the forward/backward pass
because Grad-CAM hooks hold per-call state on the shared model.
"""

from __future__ import annotations

import base64
import io
import os
import threading
import time
from pathlib import Path

import torch
from PIL import Image, UnidentifiedImageError

from .data import CLASSES, IMAGE_SIZE
from .gradcam import GradCAM, overlay_heatmap
from .model import eval_transforms, load_checkpoint

DEFAULT_MODEL_PATH = Path(__file__).parent / "artifacts" / "model.pt"
MAX_IMAGE_BYTES = int(os.environ.get("SOLAR_ML_MAX_IMAGE_MB", "10")) * 1024 * 1024


class ModelNotLoadedError(RuntimeError):
    """Raised when predict() is called before weights are available."""


class InvalidImageError(ValueError):
    """Raised when the uploaded bytes are not a decodable image."""


class DefectInspector:
    """Holds the loaded model and serves predictions."""

    def __init__(self, model_path: str | Path | None = None, device: str = "cpu"):
        self.model_path = Path(
            model_path or os.environ.get("SOLAR_ML_MODEL_PATH") or DEFAULT_MODEL_PATH
        )
        self.device = device
        self.model: torch.nn.Module | None = None
        self.checkpoint: dict = {}
        self._gradcam: GradCAM | None = None
        self._lock = threading.Lock()
        self._transform = eval_transforms()

    @property
    def loaded(self) -> bool:
        return self.model is not None

    def load(self) -> dict:
        """Load weights from disk. Idempotent; returns model info."""
        if self.loaded:
            return self.info()
        if not self.model_path.exists():
            raise ModelNotLoadedError(
                f"model weights not found at {self.model_path}; "
                "train first with: python -m ml.train  (from solar-ai-assistant/)"
            )
        self.model, self.checkpoint = load_checkpoint(str(self.model_path), self.device)
        self._gradcam = GradCAM(self.model)
        return self.info()

    def info(self) -> dict:
        return {
            "loaded": self.loaded,
            "model_path": str(self.model_path),
            "classes": self.checkpoint.get("classes", CLASSES),
            "image_size": self.checkpoint.get("image_size", IMAGE_SIZE),
            "device": self.device,
            **({"model_info": self.checkpoint.get("model_info", {})} if self.loaded else {}),
        }

    def predict(self, image_bytes: bytes, explain: bool = True) -> dict:
        """Classify one image.

        Returns label, confidence, per-class probabilities and, when
        ``explain`` is true, a Grad-CAM overlay as base64 PNG.
        """
        if not image_bytes:
            raise InvalidImageError("empty upload")
        if len(image_bytes) > MAX_IMAGE_BYTES:
            raise InvalidImageError(f"image exceeds {MAX_IMAGE_BYTES // (1024 * 1024)} MB limit")
        try:
            image = Image.open(io.BytesIO(image_bytes))
            image.load()
            image = image.convert("RGB")
        except (UnidentifiedImageError, OSError) as exc:
            raise InvalidImageError("could not decode image; send a JPEG or PNG") from exc

        if not self.loaded:
            self.load()  # lazy load so predict() works standalone

        tensor = self._transform(image).unsqueeze(0).to(self.device)
        started = time.perf_counter()
        with self._lock:
            if explain:
                # Grad-CAM needs gradients; do not wrap in no_grad.
                heatmap, logits = self._gradcam(tensor)
            else:
                with torch.no_grad():
                    logits = self.model(tensor)
                heatmap = None
        latency_ms = (time.perf_counter() - started) * 1000

        probs = torch.softmax(logits[0], dim=0).cpu().tolist()
        class_probs = {label: round(float(p), 6) for label, p in zip(CLASSES, probs)}
        label = max(class_probs, key=class_probs.get)

        saliency_b64 = None
        if explain and heatmap is not None:
            overlay = overlay_heatmap(image.resize((IMAGE_SIZE, IMAGE_SIZE)), heatmap)
            buffer = io.BytesIO()
            overlay.save(buffer, format="PNG")
            saliency_b64 = base64.b64encode(buffer.getvalue()).decode("ascii")

        return {
            "label": label,
            "confidence": class_probs[label],
            "class_probs": class_probs,
            "saliency_png_base64": saliency_b64,
            "latency_ms": round(latency_ms, 2),
            "model": "mobilenet_v2 (transfer learning, synthetic-data trained)",
            "disclaimer": "Trained on synthetic rendered panel defects; not validated on real panel imagery.",
        }


# Module-level singleton used by the FastAPI service.
_inspector = DefectInspector()


def load_model(model_path: str | Path | None = None) -> dict:
    """Load (once) and return model info. Call at service startup."""
    global _inspector
    if model_path is not None and Path(model_path) != _inspector.model_path:
        _inspector = DefectInspector(model_path)
    return _inspector.load()


def predict(image_bytes: bytes, explain: bool = True) -> dict:
    """Standalone prediction: ``predict(image_bytes) -> dict`` (see module docstring)."""
    return _inspector.predict(image_bytes, explain=explain)


def model_info() -> dict:
    return _inspector.info()
