# FIRELINE 360 — Platform Architecture

Status as of 2026-12-22 (platform v2.0.0, schema v6). Identity & access: [IDENTITY_AND_ACCESS.md](IDENTITY_AND_ACCESS.md). Unified intelligence, ingestion, model registry and monitoring: [INTELLIGENCE_PLATFORM.md](INTELLIGENCE_PLATFORM.md). Operations workflows and frontend: [OPERATIONS_AND_FRONTEND.md](OPERATIONS_AND_FRONTEND.md). FIRELINE 360 is decision-support software. It is not certified or operationally validated for emergency response.

## 1. Style: modular monolith

There is one FastAPI process (`backend/app`) and one React single-page app (`frontend/src`), both running natively on Windows. There is no Docker and there are no microservices.

**Why a monolith:**
- The project has one team and one deployment target.
- SQLite is used locally, and the workload is light.
- Module boundaries (below) are enforced by package layout and tests rather than network hops. A module can be extracted later if load or ownership demands it.

```
frontend (React/TS/Vite/Tailwind/Leaflet/Recharts)
   │  /api/*  (Vite proxy in dev)
   ▼
backend/app/main.py ── middleware: RequestContext (X-Request-ID), SlowAPI rate limit, CORS
   ├── api/routes/*            Nilgiris + BLACKOUT HTTP adapters (existing)
   ├── platform/routes.py      /platform/*, /incidents, /audit (new)
   │
   ├── platform/               SHARED PLATFORM SERVICES (new)
   │     engines.py            read-only engine registry (stable interface to both engines)
   │     models.py             organisations, users, incidents, incident_events, audit_log, prediction_records
   │     migrations.py         versioned additive migrations + SQLite backup
   │     services.py           audit, incident lifecycle, prediction history
   │     schemas.py            validation contracts
   │     middleware.py         request context
   │     timeutil.py           UTC convention
   │
   ├── ENGINE A — Nilgiris     app/ml/*, app/services/{firms,weather,ingestion,heuristic_risk,backfill}_service, ml_models/
   ├── ENGINE B — BLACKOUT     app/competition/blackout/*, competition_models/, competition_outputs/
   ├── assistant               app/services/ai_assistant_service.py, ai_safety.py (Ollama first)
   └── core/                   config (env), database (engine/session/init_db), rate_limit
```

## 2. Capability map

| Capability | Where today | Maturity |
|---|---|---|
| Wildfire monitoring (FIRMS) | `services/firms_service`, `ingestion_service`, `/api/fires` | Working |
| Environmental intelligence | `services/weather_service`, `/api/weather` | Working |
| Risk assessment and forecasting | `services/heuristic_risk`, `app/ml/*`, `/api/risk` | Working (ML v2.0.0, validated) |
| Physics-based spread simulation | `competition/blackout/*`, `/api/blackout` | Working (competition grid only) |
| Geospatial intelligence | `services/geospatial_service`, Leaflet map | Basic |
| Incident management | `platform/*`, `/api/incidents` | Working: 8-stage lifecycle, evidence, timeline, RBAC |
| Resource coordination | BLACKOUT allocation policies; Resources page | Simulation only, with no live registry |
| Reporting | `/api/reports`, Reports page | Working |
| Historical analysis | `backfill_history`, History page | Working |
| Audit logging | `platform/services.audit`, `/api/audit` | Working: append-only triggers + hash chain |
| Authentication and authorisation | `platform/{security,auth,rbac,routes_identity}.py` | Working: scrypt, rotating opaque tokens, 5 roles, org isolation |
| Notifications | — | Not implemented |
| Monitoring | `/api/health`, `/api/status/sources`, `X-Response-Time-ms` | Basic |

## 3. Architectural problems identified (and status)

| # | Problem | Status |
|---|---|---|
| 1 | There is no authentication, user or organisation model. Every endpoint is open. | **Fixed in Prompt 2**: authentication, RBAC and organisation isolation. Engine reads require login unless `AUTH_ENGINE_READS_PUBLIC=true` |
| 2 | Schema is managed only by `create_all`, with no versioning and no backup before change. | Fixed: `schema_migrations` + additive migrations + automatic SQLite backup |
| 3 | No incident or audit domain. Only `ingestion_runs` audited data fetches. | Fixed (foundation) |
| 4 | Route modules import engine internals directly, and no stable interface describes the engines. | Read-only registry added (`platform/engines.py`); existing routes left as is |
| 5 | Naive `datetime.utcnow()` (deprecated) is used throughout. | Convention documented; `platform/timeutil.utcnow` for new code; legacy call sites unchanged (no behaviour change) |
| 6 | No request correlation. | Fixed: `X-Request-ID` and `X-Response-Time-ms` on every response; IDs stored in audit rows |
| 7 | Flat 9-item navigation with no product structure. | Fixed: 10 product sections, with existing routes unchanged |
| 8 | Prediction outputs are not persisted with model version. | `prediction_records` + `record_prediction` service added; wiring into engine endpoints deferred so that no prediction behaviour changes |
| 9 | Version strings are duplicated (`main.py` 1.1.0, `health.py`). | Open (low risk) |
| 10 | Leftover Docker-era files (`nginx/`, `backup/`, `readiness_validation.md`). | Open: they are inert; candidates for deletion after review |
| 11 | CORS allows only GET and POST. | Kept: the platform API uses POST for all writes (`/incidents/{id}/status`, `/notes`), so no change is needed |

## 4. Protected engines

Both engines are consumed only through their existing HTTP routes and the read-only registry. The platform layer never imports training code, never writes artifacts and never alters feature order or predictions. This is enforced by `test_engine_registry_is_read_only_wrapper` and by the unchanged engine regression suites (Nilgiris and BLACKOUT tests in `backend/tests/`).

See also:
- [MODULE_BOUNDARIES.md](MODULE_BOUNDARIES.md)
- [API_CONVENTIONS.md](API_CONVENTIONS.md)
- [DATABASE_MIGRATIONS.md](DATABASE_MIGRATIONS.md)
- [ENVIRONMENT_CONFIG.md](ENVIRONMENT_CONFIG.md)
- [DEVELOPMENT_STANDARDS.md](DEVELOPMENT_STANDARDS.md)
