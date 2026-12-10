# syntax=docker/dockerfile:1
# Solar AI Assistant api (FastAPI + LangGraph agent + PyTorch ml/ inspector).
#
# IMPORTANT: build context is the REPO ROOT (solar-ai-assistant/), not api/, because
# the image bundles both api/ and the ml/ package it imports:
#   docker build -f api/Dockerfile -t solar-ai-assistant/api .
# docker-compose.yml and render.yaml already set this up. The root
# .dockerignore governs what enters this build.
#
# Multi-stage: dependencies install into a venv in the builder stage so pip
# caches/build tooling never reach the runtime image. CPU-only torch comes
# from ml/requirements.txt (--extra-index-url .../whl/cpu) — no CUDA bloat.

# ---------- builder ----------
FROM python:3.12-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build
# Manifests first: dependency layers cache across source-only changes.
COPY ml/requirements.txt ./ml-requirements.txt
COPY api/requirements.txt ./api-requirements.txt
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir --upgrade pip \
    && /opt/venv/bin/pip install --no-cache-dir \
         -r ml-requirements.txt -r api-requirements.txt

# ---------- runtime ----------
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONPATH="/app:/app/api" \
    PORT=8000 \
    WEB_CONCURRENCY=1 \
    API_MODULE="app.main:app" \
    HEALTH_PATH="/health" \
    SQLITE_PATH="/data/solar-ai.db" \
    SOLAR_AI_UPLOAD_DIR="/data/uploads" \
    CHECKPOINT_DIR="/data/checkpoints" \
    SOLAR_AI_ML_MODEL_PATH="/app/ml/artifacts/model.pt" \
    VISIONOPS_ML_MODEL_PATH="/app/ml/artifacts/model.pt" \
    OMP_NUM_THREADS=2 \
    MKL_NUM_THREADS=2

# Non-root runtime user (fixed uid/gid so volume permissions stay predictable).
# /data is pre-created + owned by appuser so named volumes inherit ownership.
RUN groupadd --gid 10001 appgroup \
    && useradd --uid 10001 --gid appgroup --no-create-home --shell /usr/sbin/nologin appuser \
    && mkdir -p /data/checkpoints /data/uploads \
    && chown -R appuser:appgroup /data

WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY --chown=appuser:appgroup ml ./ml
COPY --chown=appuser:appgroup api ./api

USER appuser
EXPOSE 8000
VOLUME ["/data"]

# Stdlib-only probe (no curl in slim). HEALTH_PATH/PORT read at runtime:
# the gateway's /ready check expects the api health route at /health.
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD python -c "import os,urllib.request; urllib.request.urlopen(f\"http://127.0.0.1:{os.getenv('PORT','8000')}{os.getenv('HEALTH_PATH','/health')}\", timeout=4)"

# API_MODULE is overridable if the api package layout changes
# (default expects api/app/main.py exposing `app`; PYTHONPATH covers both
# `from ml import ...` and api-local imports). One worker by default:
# the torch model loads per-process and SQLite is single-writer.
CMD ["sh", "-c", "exec uvicorn ${API_MODULE:-app.main:app} --host 0.0.0.0 --port ${PORT:-8000} --workers ${WEB_CONCURRENCY:-1}"]
