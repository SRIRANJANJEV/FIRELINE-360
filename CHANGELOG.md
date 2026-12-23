# Changelog

All notable changes. Dates are UTC.

## [1.1.0-rc.2] - 2026-12-23 (error audit, ML Performance and System Health dashboards)

### Added
- **ML Performance dashboard** (`/ml-performance`, `GET /api/intel/ml/performance`).
  - Every metric is labelled by split: validation, temporal holdout, spatial holdout, baseline. Training fit and field validation show "Not evaluated" / "Insufficient evaluation data", never 0.
  - Charts: PR and ROC curves vs climatology, confusion matrix, calibration, threshold sweep, score distribution, permutation importance, per-year skill.
  - Model health, and monitoring of live inputs against training inputs for the same month.
- `tools/export_ml_evaluation.py`: writes `ml_evaluation/` curves only after reproducing the recorded test metrics exactly.
- **System Health dashboard** (`/system-health`, `GET /api/system/health-dashboard`).
  - Statuses: HEALTHY / DEGRADED / UNAVAILABLE / UNKNOWN, each from real checks.
  - Live probes: NASA FIRMS key status (no area transactions), Open-Meteo, Ollama.
  - Also: database integrity (read-only quick_check), backups, background tasks, and in-memory history.
- **Server-side place search** (`GET /api/intel/geo/search`): coordinates, then a built-in gazetteer, then OpenStreetMap Nominatim (rate-limited and cached).
  - Can be turned off with `GEOCODING_EXTERNAL_ENABLED`.
  - Results carry their source and whether they are inside the model region.
- Ollama inference tracking (last success, failure and timing; no text kept).

### Fixed
- **Location search:** crashed on any OpenStreetMap result (string coordinates), and was blocked by the production CSP.
  - Also fixed: a nested button, the dropdown hidden under the Layers panel, and a stale-response race.
  - Kotagiri added to quick locations.
- **Map:** warning when the selected place is outside the Nilgiris ML model region.
- **AI safety filter:** "There are no confirmed wildfires…" claims are now removed.
- **Dashboard:** grammar fix; the System tile links to System health.

### Tests
- 272 passing (16 new).

 - 2026-12-23 (field verification, concurrency fixes, validation tooling)

### Added
- **Incident field verification:** UNREVIEWED → UNDER REVIEW → FIELD VERIFIED / NOT VERIFIED, separate from the lifecycle.
  - Verdicts need `incidents.confirm` and a basis; FIELD VERIFIED needs field evidence.
  - Records reviewer and time; adds timeline and audit entries.
  - Shown in the UI panel and dialog, the list column and the incident report.
  - `POST /api/incidents/{id}/verification`. Migration v7.
- **Validation tools (read-only):** `tools/validate_nilgiris.py`, `tools/validate_blackout.py`, `tools/postgres_readiness.py`; reports in `docs/ml-validation/` and `docs/postgres-readiness/`.
- **Security:** file-permission self-check (`file_permissions`, authenticated System status only); owner-only backup files on POSIX; optional `BACKUP_SIGNING_KEY` (HMAC-signed manifests, checked by `verify-backup`).
- **Provider reliability:** permanent vs transient classification; `Retry-After` honoured (cap 60 s); permanent errors not retried.

### Fixed
- **Duplicate offline notes:** concurrent retries of the same offline note stored duplicates. Now a unique index (migration v8; pre-existing duplicates are kept and re-keyed, never deleted) plus an atomic insert.
- **Concurrent 500:** `GET /api/alerts` returned 500 when two first requests created notification preferences at once.
- **NASA API Monitor (contributed page):** read the API envelope incorrectly; type errors in `LocationSelector`, map provenance and monitor page.

### Security
- The live NASA FIRMS key was found in a draft document written by another contributor. It was redacted and the draft archived; **rotate the key**.

### Tests
- 256 passing (19 new). Production-like harness 34/34, including 20 concurrent clients.

## [Unreleased → folded into 1.1.0-rc.1] - rc.3 candidate (2026-12-23; version not bumped: container/Linux deployment not yet executed)

### Operations
- **Backup status:**
  - `maintenance.backup_status()` reads the backup manifests and never opens a database;
  - `GET /api/system/status` gains a `backups` block (file names and directory for platform admins only);
  - `cli backup-status [--max-age-hours]` exits 3 when there is no recent verified backup;
  - System status page gains a Backups card.
- **Logging:** uvicorn's server logs now go through the app's handler (pure JSON with `LOG_FORMAT=json`); uvicorn's access log is disabled because it recorded query strings, and the app middleware already logs every request without them.

### Deployment
- `deploy/linux/install.sh`: idempotent native installer for Ubuntu 22.04/24.04 (syntax-checked, **not run on a real host**).
- `deploy/linux/smoke_test.sh`: read-only deployment smoke test (`--tls`, `--behind-nginx`, `--api-only`); executed locally (18/18 and 16/16).
- `scripts/harden_permissions.ps1`: restricts `backend\data` and `backend\.env` on Windows; report-only unless run with `-Apply`.

### Tests
- 3 new tests (backup status and CLI exit codes, production HTTPS cookie/HSTS behaviour, uvicorn logging), 237 passing.
- Production-like Windows harness: 31/31 ([docs/rc3-evidence](docs/rc3-evidence)).

### Documentation
- RC3_DEPLOYMENT_VERIFICATION, OPERATIONS_RUNBOOK, DISASTER_RECOVERY_PLAN, PRODUCTION_SECURITY_CHECKLIST (with MFA plan and pen-test checklist), RELEASE_CERTIFICATION_REPORT.

## [1.0.0-rc.2] - 2026-12-23 (product transformation; controlled-pilot release candidate)

### Interface
- **Design system** (`frontend/src/design`):
  - tokens for dark (default) and light themes;
  - seven-tone status palette, always paired with icon and text;
  - components: buttons, status pills, kind tags, cards, page header, KPI, notices, form fields, dialog, menu, tabs, toasts, skeletons, empty/error states, freshness, sortable paginated table, chart card.
- **Shell:**
  - grouped, role-aware navigation, collapsible to an icon rail (automatic on tablets);
  - mobile drawer with focus trap;
  - breadcrumb, API status, theme switch, alert count, account menu.
- **Redesigned pages:** Command overview (real-data charts), operational map (full-bleed, clustering, full screen, detail panel), incidents and incident workspace (lifecycle stepper, confirmation dialog, tabs), satellite intelligence (search and date filters), resources, alerts (delivery channels), reports (sandboxed preview), BLACKOUT (measured / predicted / hypothetical tabs). All other pages use the design system through shared components.
- **New System status page** (`/system`).
- **Data fetching:** shared request cache with de-duplication and invalidation; polling pauses in hidden tabs; data stays visible while refreshing.
- **Errors and sessions:** plain-language API errors with request references; "Your session ended" notice.
- **Accessibility:** accessible names on all controls (24-route sweep: 0 unlabelled); one H1 per page; keyboard-operable tabs, menus and dialogs.

### Backend and security
- **Readiness:** public `/api/health/ready` no longer returns internal detail. The new authenticated `GET /api/system/status` provides readiness details, version, uptime, schema and ingestion, plus a security configuration block for platform administrators only.
- **Source status:** `/api/status/sources` now requires sign-in.
- **CSRF:** Origin check on `POST /api/auth/refresh` (defence in depth).
- **Tests:** 4 new tests (`tests/test_release_rc2.py`); the source-status test now asserts 401 when unauthenticated.

### Deployment
- **Docker (optional):**
  - `backend/Dockerfile`: non-root, readiness health check, single worker;
  - `deploy/docker/web.Dockerfile`: build + unprivileged nginx;
  - `docker-compose.yml`: unpublished API, named data volume, read-only filesystems, dropped capabilities, limits, restart policies;
  - `docker-compose.tls.yml`, `fireline.env.example`, `.dockerignore` files.
- **nginx:** shared security-header snippet included in every static location (fixes header loss on `/assets/` and `/sw.js` in the rc.1 Linux config); stricter CSP.
- **Docs:** `docs/PRODUCTION_DEPLOYMENT_GUIDE.md`, `docs/SECURITY_READINESS_REPORT.md`, `docs/DESIGN_SYSTEM.md`, `docs/PRODUCT_TRANSFORMATION_AUDIT.md`, `docs/PRODUCT_RELEASE_REPORT.md`, `docs/ui-review/`.
- **Development:** the Vite proxy target is configurable (`FIRELINE_API_PROXY`) and keeps the `Host` header.

### Unchanged
- Nilgiris and BLACKOUT engines, models, features and outputs. Schema v6. No new dependencies.

## [1.0.0-rc.1] - 2026-12-22 (controlled-pilot release candidate)

### Security
- **Passwords:** scrypt work factor raised to N=2^17 (OWASP minimum), with transparent rehash at the next login. Configurable via `AUTH_SCRYPT_N`.
- **Headers:** security headers on every response (`nosniff`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, `COOP`) and a CSP for API and HTML-report responses. Optional HSTS; `Cache-Control: no-store` on auth and user responses.
- **API docs** can be disabled (`EXPOSE_API_DOCS=false`).
- **Errors:** a global error handler returns a generic 500 with the request ID; details go only to the log.
- **Dev dependencies:** vite 4 → 8.4.5 and @vitejs/plugin-react 4 → 6.4.0, fixing a critical vite and a moderate esbuild advisory. `npm audit`: 0. Python OSV check: 0.
- **Map marker:** the label is HTML-escaped.

### Reliability
- **Readiness:** `GET /api/health/ready` checks database write, schema, disk, model and data (503 on critical failure). `/api/health` now returns 503 when the database is unusable.
- **Logs:** structured JSON logs (`LOG_FORMAT=json`) with request and user context; access log without query strings.
- **Shutdown:** graceful (20 s drain), and database connections close on exit.
- **SQLite:** foreign keys enforced and busy timeout added.
- **Model registry:** sync serialised (fixes a concurrent-request 500 found during the browser walkthrough).
- **Field sync:** proxy and server errors (5xx, 408, 429) are now transient and stay queued instead of being marked rejected. Rejected items get "Retry"; discarding asks for confirmation; the header shows "server unreachable". Found by an outage test.

### Data
- **Maintenance CLI** (`app.platform.cli`): `backup` (self-contained file plus a verified manifest), `verify-backup`, `restore` (safety backup, refuses while running, re-migrates), `integrity`, `prune-backups`, `retention` (dry run by default; the audit log and operational records are never pruned), `migrate`, `pull`, `refresh-alerts`.
- **Connections:** SQLite connections in maintenance and migration backups are explicitly closed (Python's context manager does not close them).

### Performance
- Route code-splitting: initial JS 1,082 kB → 297 kB (gzip 315 → 98 kB).
- Map canvas renderer.
- Model-artifact hash cache: `/api/intel/models` 67 → 10 ms.

### Deployment
- Windows: `scripts/backup.ps1`, `scripts/register_backup_task.ps1`, `scripts/verify_install.ps1`; graceful shutdown in `start_backend.ps1`.
- Linux: systemd service and timers, nginx configuration, `backend/.env.production.example`.
- `backend/requirements.lock` (exact pinned versions).
- Single version source: `app/version.py`.

### Documentation
- README; product overview; architecture; installation; deployment; user and admin guides; API; security; backup and recovery; models; data sources; limitations; performance; readiness; release notes, checklist and dependency inventory.

## [0.4.0] - 2026-12-22 (Prompt 4: operational application)
- **Operational map** with labelled layers.
- **Overview dashboard** built from real data.
- **Incident workspace** with structured resource assignment and suggestions shown separately.
- **Resource registry**, **alert centre** with de-duplication, **report centre** (6 types, HTML/CSV/JSON).
- **Offline field mode**, light/dark theme, accessibility improvements.
- Schema v6.

## [0.3.0] - 2026-12-22 (Prompt 3: unified intelligence)
- `/api/intel` envelope.
- **Ingestion framework:** validation, units, missing values, duplicates, retry.
- **Source inventory** and freshness.
- **Model registry** with controlled promotion.
- **Prediction monitoring** and geospatial utilities.
- Schema v5.

## [0.2.0] - 2026-12-22 (Prompt 2: identity and incidents)
- Authentication and sessions; 5-role RBAC; organisations and users.
- 8-stage incident lifecycle.
- Hash-chained, append-only audit.
- Schema v4.

## [0.1.0] - 2026-12-22 (Prompt 1: platform foundation)
- Platform layer, versioned migrations with backups, engine registry, 10-section navigation.
- Schema v3.

## Earlier
- Nilgiris ML engine v2.0.0.
- BLACKOUT competition engines v1/v2.
- Native Windows workflow (Docker removed).
