"""Solar AI Assistant ML component: PyTorch solar-panel defect classifier.

Public API for the FastAPI service::

    from ml import load_model, predict, model_info, CLASSES
"""

from .data import CLASSES, IMAGE_SIZE, generate_image
from .inference import (
    DefectInspector,
    InvalidImageError,
    ModelNotLoadedError,
    load_model,
    model_info,
    predict,
)

__all__ = [
    "CLASSES",
    "IMAGE_SIZE",
    "DefectInspector",
    "InvalidImageError",
    "ModelNotLoadedError",
    "generate_image",
    "load_model",
    "model_info",
    "predict",
]
