# API documentation

**Interactive reference.** `http://127.0.0.1:8000/docs` (OpenAPI; disabled in production with `EXPOSE_API_DOCS=false`). The machine-readable schema is at `/openapi.json`.

**Conventions** ([architecture/API_CONVENTIONS.md](architecture/API_CONVENTIONS.md)):
- **Base path:** `/api`.
- **Authentication:** `Authorization: Bearer <access token>`; refresh via the httpOnly cookie at `POST /api/auth/refresh`. Since rc.2 a refresh request whose `Origin` header is neither the API's own host nor in `ALLOWED_ORIGINS` is rejected with 403 (CSRF defence in depth).
- **Errors:** `{"detail": ...}`. A 500 returns `{"detail": "Internal server error", "request_id": "..."}`.
- **Times:** UTC ISO-8601 with `Z`.
- **Correlation:** every response carries `X-Request-ID`. Clients may send their own, matching `[A-Za-z0-9._-]{1,64}`.
- **Organisation isolation:** objects outside your organisation return 404.

## Endpoint groups

| Group | Endpoints | Permission |
|---|---|---|
| Health | `GET /api/health` (liveness), `GET /api/health/ready` (readiness: check names and ok/warn/fail only) | Public (no secrets, no internal detail) |
| System status (rc.2) | `GET /api/system/status`: readiness details, version, uptime, schema, runtime, last ingestion per feed; `security` block (configuration flags, never secrets) only for `platform.admin` | `engine.read` |
| Source status | `GET /api/status/sources`: source configuration and last pulls (never secret values) | Signed in (public until rc.1) |
| Auth | `POST /api/auth/login\|refresh\|logout\|register\|activate\|reset\|forgot`; `GET /api/auth/me`; `POST /api/auth/me/profile\|password`; `GET /api/auth/me/sessions`; `POST /api/auth/me/sessions/{id}/revoke` | Login rate-limited |
| Organisations | `GET/POST /api/orgs`, `GET/POST /api/orgs/{id}`, `POST /api/orgs/{id}/status` | `orgs.*`, `org.settings` |
| Users and roles | `GET/POST /api/users`, `GET /api/users/{id}`, `POST /api/users/{id}/role\|status\|reset-token`, `GET /api/roles` | `users.*` |
| Audit | `GET /api/audit`, `GET /api/audit/verify` | `audit.read`, `audit.verify` |
| Incidents | `GET/POST /api/incidents`, `GET /api/incidents/{id}`, `POST /api/incidents/{id}/status\|notes\|evidence\|assign`, `GET /api/incidents/meta/lifecycle` | `incidents.*` |
| Resources | `GET/POST /api/resources`, `GET/POST /api/resources/{id}`, `GET /api/incidents/{id}/resource-recommendations`, `GET/POST /api/incidents/{id}/assignments`, `POST /api/assignments/{id}/status`, `GET /api/assignments` | `resources.*` |
| Alerts | `GET /api/alerts`, `POST /api/alerts/refresh`, `POST /api/alerts/{id}/read\|acknowledge`, `POST /api/alerts/read-all`, `GET/POST /api/alerts/preferences` | Signed in |
| Reports | `GET /api/reports/catalog`, `GET /api/reports/generate/{incident\|environment\|risk\|simulation\|resources\|historical}?format=json\|csv\|html` | `engine.read` / `resources.read` |
| Intelligence | `/api/intel/catalog`, `sources`, `sources/{id}/run`, `observations/thermal\|history\|sensors`, `environment`, `environment/series`, `environment/blackout-terrain`, `nilgiris/status\|forecast\|forecast/point\|history`, `blackout/overview`, `models` (+ `validate\|approve\|retire`, `sync`), `predictions`, `monitoring`, `geo/*` | `engine.read`; ingestion `data.ingest`; models `models.manage` |
| Nilgiris engine (legacy routes) | `/api/fires*`, `/api/weather*`, `/api/risk/*`, `/api/dashboard/summary`, `/api/reports/summary`, `/api/reports/fires.csv`, `/api/assistant/chat` | `engine.read` (assistant: `assistant.use`) |
| BLACKOUT engine | `/api/blackout/status\|scenarios\|benchmark\|analysis`, `/api/blackout/{scenario}/{cutoff}?version=v1\|v2` | `engine.read` |

## Field-sync semantics

| Request | Behaviour |
|---|---|
| `POST /api/incidents/{id}/notes` with `client_ref` | Idempotent: the same key is applied once |
| `POST /api/incidents/{id}/status` with `expected_status` | 409 `{"detail": {"conflict": true, "message": ...}}` if the incident changed |

## Intelligence envelope

`/api/intel` responses carry `kind`, `quantity`, `model_version`, `data_as_of`, `freshness`, `provenance`, `uncertainty`, `limitations` and `data`. The engine's own payload is in `data`, unchanged.
