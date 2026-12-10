# Solar AI Assistant Gateway

The TypeScript + Express **front door** for Solar AI Assistant, an industrial solar-energy
platform. The inspection logic lives in a Python (FastAPI) service; this gateway is the
only thing clients talk to, and it owns everything that should not be reimplemented in
the ML service:

- **Authentication** — JWT (HS256) issued at `POST /auth/login`; every `/api/*` route requires it.
- **Rate limiting** — a hand-written per-client token bucket (burst + sustained rate), so one
  noisy camera line or client cannot starve the solar assistant service.
- **Validation** — zod schemas reject malformed/oversized input before it reaches Python.
- **Observability** — structured JSON logs, `x-request-id` propagation into the upstream,
  and `GET /health`, `GET /ready`, `GET /metrics` (counts, latency histogram, upstream errors).
- **Upstream protection** — `/api/*` is proxied to the FastAPI service with a hard timeout
  and error mapping (upstream 5xx → `502` without leaking internals, timeout → `504`,
  unreachable → `502`, upstream 4xx passed through sanitised).
- **Hardening** — helmet security headers, allow-list CORS, 5 MB body cap, graceful shutdown.

```
client ──JWT──▶ gateway (this service, :3000) ──x-request-id──▶ FastAPI api (:8000)
                 auth · rate limit · validation · metrics        inspection model
```

## Run it

Local development (FastAPI running on the host at `:8000`):

```bash
npm install
cp .env.example .env        # edit secrets
npm run dev                 # tsx watch, http://localhost:3000
```

Production build:

```bash
npm run build
node --env-file=.env dist/index.js
```

Docker (as used by the Solar AI Assistant `docker-compose.yml`, where the FastAPI service is
named `api`, so `UPSTREAM_URL=http://api:8000`):

```bash
docker build -t solar-ai-assistant-gateway .
docker run -p 3000:3000 \
  -e NODE_ENV=production \
  -e JWT_SECRET="$(openssl rand -hex 32)" \
  -e DEMO_USER_PASSWORD_HASH="$(npm run --silent hash-password -- 'a-strong-password')" \
  -e UPSTREAM_URL=http://api:8000 \
  solar-ai-assistant-gateway
```

Open <http://localhost:3000/> for a small live status page.

## Try it

```bash
# 1. Log in (demo user from .env.example — change it anywhere real)
TOKEN=$(curl -s localhost:3000/auth/login -H 'content-type: application/json' \
  -d '{"email":"demo@example.com","password":"demo-password-change-me"}' | jq -r .token)

# 2. Call the solar assistant service through the gateway
curl -s localhost:3000/api/inspections -H "authorization: Bearer $TOKEN"
curl -s localhost:3000/api/inspect -H "authorization: Bearer $TOKEN" \
  -H 'content-type: application/json' \
  -d '{"camera_id":"cam-01","line_id":"line-1","threshold":0.8,"image_base64":"..."}'

curl -s localhost:3000/health && curl -s localhost:3000/metrics
```

Every error has one shape: `{ "error": { "code", "message", "details?", "requestId" } }`.

## Configuration

All configuration is environment variables, validated at boot in `src/config/env.ts`
(the process refuses to start in production without a ≥32-char `JWT_SECRET` and a scrypt
demo-password hash). See [`.env.example`](.env.example) for the full list. Key ones:

| Variable | Default | Meaning |
|---|---|---|
| `PORT` | `3000` | Gateway port |
| `UPSTREAM_URL` | `http://localhost:8000` | FastAPI base URL (`http://api:8000` under compose) |
| `UPSTREAM_TIMEOUT_MS` | `30000` | Hard timeout per upstream call |
| `UPSTREAM_API_KEY` | _(unset)_ | Optional shared secret sent as `x-internal-api-key` |
| `JWT_SECRET` / `JWT_EXPIRES_IN` | dev-only / `1h` | Token signing |
| `DEMO_USER_EMAIL` / `DEMO_USER_PASSWORD_HASH` | demo user | Login credentials (scrypt hash only) |
| `RATE_LIMIT_CAPACITY` / `RATE_LIMIT_REFILL_PER_SECOND` | `20` / `1` | Token bucket burst / sustained rate |
| `CORS_ORIGINS` | _(none)_ | Comma-separated browser origins allowed |
| `METRICS_TOKEN` | _(unset)_ | If set, `/metrics` requires `x-metrics-token` |

Generate a password hash with `npm run hash-password -- 'your-password'`.

## Architecture

```
src/
  config/env.ts          validated environment → AppConfig (no process.env elsewhere)
  middleware/            requestId · requestLogger · auth · rateLimit · validate · errorHandler
  routes/                auth (login) · health (/health /ready /metrics) · proxy (/api/*) · status (/)
  services/              rateLimiter (token bucket) · upstream (proxy client) ·
                         metrics (histogram) · logger (JSON) · password (scrypt) · errors
  app.ts                 createApp(config) — wiring only, no port binding (testable)
  index.ts               server lifecycle + graceful shutdown (SIGTERM/SIGINT)
tests/                   vitest + supertest against a real mock-upstream HTTP server
```

### Decisions worth knowing

- **Token bucket, written from scratch** (`services/rateLimiter.ts`) instead of
  `express-rate-limit`: bursts up to capacity are fine (a camera sending a batch),
  the sustained rate is what protects the model service, and there is no fixed-window
  boundary double-burst. Keyed by authenticated user id, falling back to IP for login,
  which has its own stricter limiter against credential stuffing.
- **Validation is layered.** The gateway strictly validates what it owns (login body,
  body size/shape, known inspection fields like `threshold ∈ [0,1]` when present) and
  passes unknown fields through, so the Python schema can evolve without a gateway
  redeploy. FastAPI remains the authority on domain validation.
- **`/health` never calls the upstream** (liveness ≠ readiness); `/ready` does, with a
  2 s budget, so an upstream outage doesn't get a healthy gateway killed.
- **No log/metrics dependencies.** A ~40-line JSON logger and an in-process metrics
  registry (fixed latency buckets, Prometheus-shaped) keep the dependency surface small;
  both sit behind interfaces that pino / prom-client could replace later.
- **scrypt from `node:crypto`** for the demo password — no native bcrypt build step in
  the Alpine image. Login always runs the verify (even for a wrong email) so timing
  doesn't reveal which half failed.
- **Strict TypeScript** (`strict`, `noUncheckedIndexedAccess`, `exactOptionalPropertyTypes`),
  pinned dependency versions, multi-stage `node:20-alpine` Dockerfile running as non-root.

### Limitations (honest list)

- **Rate-limit and metrics state is in-memory / per-instance.** Correct for a single
  gateway replica (the compose deployment); horizontal scaling needs a shared store
  (Redis + atomic Lua refill/consume) and metrics aggregation (Prometheus scraping).
- **One demo user, no user store.** Login is intentionally a seam: swap `routes/auth.ts`
  for a database/IdP check and the rest of the gateway is unchanged. No refresh tokens,
  revocation, or RBAC yet — JWTs are short-lived (1 h) instead.
- **JSON proxying only.** Request bodies are parsed as JSON (5 MB cap, sized for a
  base64 frame); multipart image uploads would need a streaming raw-body path.
- **No retries or circuit breaker** on upstream calls — a failed inspection request
  fails fast with a mapped error rather than amplifying load on a struggling service.
  A breaker is the natural next step if the upstream gets flaky in production.
- **Metrics reset on restart** and `/metrics` is JSON, not Prometheus exposition format.

## Tests

```bash
npm test          # vitest + supertest, 20 tests
npm run typecheck
```

Coverage: login success/failure/validation, missing/invalid/expired JWT, burst-then-429
with `Retry-After`, token-bucket refill/cap/per-client isolation (unit), proxy forwarding
(method/path/query/body/request-id/internal key), pre-proxy validation, upstream
4xx/5xx/timeout/unreachable mapping, health/readiness (up and down), metrics counting,
metrics-token guard, status page, JSON 404. The upstream is a real local HTTP server,
not a mocked `fetch`, so timeout and connection-refused paths are genuinely exercised.
