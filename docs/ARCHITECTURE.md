# Architecture (summary)

FIRELINE 360 is a modular monolith: one FastAPI backend and one React single-page application.

```
Browser (React 18 + TypeScript, Vite 8, Tailwind 4, Leaflet, Recharts; service worker for the app shell)
   │ same-origin /api (bearer access token in memory + httpOnly refresh cookie)
   ▼
nginx (prod: TLS, static files, proxy)  ──►  uvicorn / FastAPI (single worker)
   middleware: request ID + access log + security headers · rate limit (slowapi) · CORS · global error handler
   ├─ core/            settings (.env), database (SQLAlchemy; SQLite WAL, foreign keys, busy timeout), structured logging
   ├─ platform/        identity, RBAC, organisations, incidents, audit (hash-chained, append-only), migrations, maintenance, CLI
   ├─ intelligence/    /api/intel: ingestion framework, source inventory, environment, model registry, monitoring, geo
   ├─ operations/      resources & assignments, alerts, report generation
   ├─ api/routes/      engine HTTP adapters (FIRMS, weather, risk, reports summary, assistant, BLACKOUT)
   ├─ ENGINE Nilgiris  app/ml + services (ML model v2.0.0, heuristic indicator)   ← unchanged, read-only from platform
   └─ ENGINE BLACKOUT  app/competition/blackout (v1 ML, v2 ensemble)               ← unchanged, read-only from platform
Database: SQLite file (schema v6, versioned additive migrations with automatic pre-migration backups)
External: NASA FIRMS, Open-Meteo, OpenStreetMap tiles, local Ollama (optional)
```

**Key decisions:**

| Decision | Rationale |
|---|---|
| Modular monolith, single worker | One team; SQLite; in-process rate limiting and alert throttling. Scale-out requires PostgreSQL first |
| Engines isolated | The platform reads engine status and outputs; it never retrains or changes predictions (tested) |
| Opaque server-side sessions | Revocable; no signing secret to leak |
| Append-only, hash-chained audit | Tamper evidence; database triggers block edits |
| Human-in-the-loop | Confirmation, assignment and model promotion are human decisions, never automatic |

**Detailed documents in [architecture/](architecture/):**
- [ARCHITECTURE.md](architecture/ARCHITECTURE.md)
- [MODULE_BOUNDARIES.md](architecture/MODULE_BOUNDARIES.md)
- [API_CONVENTIONS.md](architecture/API_CONVENTIONS.md)
- [DATABASE_MIGRATIONS.md](architecture/DATABASE_MIGRATIONS.md)
- [ENVIRONMENT_CONFIG.md](architecture/ENVIRONMENT_CONFIG.md)
- [DEVELOPMENT_STANDARDS.md](architecture/DEVELOPMENT_STANDARDS.md)
- [IDENTITY_AND_ACCESS.md](architecture/IDENTITY_AND_ACCESS.md)
- [INTELLIGENCE_PLATFORM.md](architecture/INTELLIGENCE_PLATFORM.md)
- [OPERATIONS_AND_FRONTEND.md](architecture/OPERATIONS_AND_FRONTEND.md)
