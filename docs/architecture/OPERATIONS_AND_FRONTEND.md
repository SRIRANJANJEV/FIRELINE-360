# Operations workflows and frontend (Prompt 4)

Status as of 2026-12-22 (schema v6). Backend: `backend/app/operations/`. Frontend: `frontend/src/`.

## 1. Navigation (permission-aware)

| # | Section | Pages |
|---|---|---|
| 1 | Overview | Operational overview `/dashboard`; Alert centre `/alerts` |
| 2 | Live Monitoring | Operational map `/map`; Satellite intelligence `/intel/satellite`; Detection feed `/fires` |
| 3 | Fire Intelligence | Historical analysis `/history`; AI assistant `/assistant` |
| 4 | Risk Forecasting | Risk & ML forecast `/risk`; Models & monitoring `/intel/models` |
| 5 | Simulation | Simulation workspace `/blackout` |
| 6 | Incident Command | Incidents `/incidents`, workspace `/incidents/:id`; Field mode `/field` |
| 7 | Resource Management | Resources `/resources` |
| 8 | Environmental Intelligence | Conditions & trends `/intel/environment`; Weather `/weather`; Data sources `/intel/sources` |
| 9 | Reports | Report centre + regional summary `/reports` |
| 10 | Administration | Platform & audit, Organisations, Users, Roles, My account |

**How permissions apply:**
- Links a role cannot use are hidden.
- Routes show a "not available to your role" page.
- The API enforces the same permission on every request; the frontend is never the security boundary.

## 2. User workflows

1. **Satellite detection → investigation.** On the map, select a thermal anomaly (labelled *unverified*), then "Open an incident from this observation". The incident form is pre-filled as a **draft** with source `satellite_detection` and the detection reference. From there: triage, confirmation by authorised personnel with a stated basis, assignment of a responsible operator, and the timeline.
2. **Resource dispatch.** In the incident workspace, open "Show algorithmic suggestions":
   - available resources are ranked by straight-line distance, with a travel estimate only when a speed is recorded;
   - the panel is labelled *not a decision*;
   - "Assign (my decision)" stores a human assignment, keeping the suggestion only as context;
   - the assignment then moves assigned → en route → on scene → released, which returns the resource to available;
   - every step is audited, written to the incident timeline and raised as an alert.
3. **Field operation, including offline.** In Field mode (mobile layout):
   - the synchronised copy of the user's incidents shows when it was synchronised;
   - drafts are saved on the device;
   - observations and status changes are queued;
   - Sync sends notes with an idempotency key (`client_ref`) and status changes with `expected_status`;
   - if the incident changed meanwhile, the server answers 409 and the item becomes a **conflict** the user discards or re-applies;
   - when the server cannot be reached at start-up, the login page offers the offline copy, read-only plus queueing;
   - sign-out clears the copy.
4. **Situational awareness.** The overview shows incidents, thermal observations (24 h), conditions, the last recorded forecast, alerts, resources, simulation status, data freshness, models and system health. Each card handles loading, error, empty and stale states.
5. **Reporting.** The report centre or the incident workspace downloads HTML (printable), CSV or JSON. Report types are incident, environment, risk, simulation, resources and historical. Each report lists its sources, generation time, model versions and limitations. Missing data gives an explanation (404), never invented content.
6. **Alerts.**
   - Satellite detections are grouped per ~5 km cluster per UTC day (repeat observations only raise the count). They are always *advisory* and labelled *unverified observation*.
   - Incident status alerts come from human actions; confirmed and later statuses are labelled *confirmed by authorised personnel*.
   - Assignment alerts go to the assignee only.
   - Stale feeds and failed model runs raise system alerts.
   - Read and acknowledged state is tracked per user; preferences set the minimum severity and muted types.

## 3. Backend endpoints added

| Area | Endpoints |
|---|---|
| Resources | `GET/POST /api/resources`; `GET/POST /api/resources/{id}` |
| Assignments | `GET /api/incidents/{id}/resource-recommendations`; `GET/POST /api/incidents/{id}/assignments`; `POST /api/assignments/{id}/status`; `GET /api/assignments` |
| Alerts | `GET /api/alerts`; `POST /api/alerts/refresh`; `POST /api/alerts/{id}/read`, `/acknowledge`, `/read-all`; `GET/POST /api/alerts/preferences` |
| Reports | `GET /api/reports/catalog`; `GET /api/reports/generate/{type}?format=json\|csv\|html` |
| Environment | `GET /api/intel/environment/series` (stored values only, gaps kept) |
| Field sync | `expected_status` on `POST /api/incidents/{id}/status` (409 conflict); `client_ref` on notes (idempotent) |

**New permissions:**

| Permission | Granted to |
|---|---|
| `resources.read` | All roles |
| `resources.manage` | Organisation admin and above |
| `reports.generate` | Analyst, and organisation admin and above |

Field operators may update the location and status only of resources working on incidents they are responsible for.

## 4. Responsive behaviour, accessibility and themes

**Responsive:**
- The sidebar collapses to icons on narrow screens, with a menu button in the top bar.
- Grids reflow from one column to four.
- Field mode is single-column and touch-sized.
- Verified at a 375 × 812 phone viewport.

**Accessibility:**
- A skip link to the main content.
- Visible `:focus-visible` outline.
- `aria-label`s on icon buttons, map regions, layer controls and navigation.
- Status regions for connectivity.
- Keyboard-selectable table rows.
- Reduced-motion support.
- Labelled form controls.

**Themes:**
- Light and dark modes, defaulting to the system preference and switchable from the top bar.
- The light theme re-maps the shared neutral tokens, so every page follows it.
- Semantic accent colours are unchanged: orange = prediction or action, cyan = observation, red = danger, green = OK.

## 5. Offline capability

| Capability | Status |
|---|---|
| Field copy of incidents | ✅ localStorage, labelled with its synchronisation time |
| Drafts, queued notes and status changes, conflict handling | ✅ |
| App shell offline | ✅ Service worker in production builds only; it never caches `/api` responses |
| BLACKOUT simulation | ✅ Local files (tested with the network blocked, Prompt 3) |
| Live data offline | ❌ Never claimed; offline screens state that live data is unavailable |
| Map base tiles | ❌ OpenStreetMap tiles need internet |

## 6. Known limitations

- **Base map:** tiles come from OpenStreetMap; no offline tile cache.
- **Resources:** the registry starts empty, and locations are only as fresh as the last manual or field update. There is no GPS or AVL integration.
- **Notifications:** in-app only; there is no email, SMS or push delivery.
- **Alert generation:** runs on request, at most once a minute per process, plus "Check now". It is not a background scheduler.
- **Field store:** localStorage is not encrypted; signing out clears it, but a shared device should not be used.
- **Simulation overlay:** the BLACKOUT grid cannot be overlaid on the geographic map, because it has no georeference.
