# Solar AI Assistant — API & LangGraph Agent

FastAPI service + LangGraph agent for solar-panel inspection and O&M
support. A panel image goes through defect detection, severity policy,
maintenance-KB retrieval, cited work-order drafting and a confidence gate
that decides between auto-accept and human review. The same KB powers an
assistant chat, and a transparent formula estimates generation.

> **Honesty first.** The defect model in `../ml/` is trained on synthetic
> panel images — not validated on real plant photography. When the model
> or its weights are unavailable this service falls back to a labelled
> `stub-heuristic` detector whose verdicts **always** go to human review.
> Retrieval/drafting fallbacks (TF-IDF, template, extractive chat) are
> likewise labelled in `/api/health` and the UI. Nothing here silently
> pretends to be smarter than it is.

## Architecture

```mermaid
flowchart LR
    UI[Web UI / gateway] -->|POST /api/inspect| G
    UI -->|rooftop / weather / hourly| EST
    subgraph G[LangGraph agent · SQLite checkpoint per inspection]
        D[detect<br/>ml.predict + Grad-CAM<br/>or labelled stub] --> S[assess_severity<br/>rule policy]
        S --> R[retrieve_kb<br/>Gemini embeddings<br/>or TF-IDF]
        R --> W[draft_report<br/>Gemini or template<br/>citations validated]
        W --> GATE{confidence gate}
        GATE -->|clean, confident| AC[auto_closed]
        GATE -->|low/medium severity, confident| AA[auto_approved]
        GATE -->|uncertain / high severity / stub| HR[human review queue]
    end
    HR -->|approve / reject| DB[(SQLite inspections)]
    AC --> DB
    AA --> DB
    UI -->|POST /api/assistant/chat| CHAT[RAG Q&A over same KB]
    UI -->|POST /api/estimate| EST[kWp × sun hours × PR]
```

### Design decisions

- **Severity and routing are policy, not LLM output.** `app/severity.py`
  is an explicit rule table (base level per defect; bump for
  critical-string panels and for low detector confidence). The gate in
  `app/graph.py` sends a case to human review when *any* of: stub
  detector, confidence < 0.70, top-1/top-2 margin < 0.15, severity
  high/critical, or no KB match. Auto routes additionally require
  confidence ≥ 0.85, so the borderline band always gets a human.
  Thresholds are env-configurable (`SOLAR_AI_*`, see `.env.example`).
- **Citations are enforced, not requested.** Gemini drafting/chat output
  that cites no retrieved `[KB-...]` source is rejected and replaced by
  the deterministic template/extractive answer (mode recorded in the
  response and trace).
- **Keyless by default.** No `GEMINI_API_KEY` → TF-IDF retrieval,
  template work orders, extractive chat answers quoted from the KB.
  With a key → Gemini embeddings + Gemini drafting/chat, same citation
  validation, automatic labelled fallback on API failure.
- **Checkpointing.** LangGraph state is checkpointed to SQLite
  (`langgraph-checkpoint-sqlite`, thread id = inspection id); image bytes
  stay out of state (path + SHA-256 only) so checkpoints stay small.
  Operational records (review decisions) live in a separate SQLite table
  — checkpoints explain *how* a verdict was reached, the store records
  *what a human decided*.
- **Detector is an adapter.** `app/detector.py` imports `../ml`
  (`load_model`/`predict`, classes `clean/dust/crack/hotspot`) lazily, so
  the api and its tests run without torch. The stub exists only to demo
  the pipeline before weights exist.

## Endpoints

| Route | Purpose |
|---|---|
| `GET /` | Web UI: upload, agent trace, verdict + saliency, report, chat, estimator, review queue |
| `GET /health`, `GET /api/health` | Liveness + detector/retrieval/drafter/assistant modes, gate thresholds, pending count |
| `POST /api/inspect` | Multipart panel image + `line_id`, `part_id`, `part_criticality` (`standard`/`critical_string`), `operator_note` → full agent result incl. step trace |
| `GET /api/review?status=pending_review` | Human review queue |
| `GET /api/inspections/{id}` | One inspection record |
| `POST /api/review/{id}/approve` · `/reject` | Record decision (`reviewer`, `note`); 409 if already decided |
| `POST /api/assistant/chat` | RAG Q&A over the maintenance KB with citations; refuses out-of-KB questions |
| `POST /api/estimate` | Generation estimate: `capacity_kwp` (or `panel_count` × `watts_per_panel`), `peak_sun_hours`, `performance_ratio`, optional tariff/CO₂ factor |
| `GET /api/kb/search?q=` | Retrieval inspection/debug |
| `POST /api/estimate/hourly` | Chart-ready 24h generation profile (sinusoidal daylight bell normalised to `daily_kwh`) |
| `POST /api/rooftop/analyze` | Rooftop image stats + panel sizing from a supplied measured `roof_area_sqm` (never invented from pixels) |
| `GET /api/weather?city=` · `?latitude=&longitude=` | Keyless Open-Meteo weather + solar outlook + forecast peak sun hours for today |

If `INTERNAL_API_KEY` is set, `/api/*` (except health) requires the
`x-internal-api-key` header — that is how the gateway talks to this
service. Direct browser-UI use then needs the key unset (local dev).

## Knowledge base

`data/kb/` — seven Markdown docs (cleaning/soiling, hotspots,
cracks/scratches/discoloration, inverter faults, electrical/rooftop
safety, generation loss & estimation, connectors/cabling/mounting),
chunked by section with stable citation ids (`KB-HOTSPOT-002`, …).
Adding a doc is dropping a file in the folder; no code change.

## Generation estimator

```
daily_kwh = capacity_kwp × peak_sun_hours × performance_ratio
```

Inputs are validated (sun hours ≤ 12, performance ratio 0.3–0.98, …) and
every response states its assumptions: PR bundles inverter/temperature/
soiling losses, no shading/degradation/downtime is modelled, and the CO₂
factor is an editable planning assumption. It is an estimate from user
inputs, never presented as measured generation [KB-GENERATION-006].

## Evaluation (measured)

`scripts/evaluate.py` runs the real graph over 34 labelled cases
(`data/eval/cases.jsonl`) with **simulated detector outputs**, real TF-IDF
retrieval and the template drafter:

| Metric | Result |
|---|---|
| Severity-policy accuracy | 34/34 (100%) |
| Gate routing accuracy | 34/34 (100%) |
| KB retrieval hit@3 | 27/27 (100%) |
| Work orders citing a retrieved source | 34/34 (100%) |

This measures the policy/gate/retrieval implementation against its written
spec — **not** image-classification accuracy (see `../ml/MODEL_CARD.md`
for the held-out synthetic test metrics). Per-case results:
`data/eval/results.json`.

## Run

```bash
# from solar-ai-assistant/ — api only, keyless (stub detector without torch/weights)
python -m venv .venv && source .venv/bin/activate
pip install -r api/requirements.txt
uvicorn app.main:app --app-dir api --port 8000
# open http://localhost:8000

# with the real model: also pip install -r ml/requirements.txt and train
python -m ml.train

# tests + eval
cd api && python -m pytest tests -q && python scripts/evaluate.py
```

31 tests cover the severity policy, gate routing (incl. stub-always-review),
SQLite checkpoint history, KB retrieval, assistant refusal behaviour,
Gemini drafting/embeddings via mocked HTTP transport (incl. uncited-output
fallback), estimator maths, and the full inspect → review → approve API
flow. LLM and detector are mocked; no network or torch needed.

## Layout

```
api/
├── app/
│   ├── main.py        FastAPI app factory + endpoints (lazy module app)
│   ├── graph.py       LangGraph nodes, confidence gate, SQLite checkpointer
│   ├── state.py       typed graph state (additive trace reducer)
│   ├── detector.py    ml/ adapter + labelled stub heuristic
│   ├── severity.py    deterministic severity policy
│   ├── kb.py          KB loading, TF-IDF + Gemini-embedding retrievers
│   ├── drafting.py    template + Gemini work-order drafters
│   ├── assistant.py   RAG chat (extractive / Gemini, refusal on weak retrieval)
│   ├── estimator.py   transparent generation formula
│   ├── store.py       SQLite inspections + review queue
│   ├── config.py      env settings (no secrets in code)
│   └── static/        web UI (HTML/CSS/JS, no build step)
├── data/kb/           maintenance knowledge base (7 docs)
├── data/eval/         labelled cases + measured results.json
├── scripts/evaluate.py
└── tests/             31 tests, mocked LLM + detector
```

## Limitations

- Synthetic training data; uncalibrated softmax confidence; single-label
  classification with no localisation beyond Grad-CAM (see model card).
- Single replica by design: SQLite store/checkpoints/uploads and an
  in-process model. Scaling out means Postgres + object storage + a queue
  in front of inference, not more uvicorn workers.
- KB is seven curated docs, not a manufacturer manual corpus; chat answers
  are bounded by it and say so when they cannot answer.
- Estimator is a planning formula, not a yield simulation (no shading,
  orientation, temperature or degradation modelling).
- Review queue has no auth of its own — it relies on the gateway
  (JWT + optional internal key) in the composed stack.
