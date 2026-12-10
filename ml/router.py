"""Optional FastAPI router the Solar AI Assistant service can mount.

    from ml.router import router
    app.include_router(router, prefix="/api/ml")

Kept separate from ``inference.py`` so importing the ML API never pulls
in FastAPI unless the service actually wants HTTP endpoints.
"""

from __future__ import annotations

from fastapi import APIRouter, File, HTTPException, Query, UploadFile

from .inference import InvalidImageError, ModelNotLoadedError, load_model, model_info, predict

router = APIRouter(tags=["ml-solar-defect-inspection"])


@router.get("/health")
def health() -> dict:
    info = model_info()
    return {"status": "ok" if info["loaded"] else "model_not_loaded", **info}


@router.post("/predict")
async def predict_endpoint(
    file: UploadFile = File(...), explain: bool = Query(True)
) -> dict:
    image_bytes = await file.read()
    try:
        return predict(image_bytes, explain=explain)
    except InvalidImageError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ModelNotLoadedError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


def warm_up() -> dict:
    """Call from the service startup hook to load weights eagerly."""
    return load_model()
