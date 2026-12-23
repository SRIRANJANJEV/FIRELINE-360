# rc.3 deployment verification (2026-12-23)

**Goal of this round:** turn the 1.0.0-rc.2 controlled-pilot candidate into a *reproducibly deployable* candidate through **actual** deployment testing.

**Outcome:** that goal is only **partly** met. Container and Linux deployment could not be executed here. The version therefore stays **1.0.0-rc.2**; the changes from this round are listed as *Unreleased (rc.3 candidate)* in [CHANGELOG.md](../CHANGELOG.md). The bump to rc.3 should happen after section 5 has been run on a real Linux/Docker host.

**Environment:** Windows 11 Home, Python 3.13.17, Node 26.13.1, OpenSSL 3.5.9, Git Bash 5.3.

| Tool | Availability |
|---|---|
| Docker, Podman | **Not installed** |
| WSL | **Not installed** |
| nginx | **Not installed** |
| PostgreSQL | **Not installed** |
| shellcheck, hadolint | **Not installed** |

Nothing was installed to change that. Docker Desktop and WSL are system-level installs that need the owner's decision.

## 1. Status matrix

| Item | Implemented | Locally tested | Successfully deployed | Not tested |
|---|---|---|---|---|
| Backend Docker image (`backend/Dockerfile`) | Yes | Static only: paths exist; all 48 pinned packages have a Linux cp313 wheel on PyPI; build context emulated (no secrets, no venv) | **No** | Image build, run, health check, non-root, read-only filesystem |
| Web Docker image (`deploy/docker/web.Dockerfile`) | Yes | Static only: lock file contains the Alpine (musl) native binaries for rolldown, lightningcss and Tailwind oxide; build context emulated (no secrets, no node_modules) | **No** | Image build; nginx inside the container |
| Compose (`docker-compose.yml`, `.tls.yml`) | Yes | All environment variable names match backend settings | **No** | `docker compose config`, startup order, health-gated start, volume persistence, restart policy, limits |
| Linux systemd + nginx (`deploy/linux/*`) | Yes, plus a new `install.sh` | `bash -n` syntax check only | **No** | Everything on a real host |
| Deployment smoke test (`deploy/linux/smoke_test.sh`) | Yes (new) | **Yes**: 18/18 against the production build origin, 16/16 against the API process | Not on a deployed host | `--tls` and `--behind-nginx` modes |
| Production-like run on Windows (container flags, production settings, production build on one origin) | n/a | **Yes**: 31/31 harness steps (section 3) | n/a | |
| Graceful shutdown | Yes | **Yes** (Ctrl+Break on Windows; section 3) | No | SIGTERM under systemd and Docker |
| Persistence across restarts | Yes | **Yes** (data and sessions) | No | Docker named volume |
| Backup / verify / tamper / restore / restart | Yes | **Yes** | No | Docker variant of the commands; off-host copy |
| Migration of a historical database | Yes | **Yes** (oldest stored backup v0 → v6, all 9,904 FIRMS rows preserved) | No | |
| Backup status monitoring | **New** (API, CLI, UI) | **Yes** (tests and harness) | No | |
| JSON logs: only JSON, with request IDs, no secrets | **Fixed** this round | **Yes** (122 lines, 0 non-JSON, 0 secrets) | No | journald / Docker log drivers |
| HTTPS / TLS / HSTS / Secure cookie | Configuration yes | Application behaviour **yes** (test: Secure + HttpOnly + SameSite=Strict + path, HSTS header). TLS itself **no** | **No** | Certificates, redirects, real HTTPS |
| PostgreSQL | **No** | No | No | Everything (see section 6) |

## 2. Deployment audit: assumptions found

| # | Assumption | Status after this round |
|---|---|---|
| 1 | `requirements.lock`, frozen on Windows, installs in `python:3.13-slim` | **Checked against PyPI:** 48/48 have manylinux x86_64 cp313 (or pure-Python) wheels. Not built |
| 2 | `npm ci` succeeds in `node:22-alpine` | **Checked:** the lock file has `@rolldown/binding-linux-x64-musl`, `lightningcss-linux-x64-musl`, `@tailwindcss/oxide-linux-x64-musl`. Not built |
| 3 | No secrets enter images | **Checked by emulating `.dockerignore`:** backend context 84 files (only `requirements.lock` and `app/` are copied; the two example env files with empty values are in the context but not copied); web context 72 files; the FIRMS key appears in none. Not verified with `docker history` |
| 4 | Environment variables in templates are real settings | **Checked:** all keys in 5 templates map to the 45 settings (or are compose-only) |
| 5 | Runtime paths match the container mounts | **Checked** against every `BACKEND_DIR /` reference in the code |
| 6 | nginx config syntax and header behaviour | **Not checked** (no nginx) |
| 7 | Compose YAML is valid | **Not checked** (no Docker; no YAML parser installed) |
| 8 | uvicorn logs follow `LOG_FORMAT=json` | **Was false.** uvicorn's own startup and access lines were plain text, and its access log included query strings. **Fixed** (section 4) |
| 9 | Smoke checks are meaningful on an SPA origin | **Was false** for `/docs`: the SPA returns `index.html` with 200. The check now judges by content |
| 10 | Database files are protected on Windows | **False on this machine:** `backend\data` and `backend\.env` inherit "Authenticated Users: Modify". The script `scripts/harden_permissions.ps1` (report-only by default) is provided; **not applied** because it changes system security settings |
| 11 | An administrator can see whether backups are happening | **Was false. Fixed:** backup status in `/api/system/status`, `cli backup-status` (exit 3 when stale) and the System status page |
| 12 | A read-only integrity check never changes the database file | **False at file level** (section 7). Logical content unchanged (verified) |

## 3. Production-like local run (Windows): 31/31 steps passed

Harness: [rc3-evidence/prodlike_harness.py](rc3-evidence/prodlike_harness.py). Results: [rc3-evidence/prodlike-harness-results.json](rc3-evidence/prodlike-harness-results.json).

**Setup:**
- a disposable database in a scratch folder;
- uvicorn with the container's flags (`--workers 1 --proxy-headers --timeout-graceful-shutdown 20`);
- production settings: `LOG_FORMAT=json`, `EXPOSE_API_DOCS=false`, self-registration off, exact `ALLOWED_ORIGINS`;
- the production frontend build served on one origin with `/api` proxied, by `vite preview` standing in for nginx.

| Step | Result |
|---|---|
| First start on an empty database: migrations applied, readiness 200 | Pass (2.2 s) |
| First super admin via CLI (non-interactive) | Pass |
| Seed records through the API | Pass |
| Production build; same-origin serving; sign-in and cookie refresh through that origin | Pass |
| Smoke test via the production build origin | **18/18** ([output](rc3-evidence/smoke-production-build-origin.txt)) |
| Smoke test via the API directly (`--api-only`) | **16/16** ([output](rc3-evidence/smoke-api-direct.txt)) |
| Graceful shutdown under 6 concurrent clients | Pass: 24 requests completed with 200, 0 failed with an HTTP error, 6 refused after the listener closed; "shut down cleanly" logged; 0.4 s. Exit code 3 is the Windows default action for the re-raised Ctrl+Break after a clean drain |
| Restart: readiness, sessions still refresh, data present | Pass |
| Online backup while serving; verify; `backup-status` | Pass |
| Tampered backup rejected | Pass (exit 2) |
| Restore refused while the API runs | Pass (exit 2) |
| Restore with the API stopped; pre-restore safety backup created | Pass |
| Restart after restore; data equals the backup-time state; integrity OK | Pass |
| Migrate a copy of the **oldest stored backup** (`pre-platform`) to schema v6 | Pass: v1…v6 applied; 0 rows lost (fire_events 9,904 → 9,904); 12 new tables |
| Integrity and readiness on the migrated copy | Pass |
| Logs: only JSON, with request IDs | Pass: 122 JSON lines, **0 non-JSON**, 75 with a request ID |
| No secrets in logs (admin password, FIRMS key, bearer tokens) | Pass: 0 / 0 / 0 |

**First run:** 29/31. The two failures were smoke-test design issues (SPA checks against the bare API; a status-only `/docs` check on an SPA origin). The run also surfaced the plain-text uvicorn logs. All three were fixed, and the re-run passed 31/31.

## 4. Code changes this round (no UI redesign, no model changes)

| Change | Files | Tests |
|---|---|---|
| uvicorn server logs routed through the app handler (JSON when configured); uvicorn's own access log disabled (it logged query strings; the middleware already logs requests without them) | `app/core/observability.py` | `test_uvicorn_access_log_disabled_and_server_logs_routed`; harness log step |
| Backup status: `maintenance.backup_status()`; `/api/system/status` → `backups` (file names and directory only for platform admins); `cli backup-status [--max-age-hours]` with exit code 3 when there is no recent verified backup; Backups card on System status | `app/platform/maintenance.py`, `app/platform/cli.py`, `app/api/routes/health.py`, `frontend/src/pages/SystemStatusPage.tsx`, `platform.service.ts` | `test_backup_status_reported_and_cli_exit_codes`; harness |
| HTTPS settings take effect (Secure cookie attributes, HSTS) | (behaviour existed) | `test_production_https_settings_take_effect` |
| Deployment package | `deploy/linux/install.sh`, `deploy/linux/smoke_test.sh` (`--tls`, `--behind-nginx`, `--api-only`) | `bash -n`; smoke script executed locally |
| Windows permission hardening (report by default) | `scripts/harden_permissions.ps1` | Report mode run; **apply mode not run** |

## 5. Procedure to complete deployment verification on a real host (required before rc.3)

Use a disposable Ubuntu 24.04 LTS VM (2 vCPU / 4 GB), a test domain, and a **copy** of the artifacts.

1. **Docker path:**
   1. Install Docker Engine 24+.
   2. `cd deploy/docker && docker compose --env-file fireline.env config` must exit 0.
   3. `docker compose --env-file fireline.env build`, then `docker image inspect` and `docker history --no-trunc fireline360-backend:1.0.0-rc.2`: confirm no `.env` content and no secrets.
   4. `docker run --rm fireline360-backend:1.0.0-rc.2 id` must print uid 10001.
2. **Start:**
   1. `docker compose up -d`; `docker compose ps` must show `backend` **healthy** and `web` running.
   2. `deploy/linux/smoke_test.sh http://<host>:8080 --behind-nginx` must report 0 failures.
3. **Persistence:** create the admin and an incident; `docker compose down` (without `-v`), then `up -d`; the incident is still there.
4. **Graceful stop:** `docker compose stop backend` under load; logs show "shut down cleanly"; no 5xx errors.
5. **Backup and restore** using the Docker commands in [PRODUCTION_DEPLOYMENT_GUIDE.md](PRODUCTION_DEPLOYMENT_GUIDE.md) section 7. Confirm that state after restore equals backup time.
6. **TLS:** add certificates and `docker-compose.tls.yml`; `smoke_test.sh https://<domain> --tls --behind-nginx` must report 0 failures; check `Set-Cookie` has `Secure`.
7. **Native path:** on a fresh VM, `sudo DOMAIN=<domain> deploy/linux/install.sh`; then steps 2–6 with systemd (`systemctl restart fireline-backend`, `journalctl -u fireline-backend`).
8. **Upgrade and rollback rehearsal:** install rc.2, create data, install the next build, run the smoke test, roll back per the guide, run the smoke test again.
9. Record results in a copy of this file and only then set the version to 1.0.0-rc.3.

## 6. Database: SQLite limits and the PostgreSQL path

| SQLite (current) | Limit |
|---|---|
| Writers | One at a time (busy timeout 5 s); a single API worker is assumed |
| Scale | Fine for a pilot (measured p50 latency 2–57 ms on 9,904 detections); not for multiple hosts |
| Backup | Online backup API, verified manifests; recovery point = last backup; no point-in-time recovery |
| HA | None |

**PostgreSQL migration path** (not implemented; a production blocker beyond a single-instance pilot):
1. Verify all SQLAlchemy models and queries against PostgreSQL (CI job with a disposable Postgres).
2. Replace the SQLite-specific migrations with an Alembic baseline equal to schema v6.
3. Re-implement audit-log immutability with `BEFORE UPDATE/DELETE` triggers or rules, plus a restricted role.
4. Data copy tool (SQLite → PostgreSQL) with row-count and audit-chain verification.
5. `pg_dump` / `pg_restore` in the CLI and runbook; WAL archiving for point-in-time recovery.
6. Distributed rate limiting and alert throttling (e.g. Redis), then multiple API workers.

## 7. Real database: what happened and what was verified

- **Observed.** `backend/data/fireline_360.db` changed modification time to 2026-12-23 15:12:50 (local), and the leftover `fireline_360.db-wal` from 2026-12-22 disappeared.
- **Cause.** The `cli integrity` check run at the end of the previous round (rc.2 verification). This round I reproduced it twice on scratch copies in the same state (a WAL left behind, no `-shm`): `cli integrity` folds the WAL into the main file.
  - A trace shows the command opens **only read-only connections**. The exact SQLite trigger was not isolated: a plain read-only open in the same state did not fold the WAL.
  - The same consolidation happens whenever the API shuts down cleanly.
- **Verification.** The live database's full logical SQL dump is **identical** to the verified `release-rc1` backup: SHA-256 over 10,057 statements, and equal row counts in every table. No data changed.
- **Side files.** The read-only comparison used to verify the data (15:24 local) created the standard SQLite side files `fireline_360.db-shm` (32 KB) and `fireline_360.db-wal` (empty, 0 bytes) next to the database. The main file was not changed. The application creates these whenever it opens the database; they are harmless and were left in place.
- **Correction.** [PRODUCT_RELEASE_REPORT.md](PRODUCT_RELEASE_REPORT.md) said the real database "was never written". That is true for its content, not for the file. No other command in this round opened the real database except read-only copies of old backups (migration test) via the SQLite backup API.

## 8. Unresolved risks from this round

- **No container or Linux deployment executed.** Section 1's "Successfully deployed" column is empty.
- **No nginx execution.** The header-inheritance fix and the TLS configs are unverified.
- **Windows data folder is readable and writable by any local account** until `harden_permissions.ps1 -Apply` is run by the owner.
- **PostgreSQL and HA not implemented.**
