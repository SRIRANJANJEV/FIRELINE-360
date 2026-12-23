# Product transformation audit (Master Prompt 6, Phase 0)

**Date:** 2026-12-23
**Baseline:** 1.0.0-rc.1
**Method:** non-destructive.
- Source read; tests and build run.
- Every API operation probed unauthenticated against a throwaway database.
- The UI was inspected in a browser against a **staging copy** of the real database. The copy was made with the SQLite backup API; it holds labelled `[QA]` users, incidents and resources. The real database was opened read-only.

## 1. Baseline results (before any change)

| Check | Result |
|---|---|
| Backend tests | **230 passed**, 1 warning (scikit-learn `C` deprecation inside a calibration test) |
| `tsc --noEmit` | Pass |
| Production build | Pass. Initial JS 297 kB (98 kB gzip). Warning: `IncidentCommandPage` is lazy-loaded *and* statically imported by 5 pages, so it is never split |
| Unauthenticated probe of all **107** API operations | 99 → 401. Public by design: `/api/health`, `/api/health/ready`, `/api/status/sources`, and the 5 auth entry points (login, register [disabled by default, approval-gated], activate, reset, forgot) |
| Real database (`backend/data/fireline_360.db`) | **Holds real project data:** 9,904 FIRMS detections, 68 ingestion runs, schema v6. No users, incidents or resources yet (the owner has not created the first super admin). **Never reset or written by this work** |
| Docker / PostgreSQL / WSL on this machine | **Not installed.** Container and PostgreSQL paths can be written and statically checked here, but **not executed** |

## 2. Existing architecture

**Backend.** FastAPI modular monolith (`backend/app`):
- **`platform`:** identity, sessions, RBAC (5 roles / 25 permissions), organisations, incidents, hash-chained audit, migrations v1–v6, maintenance CLI.
- **`intelligence`:** the `/api/intel` envelope, ingestion, source inventory, model registry, monitoring.
- **`operations`:** resources, assignments, alerts, reports.
- **Engines:** Nilgiris ML (`app/ml`), and BLACKOUT (`app/competition/blackout`), which is independent.

**Database.** SQLite with WAL, foreign keys and a busy timeout. Single worker.

**Frontend.** React 18, TypeScript, Vite 8, Tailwind 4, React Router 7, Leaflet, Recharts, axios.
- 25 pages, 9 service modules, 1 shared UI file (`components/ui.tsx`, 109 lines).
- Theme: Tailwind grey palette, remapped for light mode in `index.css`.

**Authentication.**
- Access token in memory, rotating httpOnly refresh cookie.
- One silent refresh on 401, then return to login.

**Deployment.**
- **Windows:** native scripts (start, backup, scheduled backup, verify).
- **Linux:** systemd units and an nginx site, documented but not executed.
- **Legacy:** `nginx/nginx.conf` at the repository root is left over from the removed Docker setup (`upstream backend:8000`, no TLS) and is unused.

## 3. Existing functional features (preserve)

| Area | Features |
|---|---|
| Monitoring | Overview dashboard, operational map (layers, legend, map-view filter), satellite intelligence, detection feed |
| Analysis | Historical analysis, AI assistant (local Ollama) |
| Forecasting | Nilgiris risk forecast, models and monitoring |
| Simulation | BLACKOUT workspace |
| Incident command | Incident lifecycle: 8 states, evidence, notes, timeline, human confirmation |
| Field | Offline field mode |
| Operations | Resources and assignments, with suggestions kept separate. Alert centre (preferences, read/acknowledge). Reports (6 types, HTML/CSV/JSON) |
| Data | Data sources |
| Administration | Platform & audit, organisations, users (invite/activate), roles matrix, account (sessions, password) |

## 4. UI/UX weaknesses (observed in the browser; before screenshots in `docs/ui-review/before/`)

1. **No design system.**
   - Colours are raw Tailwind greys and orange, with ad-hoc per-page classes (`bg-gray-800`, `bg-orange-700`…).
   - Status colours are defined three different ways (`ConfidenceBadge`, `FreshnessBadge`, per-page maps).
   - The only primitives are Panel, Stat, Notice, Empty and ErrorBox. There are no buttons, inputs, tables, dialogs or skeletons as components.
2. **Shell.**
   - A flat 22-link sidebar with numbered section titles ("1. OVERVIEW").
   - The top bar crowds a tagline, status text, theme, bell, name, role and organisation.
   - No user menu, and no organisation context besides text.
   - On mobile the sidebar is pushed inline rather than drawn as an overlay.
3. **Typography.** Page titles are 30 px bold, which is oversized for a dense operations tool. Section headings, card titles and labels vary between pages.
4. **Dashboard.**
   - Text-heavy cards; no charts or trend for detections.
   - No source-health or model-monitoring summary.
   - The stale conditions card is good, but the rest has no consistent freshness signal.
5. **Map.**
   - The layer panel is stacked above the map, so at 1366×768 the map starts below the fold.
   - No full-screen mode and no detail panel.
   - Markers aren't clustered (the canvas renderer helps, but dense clusters overlap).
6. **Tables.** Wrapped 3-line ID and date cells, no sticky headers, no pagination on long lists (detections and audit).
7. **BLACKOUT page.** The page header is the competition title. The page mixes measured evaluation, predictions and hypothetical policy results in one long scroll; they are labelled, but not visually separated.
8. **States.** Text-only "Loading…" (no skeletons). Error boxes show raw `HTTP 500: …`. When a session expires the user is returned to login with no explanation.
9. **Consistency.** Buttons, selects and inputs are styled inline per page; focus rings are global only.
10. **Missing pages.**
    - There is no system status page: readiness checks, versions and last ingestion live in different places.
    - Admin pages exist but have no overview.

## 5. Security and reliability gaps

| Gap | Severity | Plan |
|---|---|---|
| nginx `add_header` not inherited into `location /assets/` and `/sw.js`, so security headers are missing on those responses | Medium (hardening) | Move headers to a shared include used by every location |
| `/api/health/ready` is public and returns check details (disk free MiB, model and key presence) | Low | Keep the public status code, but return details only to authenticated `platform.admin` users. Proxies and orchestrators only need the code |
| Session expiry is silent in the UI | Low (UX/safety) | Show a "session expired, sign in again" message; keep the offline queue |
| Shared engine data (FIRMS, weather, forecasts, BLACKOUT) is platform-wide, not organisation-isolated | Documentation | Label it "shared platform data" in the UI and docs. Organisation isolation applies to incidents, resources, assignments, alerts, users and audit |
| CSRF relies on SameSite=Strict plus the path-scoped cookie | Accepted (documented) | Add an `Origin` check on the cookie-authenticated endpoints (refresh, logout) as defence in depth |
| Report exports are fetched through authenticated blob downloads; HTML reports carry a CSP | OK | Check `Content-Disposition` and `nosniff` |
| No penetration test, no MFA | External | Remains a production blocker |

## 6. Deployment gaps

1. **Docker.** No container path (removed earlier by design). Master Prompt 6 asks for one, so it will be added as an **optional** path. The native Windows workflow stays the default, and no runtime code will depend on Docker.
2. **Untested here.** Docker, PostgreSQL and Linux deployment cannot be executed on this machine. They will be marked **"written, statically validated, not executed"**.
3. **PostgreSQL.**
   - Not implemented: the migrations, audit triggers and backups are SQLite-specific.
   - For the intended controlled single-instance pilot, SQLite remains appropriate, with its limits documented.
   - A tested PostgreSQL path is a **blocker for multi-instance or HA production**. It will not be claimed.
4. **Stale and legacy docs.** `docs/health-checks.md` describes old responses. Root `nginx/nginx.conf` is legacy. Both will be marked or replaced, after reading.

## 7. Regression risks

| Risk | Mitigation |
|---|---|
| Restyling 25 pages could break flows | Change styling through tokens and shared components; keep page logic and API calls; run tsc, build and route smoke tests after each batch |
| Theme token changes could affect the map, charts and offline field page | Visual QA in both themes at 4 viewports |
| Shell changes could break role-aware navigation | Navigation stays driven by `user.permissions` from `/api/auth/me`; check with observer, field operator and analyst accounts |
| Backend changes (readiness detail, Origin check) | New tests; full suite before and after |
| Engines | No engine, model, feature or artifact change. Model hashes re-checked at the end |

## 8. Prioritised implementation plan

| Priority | Work |
|---|---|
| P0 | Design tokens (dark default + light), typography/spacing/radius scale, status palette with icon+text |
| P0 | Component library: Button, IconButton, Input/Select/Textarea/Field, Badge/StatusPill, Card/Panel, PageHeader, Table, Tabs, Dialog, Skeleton, EmptyState, ErrorState, Toast, KPI, ChartCard, DataFreshness |
| P1 | App shell: collapsible grouped sidebar, mobile drawer, top bar (search-free), organisation context, notifications, theme, user menu, session-expired notice |
| P1 | Dashboard rebuilt with real data: detection trend, incidents by status, conditions, forecast summary, resources, source health, model monitoring, recent activity |
| P1 | Map: map-first layout with collapsible layer/legend panel, full-screen toggle, detail panel, client-side clustering of dense detections |
| P2 | Restyle every other page with the shared components. BLACKOUT split into Measured / Predicted / Hypothetical tabs |
| P2 | New System status page (`/system`) from the readiness, platform-info, source and monitoring APIs |
| P2 | Backend: readiness details gated, Origin check, tests |
| P3 | Docker (backend image, nginx and frontend image, compose with volumes, health checks, limits); nginx header fix; production guide; security readiness report |
| P3 | Visual QA at 1920×1080, 1366×768, 768×1024, 375×812 in both themes; screenshots in `docs/ui-review/`; release report |
