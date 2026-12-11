# Solar AI Assistant — Solar-Panel Inspection & Maintenance Copilot

## Live demo

- Live app: https://solar-ai-assistant-amber.vercel.app
- Deployed API on Render: https://solar-ai-assistant-api-ylcy.onrender.com

Solar AI Assistant inspects solar-panel images for surface problems
(`clean` / `dust` / `crack` / `hotspot`), explains each verdict with a
Grad-CAM saliency overlay, retrieves matching maintenance guidance from a
knowledge base, drafts a report, and routes uncertain cases to human review
— wrapped in a production-shaped system: an authenticated, rate-limited
Node gateway in front of a Python FastAPI + LangGraph service running
PyTorch inference.

> **Honesty note:** the defect model is trained on **synthetic** panel
> images rendered programmatically — no real plant photography. It
> demonstrates transfer learning, evaluation discipline, explainability,
> agent workflow design and system engineering; it is **not** validated
> for real plant O&M decisions. See [`ml/MODEL_CARD.md`](ml/MODEL_CARD.md).
> If trained weights are unavailable the api falls back to a clearly
> labelled `stub-heuristic` detector whose verdicts always go to human
> review — it makes no accuracy claim.

## Architecture

```mermaid
flowchart LR
    Client["Browser UI / API client"] -->|"JWT login, then Bearer token"| GW
    subgraph compose["docker-compose stack (network: solar-ai-assistant-net)"]
        GW["gateway :3000<br/>Node 20 + TypeScript + Express<br/>JWT auth · token-bucket rate limit<br/>zod validation · metrics · proxy"]
        API["api :8000<br/>FastAPI + LangGraph agent + UI<br/>inspections · review queue · KB search"]
        ML["ml/ package (in api image)<br/>PyTorch MobileNetV2<br/>predict + Grad-CAM"]
        GW -->|"proxy /api/* → UPSTREAM_URL<br/>x-internal-api-key"| API
        API --> ML
        API --- DB[("volume: api-data<br/>SQLite + uploads /data")]
        API --- CK[("volume: checkpoints<br/>LangGraph state")]
        ML --- MD[("volume: models<br/>ml/artifacts/model.pt")]
    end
    API -.->|"optional: Gemini embeddings + drafting"| LLM["Gemini API"]
```

```
solar-ai-assistant/
├── gateway/            Node TS gateway — auth, rate limiting, proxy (own Dockerfile)
├── api/                FastAPI + LangGraph agent + web UI + solar KB (data/kb/)
├── ml/                 PyTorch panel-defect inspector package (imported by api)
├── aws/                SAM serverless storage: Lambda + HTTP API + S3 + DynamoDB
├── docker-compose.yml  gateway + api stack: healthchecks, limits, volumes
├── render.yaml         Render Blueprint (two Docker web services)
├── env/                env templates (copy to *.env, git-ignored)
├── scripts/            smoke.sh (live stack) · validate.py (no Docker needed)
├── tests/              structural tests for the Docker assets
└── ORIGINAL_VS_REBUILT.md  audit of the original repo + port record
```

## Problem & workflow

Soiling, cracks and hotspots silently cut solar yield; manual panel
inspection doesn't scale, and a bare classifier verdict isn't actionable
without guidance and an audit trail. Solar AI Assistant models the full
loop:

1. **Log in** — `POST /auth/login` on the gateway returns a JWT (demo user;
   password stored only as a scrypt hash).
2. **Inspect** — `POST /api/inspect` with a panel image (gateway
   authenticates, rate-limits, validates, proxies). The LangGraph workflow
   runs **detect → assess → retrieve → draft → gate**:
   - *detect*: `ml.predict()` → label, class probabilities, confidence,
     Grad-CAM overlay;
   - *assess*: severity from label/confidence/margin;
   - *retrieve*: maintenance KB search (Gemini embeddings if a key is set,
     TF-IDF fallback otherwise — labelled in health/UI);
   - *draft*: report drafting (Gemini, or deterministic template fallback);
   - *gate*: confidence gate — high-confidence verdicts auto-accept,
     uncertain/stub verdicts go to the human **review queue**
     (`GET /api/review`, `POST /api/review/{id}/approve|reject`).
3. **Record** — inspections persist to SQLite (`GET /api/inspections/{id}`);
   LangGraph state checkpoints to SQLite under `/data/checkpoints`, so a
   review can resume after a restart.
4. **Ask & estimate** — `POST /api/assistant/chat` answers maintenance
   questions from the same KB with citations (extractive keyless mode;
   Gemini RAG with a key; no KB match → no guess), and `POST /api/estimate`
   estimates generation with a transparent formula
   (kWp × peak sun hours × performance ratio, assumptions stated),
   `POST /api/estimate/hourly` returns a chart-ready hourly profile,
   `POST /api/rooftop/analyze` sizes a system from a rooftop photo
   plus a measured roof area, and `GET /api/weather?city=` gives
   keyless Open-Meteo weather with a solar outlook and forecast
   peak sun hours. (Rooftop/weather/chart are honest ports of the
   original repo's features — see
   [`ORIGINAL_VS_REBUILT.md`](ORIGINAL_VS_REBUILT.md).)
5. **Observe** — gateway `/health`, `/ready` (incl. upstream), `/metrics`;
   api `/health` + `/api/health` (reports detector/KB/drafter backends).

## Components

| Component | Stack | Highlights |
|---|---|---|
| [`ml/`](ml/README.md) | PyTorch (CPU) · MobileNetV2 transfer learning | Synthetic seeded panel dataset, checkpoint selected on val macro-F1, test touched once, Grad-CAM from scratch, thread-safe `predict()` |
| [`api/`](api/) | FastAPI · LangGraph · SQLite · static UI | Agent graph with confidence gate + human review, solar maintenance KB (`data/kb/`), keyless fallbacks labelled end-to-end, stub detector when weights missing |
| [`gateway/`](gateway/README.md) | Node 20 · TypeScript · Express · zod · JWT | Auth before rate limiting, per-client token bucket, structured logging + request IDs, timeout-bounded proxy, helmet/CORS, 20 passing tests |
| Docker | Compose · multi-stage images | Non-root, healthchecks, resource limits, named volumes, env-file secrets |

## Results / evaluation

| Metric (held-out synthetic test split) | Value |
|---|---|
| Accuracy / macro-F1 | **0.933 / 0.933** (test n=300; clean↔crack confusion only; dust & hotspot F1 1.000) — see `ml/metrics.json` |
| Per-class F1 (clean/dust/crack/hotspot) | 0.863 / 1.000 / 0.870 / 1.000 |
| Inference latency (CPU, incl. Grad-CAM) | ~95–225 ms on the build VM |
| Agent eval (34 labelled cases, simulated detector outputs) | severity 100%, routing 100%, KB retrieval hit@3 100% (27 cases), citation rate 100% — measures policy/gate/retrieval, **not** image accuracy; see `api/data/eval/results.json` |

Synthetic-data metrics say nothing about performance on real plant imagery;
methodology and limitations are in [`ml/MODEL_CARD.md`](ml/MODEL_CARD.md).

## Run locally (Docker Compose — recommended)

Prerequisite: Docker with Compose v2.

```bash
cd solar-ai-assistant
cp env/api.env.example env/api.env         # optional Gemini key
cp env/gateway.env.example env/gateway.env # optional for local dev
docker compose up --build                  # gateway :3000, api :8000
./scripts/smoke.sh                         # health + readiness checks
docker compose ps                          # both services (healthy)
docker compose down                        # stop; volumes keep data/model
```

Open the gateway status page at <http://localhost:3000> and the api UI at
<http://localhost:8000>. Out of the box the gateway runs in **development
mode** (dev JWT secret + demo login `demo@example.com` /
`demo-password-change-me`), ML inference is fully local, and the agent runs
keyless with labelled TF-IDF/template fallbacks.

For anything public: set `NODE_ENV=production` in a root `.env`, provide a
real `JWT_SECRET` (≥32 chars) and `DEMO_USER_PASSWORD_HASH` in
`env/gateway.env` (gateway refuses to boot in production without them), set
`INTERNAL_API_KEY` in the root `.env` (injected into both services; note
direct browser-UI use of the api then needs the key unset), and remove the
api service's published `ports:` mapping so only the gateway is reachable.

### Without Docker (dev)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r ml/requirements.txt -r api/requirements.txt   # CPU-only torch
python -m ml.train                    # retrain checkpoint (CPU, a few minutes)
uvicorn app.main:app --app-dir api --port 8000

cd gateway && npm install && npm run dev   # UPSTREAM_URL defaults to localhost:8000
npm test                                   # gateway test suite
```

## Docker design decisions

- **Two images, one stack.** Gateway: `node:20-alpine` multi-stage (compile
  TS + prune dev deps, ship `dist/` + prod `node_modules`, run as `node`).
  Api: `python:3.12-slim` multi-stage (venv in builder stage), non-root
  `appuser` (uid 10001). CPU-only torch wheels avoid CUDA bloat.
- **Api build context is the repo root** (`docker build -f api/Dockerfile .`)
  because the image bundles `api/` **and** the `ml/` package it imports.
  Root `.dockerignore` excludes gateway/secrets/caches but keeps
  `ml/artifacts/model.pt` (baked-in checkpoint) and `api/data/kb/`.
- **Healthchecks everywhere** — Dockerfile + Compose probes hit real
  `/health` routes (stdlib-only in slim, busybox `wget` in alpine); gateway
  `depends_on: service_healthy`; gateway `/ready` proves upstream reach.
- **Volumes** — `api-data` (SQLite + uploads at `/data`), `checkpoints`
  (LangGraph state), `models` (over `ml/artifacts/`; seeded from the image
  on first use, then persists across rebuilds; `down -v` resets).
- **Hardening & limits** — `read_only` filesystems (+ `/tmp` tmpfs),
  `cap_drop: ALL`, `no-new-privileges`, CPU/memory limits (api 2 CPU/2 GiB
  for torch, gateway 0.5 CPU/256 MiB), log rotation, `restart:
  unless-stopped`, named bridge network.
- **Secrets via env only** — optional `env_file`s (`required: false`, stack
  runs keyless), `.env*` out of build contexts, real env files git-ignored.
- **One api worker** — model loads per-process, SQLite is single-writer;
  scaling out means Postgres + shared storage first, not more workers.

## Deploying on Render

[`render.yaml`](render.yaml) is a Blueprint with two Docker web services.
Honest constraints:

- Render has **no docker-compose** — services deploy independently; gateway
  reaches api via its public `*.onrender.com` URL (`UPSTREAM_URL`), so keep
  `INTERNAL_API_KEY`/`UPSTREAM_API_KEY` set on both sides.
- Api image (CPU torch) is **large/slow to build**; free instances sleep,
  have limited RAM, and cold-start slowly.
- **No persistent disk on free tier** — SQLite inspections, uploads and
  LangGraph checkpoints reset on deploy/restart. A paid disk block is in
  `render.yaml` (commented out); or move state to hosted Postgres.
- Both Dockerfiles honour Render's injected `PORT`; health paths `/health`.

## AWS storage layer (SAM, serverless)

[`aws/`](aws/README.md) adds a durable cloud storage tier as
infrastructure as code: API Gateway HTTP API → two Python 3.12 Lambdas
(arm64) → private S3 bucket for panel images (presigned PUT uploads,
versioning, lifecycle expiry) and a DynamoDB on-demand table for
inspection records (GSI on `status` + `created_at` for the review
queue), with per-function least-privilege IAM, bounded-retention
CloudWatch log groups, and error/5xx alarms. The api mirrors records
there only when `AWS_STORAGE_ENABLED=true` plus bucket/table env vars
are set (`api/app/aws_storage.py`); otherwise it keeps using SQLite +
local disk, and `/health` reports which mode is active.

**Status: implemented and tested, not yet deployed** — 22 moto-backed
tests pass locally (presigned upload round-trip, conditional-write
409s, GSI queries, template/IAM structural checks); deployment is
`sam build && sam deploy` against an AWS account, expected ~$0 at demo
traffic on free tiers. Full architecture, deploy, cost and teardown
notes: [`aws/README.md`](aws/README.md).

## Verification status

Docker was **not available on the authoring VM** (`docker: command not
found`), so images were not built/run there and no image sizes are claimed.
Verified instead: `python3 scripts/validate.py` (Dockerfile checklist, YAML
parse of compose + render, wiring), `pytest tests/ -q` (same assertions),
and the gateway's own suite (`npm test`, 20 tests) after its move/rename
from the earlier VisionOps iteration. On a Docker host the real check is
`docker compose up --build -d && ./scripts/smoke.sh`.

## Limitations

- **Synthetic training data** — synthetic-to-real gap unmeasured and likely
  large; single-label, no localisation, no "unknown" class, uncalibrated
  softmax confidence, coarse Grad-CAM (see model card).
- **Single-host Compose, single api replica** — SQLite + in-process model +
  local volumes don't scale horizontally as-is.
- **Demo auth** — one seeded user, no user store/refresh/RBAC; in-memory
  rate limiting per gateway instance.
- **No TLS in Compose** — terminate at a reverse proxy/platform edge.
- **Keyless fallbacks are degraded by design** — TF-IDF retrieval and
  template drafting are labelled as such; quality claims need a Gemini key
  and the eval suite.

## Secondary: earlier apps, containerised

The same Docker treatment was applied to Predusk Mini RAG (FastAPI) and
Evacify (Flask/Gunicorn): production Dockerfiles plus a combined Compose
stack — see [`../docker-deployment/`](../docker-deployment/README.md). This
project's gateway/api/ml structure evolved from the earlier VisionOps
iteration in [`../visionops/`](../visionops/README.md).
