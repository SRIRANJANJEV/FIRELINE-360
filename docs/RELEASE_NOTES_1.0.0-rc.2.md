# FIRELINE 360 1.0.0-rc.2: release notes

**Channel:** release candidate for a controlled pilot.

**Not for production emergency operations.** See [READINESS_ASSESSMENT.md](READINESS_ASSESSMENT.md) and [SECURITY_READINESS_REPORT.md](SECURITY_READINESS_REPORT.md).

## Highlights

- **Redesigned interface** on a new design system:
  - dark command-centre theme (default) and a complete light theme;
  - grouped, role-aware navigation;
  - account menu, breadcrumb and API status in the top bar;
  - responsive from 375 px phones to 1920 px desktops.
- **Command overview:**
  - real-data charts (monthly detections, incidents by lifecycle stage), each with units, range, source and freshness;
  - panels for source health, model monitoring and recent activity.
- **Operational map:**
  - full-bleed, with layers and filters panel and full-screen mode;
  - grouping of dense detections (793 real detections tested), detail panel;
  - time windows up to 1 year, with explicit unavailable layers.
- **Incidents:**
  - lifecycle stepper;
  - confirmation dialog that requires a stated basis;
  - tabs for overview, timeline, evidence and resources;
  - suggestions visually separated from assignments.
- **BLACKOUT:** tabs separating the simulation workspace, **measured** evaluation, **hypothetical** resource policies and limitations; blind scenarios labelled "Unvalidated inference".
- **New System status page:** readiness, version, uptime, schema, feed ingestion, source freshness, model availability, and security configuration for administrators.
- **Reports:** sandboxed preview before export.
- **Alerts:** delivery channels shown honestly (only in-app is active).
- **Deployment:** optional Docker Compose path (images, nginx, TLS overlay), fixed nginx security-header inheritance, production deployment guide.

## Upgrade notes (from 1.0.0-rc.1)

1. Back up: `venv\Scripts\python.exe -m app.platform.cli backup --label pre-rc2`.
2. **No database migration:** the schema stays at v6, and no new Python or npm dependencies were added.
3. Frontend: `npm ci && npm run build` (or restart the dev server).
4. Linux nginx: install `deploy/nginx/fireline-security-headers.conf` into `/etc/nginx/snippets/` and replace the site config with the new `deploy/linux/nginx-fireline.conf`.
5. Clients that read `/api/health/ready` details or call `/api/status/sources` without a token must change (see below).

## Behaviour changes

| Change | Before | Now |
|---|---|---|
| `GET /api/health/ready` | Public, with `detail` per check | Public, `status` and `critical` only; details at `GET /api/system/status` (signed in, `engine.read`) |
| `GET /api/status/sources` | Public | Requires sign-in |
| `POST /api/auth/refresh` | Any origin | 403 when `Origin` is foreign (not the API host and not in `ALLOWED_ORIGINS`) |
| Vite dev proxy | `changeOrigin: true` | `changeOrigin: false` (keeps `Host`; required by the Origin check). New `FIRELINE_API_PROXY` variable for staging backends |
| Default theme | Followed the OS | Dark (an explicit choice is remembered) |
| Navigation | 10 numbered sections | 5 workflow groups; same pages and routes, plus `/system` |
| API error text in the UI | `HTTP 500: …` | Plain-language message; 5xx messages carry the request reference |

## Verification at release (actual results)

| Check | Result |
|---|---|
| Backend tests | **234 passed** (230 existing + 4 new), 1 warning (scikit-learn deprecation inside a calibration test) |
| Frontend | TypeScript OK; production build OK; the code-splitting warning is gone; initial JS 331 kB (109 kB gzip) |
| Browser route sweep (24 routes) | Every route renders an H1; 0 unlabelled controls; 0 error states; all API requests 200 |
| Workflows in browser (staging copy) | Sign-in/out, session restore (refresh), session-expired notice, dashboard, map with clustering, detection details, incident confirmation with basis, observer and field-operator restrictions (UI and API), resource views, report preview, alerts |
| Engines | Model SHA-256 unchanged (cal01 `4e4208d2`, transition `7e2dd7b0`, Nilgiris `794f0632`); no engine source file modified |
| Docker, Linux, TLS, PostgreSQL | **Not executed** (no Docker, WSL, nginx or PostgreSQL in the release environment) |
