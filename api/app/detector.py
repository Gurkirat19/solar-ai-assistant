"""Defect-detector adapters.

Integration point with the sibling ``ml/`` package (PyTorch MobileNetV2 +
Grad-CAM): ``ml.predict(image_bytes) -> {label, confidence, class_probs,
saliency_png_base64, latency_ms, ...}`` with ``solar-ai-assistant/`` on sys.path.

Two implementations behind one protocol:

* ``MlDetector`` — the real model. Imported lazily so the api (and its
  tests) run without torch installed.
* ``StubDetector`` — a deterministic image-statistics heuristic used ONLY
  when the ml package or its trained weights are unavailable. It exists so
  the agent/UI can be demoed end-to-end; it is labelled ``stub-heuristic``
  in every response, health check and UI banner, and the confidence gate
  always routes stub verdicts to human review. It makes no accuracy claim.
"""

from __future__ import annotations

import io
import sys
import time
from pathlib import Path
from typing import Protocol

from .config import SOLAR_AI_ROOT

CLASSES = ["clean", "dust", "crack", "hotspot"]


class DetectorUnavailable(RuntimeError):
    pass


class Detector(Protocol):
    mode: str
    model_name: str
    detail: str

    def predict(self, image_path: str | Path) -> dict: ...


class MlDetector:
    mode = "pytorch-ml"

    def __init__(self) -> None:
        if str(SOLAR_AI_ROOT) not in sys.path:
            sys.path.insert(0, str(SOLAR_AI_ROOT))
        try:
            from ml import load_model, predict  # type: ignore
        except Exception as exc:  # torch missing, package absent, ...
            raise DetectorUnavailable(f"ml package not importable: {exc}") from exc
        self._predict = predict
        try:
            info = load_model()
        except Exception as exc:  # weights not trained yet, etc.
            raise DetectorUnavailable(f"ml weights not loadable: {exc}") from exc
        self.model_name = "mobilenet_v2 (ml/ package, synthetic-data trained)"
        self.detail = f"loaded from {info.get('model_path', 'ml/artifacts/model.pt')}"

    def predict(self, image_path: str | Path) -> dict:
        result = self._predict(Path(image_path).read_bytes(), explain=True)
        return {
            "label": result["label"],
            "confidence": float(result["confidence"]),
            "class_probs": {k: float(v) for k, v in result["class_probs"].items()},
            "saliency_png_base64": result.get("saliency_png_base64"),
            "latency_ms": float(result.get("latency_ms", 0.0)),
            "detector_mode": self.mode,
            "model": result.get("model", self.model_name),
            "disclaimer": result.get("disclaimer", ""),
        }


class StubDetector:
    """Deterministic heuristic placeholder — NOT a trained model.

    Scores simple statistics (dark-pixel ratio for dust/soiling, strong
    edge/line energy for cracks, small very-bright regions for hotspots) and turns
    them into pseudo-probabilities. Useful for exercising the agent graph,
    gate and review queue before weights exist; useless for QC decisions.
    """

    mode = "stub-heuristic"
    model_name = "stub-heuristic (no trained model loaded)"
    detail = "image-statistics heuristic; verdicts always go to human review"

    def __init__(self, reason: str = "") -> None:
        if reason:
            self.detail = f"{self.detail}; ml unavailable: {reason}"[:300]

    def predict(self, image_path: str | Path) -> dict:
        import numpy as np
        from PIL import Image

        started = time.perf_counter()
        try:
            image = Image.open(io.BytesIO(Path(image_path).read_bytes()))
            image.load()
            gray = np.asarray(image.convert("L").resize((128, 128)), dtype=np.float32) / 255.0
        except Exception as exc:
            raise ValueError("could not decode image; send a JPEG or PNG") from exc

        dark_ratio = float((gray < 0.35).mean())                    # stain-like blotches
        gx = np.abs(np.diff(gray, axis=1))
        gy = np.abs(np.diff(gray, axis=0))
        edge_density = float(((gx > 0.25).mean() + (gy > 0.25).mean()) / 2)
        line_energy = float(max(gx.mean(), gy.mean()))              # directional lines
        texture = float(gray.std())

        bright_ratio = float((gray > 0.92).mean())  # small very-bright region
        scores = {
            "clean": max(0.05, 0.55 - 2.2 * edge_density - 1.4 * dark_ratio - texture),
            "dust": 0.08 + 2.2 * dark_ratio + 0.8 * max(0.0, 0.18 - texture),
            "crack": 0.05 + 3.4 * edge_density + 4.0 * line_energy,
            "hotspot": 0.04 + 6.0 * bright_ratio + 1.5 * edge_density * bright_ratio * 10,
        }
        total = sum(scores.values())
        probs = {k: round(v / total, 6) for k, v in scores.items()}
        label = max(probs, key=probs.get)
        return {
            "label": label,
            "confidence": probs[label],
            "class_probs": probs,
            "saliency_png_base64": None,
            "latency_ms": round((time.perf_counter() - started) * 1000, 2),
            "detector_mode": self.mode,
            "model": self.model_name,
            "disclaimer": (
                "Stub heuristic — no trained model was loaded. "
                "Train ml/ (python -m ml.train) for real inference."
            ),
        }


def build_detector() -> Detector:
    """Prefer the real ml/ model; fall back to the labelled stub."""
    try:
        return MlDetector()
    except DetectorUnavailable as exc:
        return StubDetector(reason=str(exc))
