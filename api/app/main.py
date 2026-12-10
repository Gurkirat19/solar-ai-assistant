"""Solar AI Assistant api — FastAPI service around the LangGraph inspection agent.

Endpoints:
    GET  /                              web UI (upload, trace, review queue)
    GET  /health, /api/health           liveness + detector/retrieval modes
    POST /api/inspect                   image upload -> agent run
    GET  /api/review?status=pending_review
    GET  /api/inspections/{id}
    POST /api/review/{id}/approve|reject
    GET  /api/kb/search?q=...           KB retrieval debug/inspection
    POST /api/assistant/chat            RAG Q&A over maintenance KB
    POST /api/estimate                  transparent generation estimate
    POST /api/estimate/hourly           chart-ready hourly generation profile
    POST /api/rooftop/analyze           rooftop image stats + panel sizing
    GET  /api/weather?city=|latitude=&longitude=
                                        Open-Meteo weather + solar outlook

Run:  uvicorn app.main:app --app-dir api --port 8000   (from solar-ai-assistant/)
"""

from __future__ import annotations

import hashlib
import hmac
import uuid
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__
from .assistant import Assistant
from .estimator import estimate_generation, hourly_generation_profile
from .rooftop import analyze_rooftop
from .weather import WeatherUnavailable, fetch_weather, weather_for_city
from .config import Settings
from .detector import build_detector
from .drafting import build_drafter
from .graph import build_graph, make_sqlite_checkpointer
from .kb import build_retriever
from .store import ReviewStore

STATIC_DIR = Path(__file__).parent / "static"
ALLOWED_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


class ChatRequest(BaseModel):
    message: str = Field(min_length=2, max_length=2000)


class EstimateRequest(BaseModel):
    capacity_kwp: float | None = Field(default=None, gt=0, le=100000)
    panel_count: int | None = Field(default=None, ge=1, le=1000000)
    watts_per_panel: float | None = Field(default=None, gt=0, le=1000)
    peak_sun_hours: float = Field(gt=0, le=12)
    performance_ratio: float = Field(default=0.80, ge=0.3, le=0.98)
    days: int = Field(default=30, ge=1, le=366)
    tariff_per_kwh: float | None = Field(default=None, ge=0, le=10000)
    co2_kg_per_kwh: float = Field(default=0.82, ge=0, le=5)


class HourlyEstimateRequest(BaseModel):
    capacity_kwp: float = Field(gt=0, le=100000)
    peak_sun_hours: float = Field(gt=0, le=12)
    performance_ratio: float = Field(default=0.80, ge=0.3, le=0.98)
    sunrise_hour: float = Field(default=6.0, ge=0, lt=24)
    sunset_hour: float = Field(default=18.0, gt=0, le=24)


class ReviewDecision(BaseModel):
    reviewer: str = Field(min_length=1, max_length=80)
    note: str = Field(default="", max_length=1000)


def create_app(
    settings: Settings | None = None,
    detector=None,
    retriever=None,
    drafter=None,
    store: ReviewStore | None = None,
    checkpointer=None,
    weather_fetcher=None,
) -> FastAPI:
    """App factory — tests inject fake detector/drafter + temp storage."""
    settings = settings or Settings.from_env()
    detector = detector or build_detector()
    retriever = retriever or build_retriever(
        settings.kb_dir, settings.gemini_api_key, settings.gemini_embed_model
    )
    drafter = drafter or build_drafter(settings.gemini_api_key, settings.gemini_model)
    assistant = Assistant(retriever, settings.gemini_api_key, settings.gemini_model)
    store = store or ReviewStore(settings.sqlite_path)
    if checkpointer is None:
        checkpointer = make_sqlite_checkpointer(settings.checkpoint_db)
    graph = build_graph(detector, retriever, drafter, settings, checkpointer)
    settings.upload_dir.mkdir(parents=True, exist_ok=True)

    app = FastAPI(title="Solar AI Assistant API", version=__version__)
    app.state.settings = settings
    app.state.detector = detector
    app.state.retriever = retriever
    app.state.drafter = drafter
    app.state.store = store
    app.state.graph = graph

    @app.middleware("http")
    async def internal_key_guard(request: Request, call_next):
        # Optional shared secret for gateway->api traffic. Health stays
        # open for platform probes; everything else under /api/ needs the
        # header when INTERNAL_API_KEY is configured.
        key = settings.internal_api_key
        path = request.url.path
        if key and path.startswith("/api/") and path != "/api/health":
            supplied = request.headers.get("x-internal-api-key", "")
            if not hmac.compare_digest(supplied, key):
                return JSONResponse(
                    status_code=401,
                    content={"detail": "missing or invalid x-internal-api-key"},
                )
        return await call_next(request)

    def health_payload() -> dict:
        return {
            "status": "ok",
            "version": __version__,
            "detector": {
                "mode": detector.mode,
                "model": detector.model_name,
                "detail": detector.detail,
            },
            "retrieval": {"mode": retriever.mode, "note": retriever.note},
            "drafter": {"mode": drafter.mode},
            "assistant": {"mode": assistant.mode},
            "checkpoint": {"backend": "sqlite", "db": str(settings.checkpoint_db)},
            "review_queue": {"pending": store.pending_count()},
            "gate_thresholds": {
                "review_confidence": settings.review_confidence,
                "auto_confidence": settings.auto_confidence,
                "min_margin": settings.min_margin,
            },
        }

    @app.get("/health")
    @app.get("/api/health")
    def health() -> dict:
        return health_payload()

    @app.post("/api/inspect")
    async def inspect(
        file: UploadFile = File(...),
        line_id: str = Form("line-1"),
        part_id: str = Form(""),
        part_criticality: str = Form("standard"),
        operator_note: str = Form(""),
    ) -> dict:
        if part_criticality not in ("standard", "critical_string"):
            raise HTTPException(422, "part_criticality must be standard|critical_string")
        suffix = Path(file.filename or "upload.png").suffix.lower()
        if suffix not in ALLOWED_SUFFIXES:
            raise HTTPException(422, f"unsupported image type {suffix!r}; send JPEG/PNG")
        data = await file.read()
        if not data:
            raise HTTPException(422, "empty upload")
        if len(data) > settings.max_upload_mb * 1024 * 1024:
            raise HTTPException(413, f"image exceeds {settings.max_upload_mb} MB limit")

        inspection_id = f"insp-{uuid.uuid4().hex[:12]}"
        image_path = settings.upload_dir / f"{inspection_id}{suffix}"
        image_path.write_bytes(data)
        initial = {
            "inspection_id": inspection_id,
            "image_path": str(image_path),
            "image_sha256": hashlib.sha256(data).hexdigest(),
            "filename": file.filename or image_path.name,
            "line_id": line_id,
            "part_id": part_id or f"part-{inspection_id[-6:]}",
            "part_criticality": part_criticality,
            "operator_note": operator_note,
            "trace": [],
        }
        try:
            final = graph.invoke(
                initial, config={"configurable": {"thread_id": inspection_id}}
            )
        except ValueError as exc:  # undecodable image from detector
            raise HTTPException(422, str(exc)) from exc

        payload = {
            key: final.get(key)
            for key in (
                "inspection_id", "filename", "image_sha256", "line_id", "part_id",
                "part_criticality", "operator_note", "label", "confidence",
                "class_probs", "saliency_png_base64", "detector_mode",
                "detector_model", "detector_disclaimer", "detector_latency_ms",
                "severity", "retrieval_query", "retrieved", "retrieval_mode",
                "report_markdown", "drafter_mode", "citations", "route",
                "gate_reasons", "status", "trace",
            )
        }
        return store.save(payload)

    @app.get("/api/review")
    def review_queue(status: str = Query("pending_review")) -> dict:
        items = store.list_by_status(status or None)
        # Queue list stays light: saliency/report live on the detail record.
        light = [
            {k: v for k, v in item.items() if k not in ("saliency_png_base64",)}
            for item in items
        ]
        return {"status_filter": status, "count": len(light), "items": light}

    @app.get("/api/inspections/{inspection_id}")
    def get_inspection(inspection_id: str) -> dict:
        record = store.get(inspection_id)
        if record is None:
            raise HTTPException(404, f"inspection {inspection_id} not found")
        return record

    def _decide(inspection_id: str, decision: str, body: ReviewDecision) -> dict:
        existing = store.get(inspection_id)
        if existing is None:
            raise HTTPException(404, f"inspection {inspection_id} not found")
        updated = store.review(inspection_id, decision, body.reviewer, body.note)
        if updated is None:
            raise HTTPException(
                409,
                f"inspection is {existing['status']}, not pending_review; "
                "only pending items can be decided",
            )
        return updated

    @app.post("/api/review/{inspection_id}/approve")
    def approve(inspection_id: str, body: ReviewDecision) -> dict:
        return _decide(inspection_id, "approve", body)

    @app.post("/api/review/{inspection_id}/reject")
    def reject(inspection_id: str, body: ReviewDecision) -> dict:
        return _decide(inspection_id, "reject", body)

    @app.get("/api/kb/search")
    def kb_search(q: str = Query(min_length=2), k: int = Query(3, ge=1, le=10)) -> dict:
        return {"query": q, "mode": retriever.mode, "results": retriever.search(q, k=k)}

    @app.post("/api/assistant/chat")
    def assistant_chat(body: ChatRequest) -> dict:
        return assistant.answer(body.message)

    @app.post("/api/estimate")
    def estimate(body: EstimateRequest) -> dict:
        capacity = body.capacity_kwp
        if capacity is None:
            if body.panel_count and body.watts_per_panel:
                capacity = body.panel_count * body.watts_per_panel / 1000.0
            else:
                raise HTTPException(
                    422,
                    "provide capacity_kwp, or panel_count + watts_per_panel",
                )
        return estimate_generation(
            capacity_kwp=capacity,
            peak_sun_hours=body.peak_sun_hours,
            performance_ratio=body.performance_ratio,
            days=body.days,
            tariff_per_kwh=body.tariff_per_kwh,
            co2_kg_per_kwh=body.co2_kg_per_kwh,
        )

    @app.post("/api/estimate/hourly")
    def estimate_hourly(body: HourlyEstimateRequest) -> dict:
        try:
            return hourly_generation_profile(
                capacity_kwp=body.capacity_kwp,
                peak_sun_hours=body.peak_sun_hours,
                performance_ratio=body.performance_ratio,
                sunrise_hour=body.sunrise_hour,
                sunset_hour=body.sunset_hour,
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/rooftop/analyze")
    async def rooftop_analyze(
        file: UploadFile = File(...),
        roof_area_sqm: float | None = Form(None),
        usable_fraction: float = Form(0.70),
        panel_area_sqm: float = Form(2.0),
        watts_per_panel: float = Form(550.0),
        peak_sun_hours: float = Form(5.2),
        performance_ratio: float = Form(0.80),
        tariff_per_kwh: float | None = Form(None),
    ) -> dict:
        # Port of the original POST /analyze, honestly: sizing only
        # from a caller-supplied measured area (see app/rooftop.py).
        # Processed in memory; the upload is not persisted.
        suffix = Path(file.filename or "upload.png").suffix.lower()
        if suffix not in ALLOWED_SUFFIXES:
            raise HTTPException(422, f"unsupported image type {suffix!r}; send JPEG/PNG")
        data = await file.read()
        if not data:
            raise HTTPException(422, "empty upload")
        if len(data) > settings.max_upload_mb * 1024 * 1024:
            raise HTTPException(413, f"image exceeds {settings.max_upload_mb} MB limit")
        if not 0 < peak_sun_hours <= 12 or not 0.3 <= performance_ratio <= 0.98:
            raise HTTPException(422, "peak_sun_hours must be (0,12], performance_ratio [0.3,0.98]")
        try:
            return analyze_rooftop(
                data,
                roof_area_sqm=roof_area_sqm,
                usable_fraction=usable_fraction,
                panel_area_sqm=panel_area_sqm,
                watts_per_panel=watts_per_panel,
                peak_sun_hours=peak_sun_hours,
                performance_ratio=performance_ratio,
                tariff_per_kwh=tariff_per_kwh,
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/api/weather")
    def weather(
        city: str | None = Query(None, min_length=2, max_length=100),
        latitude: float | None = Query(None, ge=-90, le=90),
        longitude: float | None = Query(None, ge=-180, le=180),
    ) -> dict:
        # Port of the original ai/weather.py via keyless Open-Meteo.
        try:
            if city:
                return weather_for_city(city, fetcher=weather_fetcher)
            if latitude is not None and longitude is not None:
                return fetch_weather(latitude, longitude, fetcher=weather_fetcher)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except WeatherUnavailable as exc:
            raise HTTPException(502, str(exc)) from exc
        raise HTTPException(422, "provide city, or latitude + longitude")

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app


def __getattr__(name: str):
    # Lazy module-level app: importing this module (e.g. in tests) must not
    # create databases or load the detector. uvicorn's `app.main:app`
    # attribute lookup triggers creation exactly once.
    if name == "app":
        instance = create_app()
        globals()["app"] = instance
        return instance
    raise AttributeError(name)
