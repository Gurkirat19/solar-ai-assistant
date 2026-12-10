import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import MemorySaver

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import Settings  # noqa: E402
from app.drafting import TemplateDrafter  # noqa: E402
from app.kb import TfidfRetriever, load_chunks  # noqa: E402
from app.main import create_app  # noqa: E402
from app.store import ReviewStore  # noqa: E402


class FakeDetector:
    """Deterministic detector double — no torch, no weights."""

    mode = "fake-test"
    model_name = "fake detector (tests)"
    detail = "test double"

    def __init__(self, label="dust", confidence=0.93, runner_up=0.04):
        self.label, self.confidence, self.runner_up = label, confidence, runner_up

    def predict(self, image_path):
        probs = {"clean": 0.01, "dust": 0.01, "crack": 0.01, "hotspot": 0.01}
        probs[self.label] = self.confidence
        runner = next(c for c in probs if c != self.label)
        probs[runner] = self.runner_up
        return {
            "label": self.label,
            "confidence": self.confidence,
            "class_probs": probs,
            "saliency_png_base64": "aGVsbG8=",
            "latency_ms": 1.0,
            "detector_mode": self.mode,
            "model": self.model_name,
            "disclaimer": "fake",
        }


@pytest.fixture()
def settings(tmp_path):
    return Settings(
        sqlite_path=tmp_path / "test.db",
        checkpoint_db=tmp_path / "checkpoints.sqlite",
        upload_dir=tmp_path / "uploads",
    )


@pytest.fixture()
def retriever(settings):
    return TfidfRetriever(load_chunks(settings.kb_dir))


def make_client(settings, detector=None):
    app = create_app(
        settings=settings,
        detector=detector or FakeDetector(),
        retriever=TfidfRetriever(load_chunks(settings.kb_dir)),
        drafter=TemplateDrafter(),
        store=ReviewStore(settings.sqlite_path),
        checkpointer=MemorySaver(),
    )
    return TestClient(app)


@pytest.fixture()
def client(settings):
    return make_client(settings)


PNG_1PX = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000a49444154789c63000100000500010d0a2db40000000049454e44ae426082"
)
