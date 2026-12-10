# Original vs Rebuilt — Solar AI Assistant

Audit of the original repo (`github.com/Gurkirat19/solar-ai-assistant`,
`main` zip, 6.7 MB, inspected 2026-12-10) against this rebuilt flagship,
and the record of what was ported from the original into `api/`.

**One-line summary:** the original was a Flask + React/Vite demo whose
headline features mostly never ran — weather and YOLO were imported but
never called, the energy prediction was a constant, the chart was
hardcoded, and auth issued tokens that nothing ever verified. The
rebuild is a different, production-shaped system (Node TS gateway +
FastAPI/LangGraph api + PyTorch defect classifier) that has now also
absorbed the original's three genuinely useful *ideas* — rooftop
sizing, weather, and an energy chart — implemented honestly.

---

## 1. The original, as found

### Layout

```
backend/   Flask app.py (86 lines), auth.py, ai/{rooftop_analysis,
           energy_predictor, solar_predictor, weather, yolo_detector,
           satellite_analysis}, database/db.py, model.py,
           requirements.txt (unpinned), yolov8n.pt (6.3 MB),
           uploads/ (37 committed PNGs, ~1 MB), __pycache__/ (committed)
database/  db.py — duplicate of backend/database/db.py
frontend/  React 19 + Vite + Tailwind 4 + react-router + recharts +
           framer-motion; pages Home/About/Login/Dashboard;
           components Navbar/Sidebar/EnergyChart; committed .env
render.yaml, frontend/render.yaml (empty), README.md (empty)
```

### What actually worked

- `POST /analyze` (Flask): saved the uploaded image, ran OpenCV
  brightness/pixel-count heuristics, returned roof area / efficiency /
  panels / savings strings. The React `Dashboard` posted to
  `${VITE_API_URL}/analyze` and rendered those five stats — this was
  the one end-to-end path.
- `POST /signup` / `POST /login`: bcrypt hashing + JWT issuance
  against MongoDB (`users` collection) — *if* a local MongoDB was
  running (see bugs).
- Static marketing pages (Home/About) and a Recharts line chart.

### Features that existed on paper only

| Claimed feature | Reality in code |
|---|---|
| YOLO rooftop detection (`ai/yolo_detector.py`) | Imported in `app.py`, **never called**. Loading `yolov8n.pt` at import time only slowed/could crash startup. Returned raw COCO class indices, no names, no boxes. |
| Weather (`ai/weather.py`) | Imported, **never called**. OpenWeatherMap key was the literal placeholder `YOUR_API_KEY`; no timeout/error handling, so any failure was a `KeyError` → 500. |
| Energy prediction (`ai/energy_predictor.py`) | `area * 1.8`, and `app.py` always called `predict_energy(150)` — every roof on Earth predicted **270 kWh**, regardless of the image. |
| ML solar predictor (`ai/solar_predictor.py`) | `LinearRegression` on 3 toy points, `print()` at import, never imported anywhere; `scikit-learn` missing from `requirements.txt`, so it would crash if run after a clean install. |
| Satellite analysis, `backend/model.py` | Both **empty files**. |
| Analysis persistence | `analysis_collection` imported, never written to. |
| Auth protection | JWT issued at login, stored in `localStorage`, then **never sent or verified anywhere** — `/analyze` and `/dashboard` were fully open, no route guard, no signup UI at all. |
| Energy chart (`EnergyChart.jsx`) | Five hardcoded monthly values (Jan–May). No connection to any analysis. |
| Sidebar | Dead code (never imported) and broken: uses `FaChartLine`/`FaCloudSun`/`FaSolarPanel` but imports only `FaUser` — would throw if ever rendered. |

### Bugs & hardcoded nonsense

- **Rooftop math was resolution, not roofs:** `roof_area = height *
  width / 100` "sqm" (a bigger photo = a bigger roof), "solar
  efficiency" = mean brightness %, `panels = max(4, area / 300)`,
  `savings = panels * ₹12000/year`, feasibility **always `"High"`**.
  Crashes on undecodable/grayscale images (`cv2.imread` → `None`,
  then `.shape`).
- **Auth:** `data["email"]`/`data["password"]` → `KeyError` 500 on
  missing fields; no validation, no status codes (errors returned
  HTTP 200); user-enumeration via distinct "User not found" /
  "Invalid password".
- **Uploads:** no type/size validation, everything saved as `.png`
  regardless of content, never deleted — 37 uploads committed to git.
- **Config:** MongoDB hardcoded to `mongodb://localhost:27017`
  (duplicated in two `db.py` files) — auth could never work on
  Render; Login page hardcoded `http://127.0.0.1:5000/login` while
  Dashboard used `VITE_API_URL` (committed `frontend/.env` pointing at
  an `onrender.com` URL), so login was broken in production even if
  Mongo had existed; CORS wide open (`CORS(app)`).
- **Deploy:** root `render.yaml` builds the frontend, then starts
  only Flask/gunicorn — Flask never serves `frontend/dist`, so the
  built UI was unreachable; `frontend/render.yaml` empty.
- **Requirements:** completely unpinned; `torch` + `ultralytics` +
  `opencv` for a detector that never ran; no `scikit-learn` (needed
  by `solar_predictor.py`).

### Security issues

1. **Hardcoded JWT secret** — a short literal string in `app.py`
   (in public git history; treat as compromised, never reuse).
2. **Committed `.env`** (`frontend/.env`; only a public API URL in
   this case, but the habit + no root `.gitignore` is the issue —
   only `frontend/.gitignore` existed, covering `node_modules`).
3. **Committed junk:** `__pycache__/*.pyc`, 37 user uploads, 6.3 MB
   model binary — repo bloat and a privacy leak pattern.
4. Unauthenticated, unvalidated, unbounded upload endpoint; open CORS;
   token in `localStorage` with no expiry/verification story.

### Honesty note on YOLO (important for any resume claim)

`yolov8n.pt` is Ultralytics' **COCO-pretrained** YOLOv8-nano. COCO's
80 classes (person, car, chair, …) contain **no solar-panel class**,
and the model was never fine-tuned. It cannot detect panels, rooftop
obstructions in any solar sense, or defects — and in the original it
was never even invoked. Do not claim "YOLO panel detection" from this
repo. Real panel/defect vision in the rebuild is the `ml/` PyTorch
classifier (synthetic-data trained, labelled as such in
`ml/MODEL_CARD.md`); real rooftop localisation would need a detector
trained on labelled rooftop imagery, which neither version has.

---

## 2. Mapping: original → rebuilt

| Original | Rebuilt equivalent | Status |
|---|---|---|
| `ai/rooftop_analysis.py` (pixel-count area/brightness "efficiency") | **`api/app/rooftop.py`** + `POST /api/rooftop/analyze` (ported 2026-12-10) | Image stats labelled as heuristics; sizing only from a caller-supplied measured area — pixels without scale cannot give m², so none is invented |
| `ai/yolo_detector.py` + `yolov8n.pt` (COCO, never called) | `ml/` PyTorch MobileNetV2 defect classifier (`clean/dust/crack/hotspot`) + Grad-CAM, via `api/app/detector.py` with labelled stub fallback | Different task (defect classification, not detection); synthetic-data honesty labelling; no YOLO claim |
| `ai/energy_predictor.py` (`area*1.8`, always 150) + `ai/solar_predictor.py` (3-point toy regression) | `api/app/estimator.py` `POST /api/estimate` — `kWp × peak sun hours × performance ratio`, assumptions in every response | Pre-existing in rebuild; supersedes both |
| `EnergyChart.jsx` (hardcoded Jan–May) | **`POST /api/estimate/hourly`** — sinusoidal daylight profile normalised to sum to the estimator's `daily_kwh`; canvas bar chart in UI | Ported 2026-12-10 |
| `ai/weather.py` (OpenWeatherMap, placeholder key, never called) | **`api/app/weather.py`** + `GET /api/weather?city=` or `?latitude=&longitude=` — keyless Open-Meteo geocoding + forecast, cloud-cover solar outlook, forecast peak-sun-hours that feeds `/api/estimate` | Ported 2026-12-10 |
| `auth.py` (bcrypt + JWT, Mongo localhost, never verified) | `gateway/` Node TS: scrypt-hashed demo user, JWT **verified** on every `/api/*` request, rate limiting, zod validation, production boot refusal without real secrets | Pre-existing in rebuild; no signup/user-store (demo auth, stated in README limitations) |
| `database/db.py` ×2 (Mongo, analysis never saved) | SQLite via `api/app/store.py` (inspections + review decisions persist) + LangGraph SQLite checkpointer | Pre-existing |
| React Dashboard (upload + 5 stat cards + chart) | `api/app/static/` UI: inspect + agent trace + saliency + KB report, assistant chat, estimator, **rooftop/weather/hourly card**, human review queue | Vanilla JS served by FastAPI; no build step. Home/About marketing pages and Navbar/Sidebar not ported (no functional loss) |
| `POST /analyze` (open, unvalidated, saves forever) | `POST /api/inspect` (agent workflow) + `POST /api/rooftop/analyze` (in-memory, type/size-validated, behind gateway auth + internal-key guard) | — |
| `render.yaml` (builds UI, never serves it) | `render.yaml` two Docker services + `docker-compose.yml` stack with healthchecks/volumes | Pre-existing; free-tier limits stated in README |
| Empty README / `model.py` / `satellite_analysis.py` | README + `ml/MODEL_CARD.md` + this file; satellite analysis dropped (was empty; would need imagery source + labelled data) | — |

---

## 3. What was ported in this pass (2026-12-10)

New code, all behind the existing gateway auth / internal-key guard,
no new dependencies (Pillow/NumPy/httpx were already pinned):

1. **`api/app/rooftop.py`** — `analyze_rooftop(image_bytes, …)`:
   dimensions, mean brightness, dark-blue "panel-like pixel fraction"
   (explicitly *not* detection). With `roof_area_sqm` supplied:
   `panels = floor(area × usable_fraction / panel_area_sqm)`,
   capacity from watts/panel, generation via the existing estimator
   (tariff → savings). Without an area it returns `sizing: null` plus
   why. Upload processed in memory, never persisted.
   Endpoint: `POST /api/rooftop/analyze` (multipart; 422/413 on bad
   type/empty/oversize, same limits as `/api/inspect`).
2. **`api/app/weather.py`** — `weather_for_city(city)` (original
   signature, working) and `fetch_weather(lat, lon)` via Open-Meteo
   (no key): temperature, humidity, cloud cover, WMO condition,
   wind, solar outlook from cloud cover, and
   `forecast_peak_sun_hours_today` (Σ hourly shortwave radiation /
   1000) ready to pass to `/api/estimate`. 5 s timeout; unknown city
   → 422, upstream failure → 502 (original: `KeyError` 500).
   Fetcher injectable for tests. Endpoint: `GET /api/weather`.
3. **`estimator.hourly_generation_profile()`** +
   `POST /api/estimate/hourly`: 24-point chart series, sinusoidal
   daylight bell (configurable sunrise/sunset) normalised to sum to
   `daily_kwh`; labelled a shape/planning model, not a forecast.
4. **UI card 5** in `api/app/static/` (rooftop form, weather form,
   hourly canvas chart); review queue renumbered to 6.
5. **Tests:** `api/tests/test_ported_original.py` (10 tests: sizing
   arithmetic, refusal to invent area, garbage-input rejection,
   hourly sum/peak/night-zeros, weather parsing/peak-sun-hours,
   unknown-city and upstream-failure paths, endpoint status codes).
   Network always faked.
6. **Junk/hygiene:** removed committed-style `__pycache__` from the
   rebuilt tree (`ml/`, `tests/`); root `.gitignore` now covers
   `node_modules/`, `dist/`, `coverage/`, `.venv/`, `uploads/`,
   `**/uploads/`, `.env.*` (with `.env.example` negations) in addition
   to existing `.env`/`__pycache__/`; `api/.gitignore` gained
   `uploads/`. (`ml/artifacts/model.pt` is deliberately *not*
   ignored — the api image bakes in the trained checkpoint.)

### Deliberately not ported

- **YOLO/COCO detection** — no solar class, no accuracy to claim
  (see honesty note). Adding it would be resume decoration, not
  function.
- **Signup / user store** — gateway demo auth is a stated limitation;
  a real user store is a product decision, not a port.
- **React SPA / marketing pages / Sidebar** — rebuilt UI covers the
  functional surface without a build pipeline; Sidebar was broken
  dead code.
- **MongoDB** — SQLite fits the single-host design; scaling path is
  Postgres (README limitations), not resurrecting localhost Mongo.
- **Satellite analysis** — empty file in the original; nothing to port.

### Suggested follow-ups (not done here)

- Rotate/retire the original repo's hardcoded JWT secret anywhere it
  was reused; consider archiving the original repo with a pointer to
  this rebuild, and purging `uploads/` + `__pycache__` + `yolov8n.pt`
  from its history if it stays public.
- If rooftop localisation is ever wanted for real: labelled rooftop
  dataset → fine-tuned detector → measured mAP in a model card,
  replacing the colour heuristic.
