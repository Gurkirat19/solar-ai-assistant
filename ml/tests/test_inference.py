import base64
import io
from pathlib import Path

import pytest
import torch

from ml import CLASSES, load_model, predict
from ml.data import generate_image
from ml.gradcam import GradCAM, overlay_heatmap
from ml.inference import InvalidImageError
from ml.model import build_model, eval_transforms, freeze_for_transfer

MODEL_PATH = Path(__file__).resolve().parents[1] / "artifacts" / "model.pt"
needs_weights = pytest.mark.skipif(not MODEL_PATH.exists(), reason="train first: python -m ml.train")


def _jpeg_bytes(label="crack", seed=900_001):
    buffer = io.BytesIO()
    generate_image(label, seed=seed).save(buffer, format="JPEG")
    return buffer.getvalue()


def test_build_model_head_and_freezing():
    model, info = build_model(pretrained=False)
    assert info["pretrained_loaded"] is False
    assert model.classifier[1].out_features == len(CLASSES)
    counts = freeze_for_transfer(model, trainable_feature_blocks=4)
    assert 0 < counts["trainable_params"] < counts["total_params"]


def test_gradcam_heatmap_shape_and_overlay():
    model, _ = build_model(pretrained=False)
    model.eval()
    cam = GradCAM(model)
    tensor = eval_transforms()(generate_image("dust", seed=5)).unsqueeze(0)
    heatmap, logits = cam(tensor)
    cam.close()
    assert heatmap.shape == (128, 128)
    assert 0.0 <= heatmap.min() and heatmap.max() <= 1.0 + 1e-6
    assert logits.shape == (1, len(CLASSES))
    overlay = overlay_heatmap(generate_image("dust", seed=5), heatmap)
    assert overlay.size == (128, 128) and overlay.mode == "RGB"


def test_predict_rejects_invalid_bytes():
    with pytest.raises(InvalidImageError):
        predict(b"this is not an image")
    with pytest.raises(InvalidImageError):
        predict(b"")


@needs_weights
def test_predict_returns_contract():
    info = load_model()
    assert info["loaded"] is True
    result = predict(_jpeg_bytes())
    assert result["label"] in CLASSES
    assert 0.0 <= result["confidence"] <= 1.0
    assert set(result["class_probs"]) == set(CLASSES)
    assert sum(result["class_probs"].values()) == pytest.approx(1.0, abs=1e-4)
    assert result["confidence"] == max(result["class_probs"].values())
    # Saliency is a real PNG.
    png = base64.b64decode(result["saliency_png_base64"])
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    assert result["latency_ms"] >= 0


@needs_weights
def test_predict_without_explain_skips_saliency():
    result = predict(_jpeg_bytes("clean", seed=900_000), explain=False)
    assert result["saliency_png_base64"] is None
    assert result["label"] in CLASSES


@needs_weights
def test_router_health_and_predict():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from ml.router import router

    app = FastAPI()
    app.include_router(router, prefix="/api/ml")
    client = TestClient(app)
    assert client.get("/api/ml/health").status_code == 200
    response = client.post(
        "/api/ml/predict", files={"file": ("part.jpg", _jpeg_bytes(), "image/jpeg")}
    )
    assert response.status_code == 200
    assert response.json()["label"] in CLASSES
    bad = client.post("/api/ml/predict", files={"file": ("x.txt", b"nope", "text/plain")})
    assert bad.status_code == 422
