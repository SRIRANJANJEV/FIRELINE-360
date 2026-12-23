# Product release report: FIRELINE 360 1.0.0-rc.2

**Date:** 2026-12-23
**Status:** verified release candidate for a **controlled pilot**.

**Not production-ready.** The production blockers are in section 11. No certification, penetration test, emergency-service readiness or validated containment effectiveness is claimed.

## 1. What changed

This was an evolution, not a rewrite.
- All existing pages, routes, APIs, engines and data were preserved.
- The work began with a non-destructive audit ([PRODUCT_TRANSFORMATION_AUDIT.md](PRODUCT_TRANSFORMATION_AUDIT.md)).
- The changes:
  - a design system;
  - a new application shell;
  - redesigned key pages;
  - a System status page;
  - three backend security fixes;
  - an optional Docker deployment;
  - production, security and design documentation.

## 2. Pages redesigned

| Page | Changes |
|---|---|
| Sign-in | Two-panel layout, labelled fields, show/hide password, "Your session ended" notice |
| Shell | Grouped role-aware navigation, collapsible rail (auto on tablets), mobile drawer, breadcrumb, API status, theme, alerts, account menu |
| Command overview | 6 KPIs with drill-down; monthly detection chart (12 mo / 36 mo / 10 y); incidents-by-stage chart; conditions; recent activity; risk forecast; BLACKOUT summary; alerts; source health; model monitoring; resources; audit activity. All real data, with units, ranges, sources and freshness |
| Operational map | Full-bleed map; layers & filters panel; 24 h – 1 y windows; clustering; full screen; zoom to region; detail panel; unavailable layers stated; solid overlays |
| Satellite intelligence | Tabs by data kind; search, confidence and date filters; sortable paginated table; detection dialog with "open incident"; forecasts run only on request |
| Incidents | KPIs by stage; filterable sortable directory; "Declare incident" dialog with validation |
| Incident workspace | Header with status, severity, human-confirmed badge; lifecycle stepper; role-filtered actions; confirmation dialog requiring a basis; tabs (overview, timeline, evidence, resources); assignments separate from dashed "suggestion · not a decision" box |
| Resources | KPIs; sortable directory; detail with reported position and history; "Register resource" dialog with validation; simulation units clearly separated |
| Alerts | All/unread, type filter, read/acknowledge, preferences, delivery channels (in-app active; email/SMS/push *not configured*) |
| Reports | Report cards with parameters, sandboxed preview, export HTML/CSV/JSON |
| BLACKOUT | Tabs: simulation workspace (prediction / unvalidated inference labels), measured evaluation, hypothetical resource policies, limitations |
| System status (new) | Readiness checks, version, uptime, schema, runtime, feed ingestion, source freshness, model availability, security configuration (platform admins) |
| All other pages | Design-system shell, headers, cards, notices, states and tables through the shared components; titles aligned with navigation; all controls labelled |

## 3. Components created

`frontend/src/design`:

| Group | Components |
|---|---|
| Primitives | `Button`, `IconButton`, `ButtonLink`, `StatusPill`, `Badge`, `KindTag`, `Card`, `PageHeader`, `Kpi`, `Notice`, `DescList`, `Divider` |
| States | `Skeleton`, `LoadingState`, `EmptyState`, `ErrorState`, `Freshness`, `AsyncBlock` |
| Forms | `Field`, `Input`, `Select`, `Textarea`, `Checkbox`, `Segmented` |
| Overlays | `Dialog`, `Menu`/`MenuItem`, `Tabs`, `ToastProvider`/`useToast`, `useFocusTrap` |
| Data | `DataTable`, `ChartCard`, `CHART` |

Domain components in `components/status.tsx`:
- `StatusBadge`, `SeverityPill`, `AlertSeverityPill`, `ResourceStatusPill`;
- `LifecycleStepper`.

Tokens are in `index.css`. Reference: [DESIGN_SYSTEM.md](DESIGN_SYSTEM.md).

**Frontend engineering:**
- **Requests:** a shared request cache with de-duplication and invalidation. Polling pauses in hidden tabs, and data stays visible while refreshing.
- **Errors:** plain-language API errors carrying request references.
- **Sessions:** cache cleared on sign-out and session loss.
- **Bundles:** the `IncidentCommandPage` bundle-splitting defect is fixed.

**No new dependencies.**

## 4. Backend changes

| Change | Files |
|---|---|
| Public `/api/health/ready` returns states only; new authenticated `GET /api/system/status` (details, version, uptime, schema, runtime, ingestion; security flags for `platform.admin`) | `app/api/routes/health.py` |
| `/api/status/sources` requires sign-in | `app/api/routes/health.py` |
| Origin check on cookie refresh | `app/platform/routes_identity.py` |
| Version 1.0.0-rc.2 | `app/version.py`, `frontend/package.json`, `frontend/src/version.ts` |
| Tests: 4 new, 1 adapted (unauthenticated source status now asserts 401) | `tests/test_release_rc2.py`, `tests/test_health.py`, `tests/test_hardening.py` (version constant) |

**Unchanged:**
- no schema change (v6);
- no migrations;
- no engine, model or feature change.

## 5. Security improvements

The [security readiness report](SECURITY_READINESS_REPORT.md) covers:
- **Fixes:** readiness detail leak, public source status, refresh CSRF defence, nginx header inheritance, sandboxed report preview, cache clearing, session-expiry notice, accessible names.
- **Re-checked:** the unauthenticated probe of all 107 API operations (99 return 401; the rest are health and auth entry points); role checks in UI and API (observer and field operator).
- **Remaining risks:**
  - high: no penetration test, no MFA;
  - medium: unencrypted offline copy, in-process rate limit.

## 6. Deployment improvements

| Item | Status |
|---|---|
| Docker: backend image (non-root, readiness health check), web image (build + unprivileged nginx), compose (unpublished API, named volume, read-only filesystems, cap_drop, limits, restart, log rotation), TLS overlay, env template, `.dockerignore` | Written, statically reviewed. **Not executed:** no Docker engine; compose YAML not machine-validated |
| nginx header snippet + Linux site update | Written. **Not executed** |
| [PRODUCTION_DEPLOYMENT_GUIDE.md](PRODUCTION_DEPLOYMENT_GUIDE.md): prerequisites, DNS/TLS, configuration, verification commands, backup/restore (native and Docker), upgrades, rollback, graceful restart, database strategy, monitoring, troubleshooting | Written |
| Windows native scripts | **Executed** in rc.1; `verify_install.ps1` adapted to the new readiness format |
| PostgreSQL | **Not implemented.** Documented as a blocker for anything beyond a single-instance pilot |

## 7. Tests executed

| Test | Result |
|---|---|
| Backend suite, before changes | 230 passed, 1 warning |
| Backend suite, after changes | **234 passed**, 1 warning (scikit-learn `C` deprecation in a calibration test), 0 failed |
| Frontend `tsc --noEmit` | Pass (before and after) |
| Production build | Pass. Before: one code-splitting warning; after: none. Initial JS 297 → 331 kB (98 → 109 kB gzip), because the shell and design system are in the initial chunk |
| Unauthenticated probe of 107 API operations | 99 × 401; public only as listed in the security report |
| Role checks via API (staging) | Observer: audit 403, status change 403, create incident 403, system status 200 without security block. Field operator: unassigned incident 404, users 403 |
| Engine integrity | SHA-256 unchanged: cal01 `4e4208d2`, transition `7e2dd7b0`, Nilgiris `794f0632`; no engine source modified |

**Tests passed:** all of the above.

**Tests failed:** none.

**Not run:**
- container, Linux, TLS, PostgreSQL, upgrade/rollback and restore on a real host;
- load testing;
- a third-party accessibility audit.

## 8. Visual and workflow QA

**Setup:** browser QA used the real backend on a **staging copy** of the real database. The copy holds the 9,904 real FIRMS detections, plus labelled `[QA]` users, incidents and resources created only in the copy. The real database was never written. *Correction (2026-12-23, see [RC3_DEPLOYMENT_VERIFICATION.md](RC3_DEPLOYMENT_VERIFICATION.md) §7): its content was never changed, but a read-only `cli integrity` check folded a leftover WAL file into the database file, changing the file itself; the logical content was verified identical to the release-rc1 backup.*

**Workflows checked in the browser:**

| Workflow | Result |
|---|---|
| Sign-in / sign-out | Pass |
| Session restore via the refresh cookie through the dev proxy (new Origin check) | Pass |
| Server-side session revocation → "Your session ended" | Pass |
| Dashboard on real data | Pass |
| Map | Clustering of 793 real detections, cluster drill-down, detail panel |
| Satellite intelligence | Pass |
| Incident confirmation | Confirm button disabled until a basis is entered; confirmation recorded with name, timeline and toast |
| Observer role | Navigation hides restricted items; direct URL shows "Not available to your role"; no status actions |
| Resources | Pass |
| Report preview | Initially unreadable (dark scheme inherited); **fixed** and re-verified |
| Alerts | Pass |
| System status | Pass |
| Token refresh | Many silent refreshes across reloads |

**Offline field workflow:** the field store and sync logic are unchanged since the rc.1 browser outage test (queue survived an outage and two reloads, then synced each item once). In rc.2 the Field page was only render-checked.

**Automated 24-route sweep:**
- an H1 on every route;
- 0 unlabelled controls (13 fixed during the sweep);
- 0 error states;
- 0 horizontal overflow;
- all API calls 200.

The remaining console errors were from earlier dev-server reloads only.

**Viewports and themes** (screenshots in [ui-review/](ui-review/README.md)):

| Viewport | Theme |
|---|---|
| 1920×1080 | Dark |
| 1366×768 | Dark and light |
| 768×1024 | Dark |
| 375×812 | Light |

**Nine visual defects** were found and fixed. They are listed in the UI review README, and include:
- map overlays covered by Leaflet panes;
- crushed card titles on mobile;
- the report preview contrast problem;
- tablet sidebar width;
- stepper truncation.

## 9. Known limitations

- Unchanged from [LIMITATIONS.md](LIMITATIONS.md):
  - satellite detections are unverified;
  - the Nilgiris model predicts detection, not fire, with modest skill;
  - BLACKOUT blind performance is unknown and it is not georeferenced;
  - no terrain or fuel data;
  - no GPS;
  - in-app notifications only;
  - single worker on SQLite;
  - recovery point is the last backup.
- **Shared engine data** (FIRMS, weather, forecasts, BLACKOUT) is platform-wide, not organisation-isolated, by design.
- **QA coverage:** Chromium only, no real devices; the dark theme was not captured at 375 px and the light theme not at 768 or 1920.
- **Initial bundle** grew by 11 kB gzip.

## 10. Exact commands to run the application (Windows, development or single-machine pilot)

From `E:\FIRELINE-360`:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start_fireline.ps1
```

**First administrator** (once; run in `backend`):

```powershell
venv\Scripts\python.exe -m app.platform.cli create-superadmin --email you@example.org --name "Your Name"
```

**Verify:**

```powershell
powershell -ExecutionPolicy Bypass -File scripts\verify_install.ps1
```

**Tests:**

```powershell
cd backend; venv\Scripts\python.exe -m pytest -q
```

```powershell
cd frontend; npx tsc --noEmit; npm run build
```

Then open http://localhost:5173 and check Platform → System status.

## 11. Exact steps to deploy it

Follow [PRODUCTION_DEPLOYMENT_GUIDE.md](PRODUCTION_DEPLOYMENT_GUIDE.md). In short:

1. Provision a Linux host, a DNS name and a TLS certificate; open only 80/443.
2. Copy the release and the four artifact directories (`backend/ml_models`, `backend/competition_models`, `backend/competition_outputs`, `backend/data/competition`).
3. **Docker:**
   ```bash
   cd deploy/docker && cp fireline.env.example fireline.env && chmod 600 fireline.env
   # edit fireline.env, then:
   docker compose --env-file fireline.env -f docker-compose.yml -f docker-compose.tls.yml up -d --build
   ```
   **Native:** the systemd, nginx and snippet steps in the guide.
4. Create the super admin: `cli create-superadmin`.
5. Run the verification commands in guide section 6 and check System status.
6. Schedule backups, copy them off-host, and rehearse a restore on staging.

## 12. Remaining production blockers

1. Independent penetration test; MFA or SSO.
2. PostgreSQL migration, multiple workers, high availability (not implemented).
3. Real deployment rehearsal: Docker, Linux, TLS, restore, upgrade and rollback on a staging host. **None was executed in the release environment.**
4. Notification delivery (email/SMS/push) with delivery tracking.
5. Field validation of forecasts and alerts against ground-truth fire reports.
6. Monitoring and on-call; governance and data-sharing agreements.
7. Version control and CI: the project is still not a git repository. Nothing was committed or pushed.
