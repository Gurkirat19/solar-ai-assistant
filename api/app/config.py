"""Environment-driven settings. No secrets in code; see .env.example."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

API_ROOT = Path(__file__).resolve().parent.parent
SOLAR_AI_ROOT = API_ROOT.parent


def _float_env(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, "") or default)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.0-flash"
    gemini_embed_model: str = "text-embedding-004"
    internal_api_key: str = ""
    sqlite_path: Path = API_ROOT / "data" / "solar-ai.db"
    checkpoint_db: Path = API_ROOT / "data" / "checkpoints.sqlite"
    upload_dir: Path = API_ROOT / "data" / "uploads"
    kb_dir: Path = API_ROOT / "data" / "kb"
    max_upload_mb: int = 10
    # Confidence-gate policy (see severity.py / graph.py docstrings).
    review_confidence: float = 0.70   # below -> always human review
    auto_confidence: float = 0.85     # at/above -> eligible for auto route
    min_margin: float = 0.15          # top1-top2 probability margin

    @classmethod
    def from_env(cls) -> "Settings":
        sqlite_path = Path(os.environ.get("SQLITE_PATH") or cls.sqlite_path)
        checkpoint_dir = os.environ.get("CHECKPOINT_DIR")
        checkpoint_db = (
            Path(checkpoint_dir) / "checkpoints.sqlite"
            if checkpoint_dir
            else Path(os.environ.get("SOLAR_AI_CHECKPOINT_DB") or cls.checkpoint_db)
        )
        upload_dir = Path(
            os.environ.get("SOLAR_AI_UPLOAD_DIR") or sqlite_path.parent / "uploads"
        )
        return cls(
            gemini_api_key=os.environ.get("GEMINI_API_KEY", "").strip(),
            gemini_model=os.environ.get("GEMINI_MODEL", cls.gemini_model),
            gemini_embed_model=os.environ.get(
                "GEMINI_EMBED_MODEL", cls.gemini_embed_model
            ),
            internal_api_key=os.environ.get("INTERNAL_API_KEY", "").strip(),
            sqlite_path=sqlite_path,
            checkpoint_db=checkpoint_db,
            upload_dir=upload_dir,
            max_upload_mb=int(os.environ.get("SOLAR_AI_ML_MAX_IMAGE_MB", "10")),
            review_confidence=_float_env("SOLAR_AI_REVIEW_CONFIDENCE", 0.70),
            auto_confidence=_float_env("SOLAR_AI_AUTO_CONFIDENCE", 0.85),
            min_margin=_float_env("SOLAR_AI_MIN_MARGIN", 0.15),
        )
