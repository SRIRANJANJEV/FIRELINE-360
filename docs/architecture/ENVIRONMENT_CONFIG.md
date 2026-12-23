# Environment configuration standards

**Where settings live.**
- **Source:** `app/core/config.py` (pydantic-settings). It reads `backend/.env`, then the process environment (which wins).
- **Templates:** `.env.example` and `backend/.env.example`, kept identical. They list every variable with empty placeholders for secrets.

**Rules:**
- `.env` is never committed (`.gitignore`). Secrets are never printed, logged, returned by the API or written to audit rows.
- Every setting has a safe default for local development. A feature whose secret is missing degrades visibly (for example, FIRMS shows "not configured"); it never fails silently.
- Booleans are `true`/`false`. Lists are comma-separated. Paths are relative to `backend/` unless absolute.
- Tests set their own environment in `tests/conftest.py`: a temporary DB, a fake key, no network, rate limit off.

| Group | Variables | Notes |
|---|---|---|
| Core | `DATABASE_URL`, `API_PREFIX`, `DEBUG`, `ALLOWED_ORIGINS` | `ALLOWED_ORIGINS` must list exact origins in production |
| Data sources | `NASA_FIRMS_MAP_KEY` (secret), `FIRMS_LIVE_SOURCES`, `FIRMS_*_SECONDS`, `WEATHER_*_SECONDS` | Key rotation: `docs/NASA_FIRMS_CONFIGURATION.md` |
| Region | `REGION_NAME`, `REGION_BBOX`, `DEFAULT_LATITUDE/LONGITUDE` | |
| ML | `ML_MODEL_DIR` | Nilgiris artifacts only. BLACKOUT paths are fixed in `competition/blackout/data.py` |
| Assistant | `OLLAMA_*`, `AI_FALLBACK_*` (key is secret) | Cloud fallback off by default |
| Rate limiting | `RATE_LIMIT_ENABLED`, `RATE_LIMIT_PER_MINUTE` | |
| Platform | `PLATFORM_WRITES_ENABLED` | `false` makes incidents read-only |
| Identity | `AUTH_ACCESS_TTL_MINUTES`, `AUTH_REFRESH_TTL_DAYS`, `AUTH_MAX_FAILED_LOGINS`, `AUTH_LOCKOUT_MINUTES`, `AUTH_LOGIN_RATE_LIMIT`, `AUTH_SELF_REGISTRATION`, `AUTH_COOKIE_SECURE`, `AUTH_ACTIVATION_HOURS`, `AUTH_RESET_HOURS`, `AUTH_ENGINE_READS_PUBLIC` | No signing secret is needed (opaque tokens). Production: `AUTH_COOKIE_SECURE=true` behind HTTPS; keep `AUTH_ENGINE_READS_PUBLIC=false` and `AUTH_SELF_REGISTRATION=false` unless intended. `FIRELINE_BOOTSTRAP_PASSWORD` is only read once by the CLI for non-interactive provisioning and is never stored |

**Per environment:**

| Environment | Settings |
|---|---|
| Local | Defaults, SQLite, Ollama on localhost |
| Shared test | Separate `DATABASE_URL`; `PLATFORM_WRITES_ENABLED=true` only behind auth |
| Production | Postgres URL, exact CORS origins, `DEBUG=false`, secrets from the host's secret store, not files |
