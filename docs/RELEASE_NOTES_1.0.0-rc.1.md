# FIRELINE 360 1.0.0-rc.1: release notes

**Channel.** Release candidate for a controlled pilot. Not for production emergency operations (see [READINESS_ASSESSMENT.md](READINESS_ASSESSMENT.md)).

## Highlights

- **Complete operational application.**
  - **Monitoring:** live map and satellite intelligence.
  - **Forecasting:** Nilgiris model, plus model registry and monitoring.
  - **Simulation:** BLACKOUT engine.
  - **Operations:** incident command, resources, alerts, reports and an offline field mode.
- **Security hardening:** OWASP-level password hashing, security headers and CSP, dependency audit clean, generic errors with request IDs.
- **Reliability:** readiness checks, structured logs, graceful shutdown, verified backup and restore, integrity checks, retention policy.
- **Performance:** initial JavaScript cut by 72 %; API p50 2–57 ms on the real dataset.

## Upgrade notes (from any earlier build)

1. Back up first: `venv\Scripts\python.exe -m app.platform.cli backup --label pre-upgrade`.
2. Python dependencies are unchanged. Frontend: run `npm ci` (vite 8 needs Node 20.19+ or 22.12+).
3. Start the API. Migrations apply automatically (the schema is already v6 on this installation).
4. Users' password hashes upgrade automatically at their next login.
5. Optional new settings (see `.env.example`):
   - `LOG_FORMAT`, `LOG_LEVEL`
   - `EXPOSE_API_DOCS`, `HSTS_ENABLED`
   - `AUTH_SCRYPT_N`
   - `BACKUP_KEEP_DAYS`, `BACKUP_KEEP_MIN`

## Behaviour changes

- `GET /api/health` returns **503** (not 200 "degraded") when the database is unusable.
- Unhandled errors return `{"detail": "Internal server error", "request_id": ...}`.
- Field mode keeps updates queued on server errors (5xx) and offers Retry on rejections.

## Verification at release (actual results)

| Check | Result |
|---|---|
| Backend tests | 230 passed: auth/isolation 39, Nilgiris regression 30, BLACKOUT regression 60, offline 3 |
| Frontend | TypeScript OK; production build OK |
| Deployment smoke test (`start_backend.ps1`) | Healthy; all 6 readiness checks OK on the live database |
| Release backup | Created and verified |
| Offline field test (browser) | 2 updates queued across an outage and two reloads, then delivered exactly once |
| Secrets | 0 files outside `backend/.env` contain the FIRMS key |
