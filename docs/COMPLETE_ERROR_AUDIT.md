# Complete error audit (Master Prompt 11), 2026-12-23

**Scope:** FIRELINE 360 1.1.0-rc.1, audited and then released as **1.1.0-rc.2**.
**Environment:** native Windows, scratch copy of the live database, the user's real `.env` (FIRMS key, local Ollama).
The live database was **not** used for testing; it is still at schema v7 with 1 user, as before.

## 1. Automated checks

| Check | Before fixes | After fixes |
|---|---|---|
| Backend pytest | 256 passed, 0 failed | **272 passed**, 0 failed (16 new tests in `tests/test_dashboards_mp11.py`) |
| TypeScript (`tsc --noEmit`) | exit 0 | exit 0 |
| Production build (`vite build`) | OK | OK |
| npm audit (production deps) | 0 vulnerabilities | 0 vulnerabilities |
| Browser sweep: 24 routes, then 26 with the new pages | Every page loaded. Every API call returned 200 (backend access log). Console: no errors except the expected 401 from the pre-login session probe | Same, plus `/ml-performance` and `/system-health` |
| Live integrations | FIRMS, Open-Meteo, Ollama all answered | Same (see §4) |
| Secret scan (FIRMS key outside `backend/.env`) | 0 files | 0 files |
| Model artifacts (sha256 prefix) | 794f0632 / 4e4208d2 / 7e2dd7b0 | Unchanged |

## 2. Defect register

**Severity scale:**
- **P0:** security or data integrity
- **P1:** crash or broken core function
- **P2:** incorrect behaviour, or an ML or safety defect
- **P3:** UI functionality
- **P4:** performance
- **P5:** cosmetic

| ID | Sev | Module | Root cause | Evidence | Fix | Verification |
|---|---|---|---|---|---|---|
| E-01 | P1 | `components/LocationSelector.tsx` | Place search called Nominatim from the browser. Nominatim returns `lat`/`lon` as **strings**, and the results list called `.toFixed()` on them, which throws a TypeError as soon as any result arrives | Code inspection: `formatCoords(result.lat, …)` on a Nominatim payload, plus the Nominatim JSON format | Search now goes through the new `GET /api/intel/geo/search`, which returns numbers. The UI also coerces with `Number()` | Browser: searching "salem" lists results with coordinates, and selecting one works. Test `test_coordinates_and_external_numbers` |
| E-02 | P1 | Location search in production | The production nginx CSP is `connect-src 'self'`, so the browser could not reach `nominatim.openstreetmap.org` at all | `deploy/nginx/fireline-security-headers.conf` | Search is done server-side: coordinates, then a built-in gazetteer, then Nominatim with an identifying User-Agent, 1 request/s and a 24 h cache. A failure is reported, never hidden | Tests `test_gazetteer_places_and_model_region` (Ooty, Coonoor, Kotagiri, Salem, Chennai) and `test_external_geocoder_failure_is_reported` |
| E-03 | P2 | AI safety filter (`services/ai_safety.py`) | The phrase "There are no confirmed wildfires based on NASA FIRMS data" passed the no-fire-claim filter. Absence of detections was presented as absence of fire | Live Ollama (qwen3:8b) answer in the browser | Pattern extended. Statements about detections, alerts or data ("no fire detections") are still kept | Test `test_no_confirmed_wildfire_claims_are_removed_but_detection_statements_kept`; 52 safety/assistant tests pass |
| E-04 | P3 | `LocationSelector.tsx` | A `<button>` nested inside another `<button>` (invalid HTML; screen readers and clicks are unreliable) | Code inspection | Clear button moved to a sibling element | tsc; browser |
| E-05 | P3 | Map toolbar | The location dropdown was anchored to the right of its button, so it opened under the sidebar. The toolbar shared `z-500` with the later Layers panel, which covered it | Browser screenshot | Dropdown anchored left; toolbar stacking raised to `z-650` | Browser screenshot after fix |
| E-06 | P3 | Quick locations | Kotagiri was missing. Ooty and Coonoor coordinates differed from the backend gazetteer | Code | Kotagiri added; coordinates unified | Browser list shows all 6 |
| E-07 | P3 | Map | Selecting a place outside the Nilgiris model grid gave no warning that the ML model does not cover it | Code | Warning in the map status strip and "outside ML model region" on each search result | Browser (Salem) |
| E-08 | P3 | `LocationSelector.tsx` | An older search response could overwrite a newer one (race) | Code | Request sequence guard | tsc |
| E-09 | P2 | ML transparency | Model metrics were shown only as raw JSON in Models & monitoring. No curves, no split labels, no "not evaluated" states | UI review | New ML Performance dashboard ([ML_PERFORMANCE_DASHBOARD.md](ML_PERFORMANCE_DASHBOARD.md)) | Browser; 4 tests |
| E-10 | P2 | Health reporting | The readiness check `firms_key` reports configuration only, and nothing verified that FIRMS, Open-Meteo or Ollama actually answered | `health.py` | New System Health dashboard with real probes ([SYSTEM_HEALTH_DASHBOARD.md](SYSTEM_HEALTH_DASHBOARD.md)). The old check is kept but is labelled "configured" | Browser; 5 tests |
| E-11 | P3 | Ollama monitoring | No record of the last successful or failed inference | Code | In-process counters (no prompt or answer text stored) | Browser: answer produced; dashboard fields |
| E-12 | P5 | Dashboard | "1 check need attention" | Browser | Grammar fixed | Build |
| E-13 | P4 | Dashboard | `/api/alerts` called 2–3 times right after sign-in (top bar plus dashboard card) | Access log | **Not fixed.** Each call takes 4–8 ms; low impact | Outstanding |
| E-14 | P4 | Risk forecast | The first `/api/risk/ml-forecast` takes about 5.7 s (live Open-Meteo for 16 cells; cached for 30 min afterwards) | Access log | **Not fixed.** Inherent to the live provider; the page shows a loading state | Outstanding |
| E-15 | P4 | NASA API Monitor | The page runs a live FIRMS fetch on every visit (one transaction; quota 5000 per 10 min) | Access log | **Not fixed.** Quota impact is negligible | Outstanding |
| E-16 | P5 | Login page | A console 401 from the session-refresh probe | Console | **Not a defect** (expected before sign-in) | — |

**Totals:**
- 16 entries.
- 12 fixed and verified.
- 3 open (all P4, low impact).
- 1 not a defect.
- No P0 found in this audit.

## 3. Pre-existing items, not code defects

Carried from 1.1.0-rc.1; these need the owner:
1. The live database is at v7. Migration v8 applies automatically, with a backup first, on the next restart with this code.
2. Windows ACLs on `backend\data` and `.env` are too broad; run `scripts\harden_permissions.ps1 -Apply`.
3. Rotate the FIRMS key that appeared in an archived draft.
4. Scheduled verified backups with off-host copies.

## 4. Integration checks (real, 2026-12-23)

| Integration | Result |
|---|---|
| NASA FIRMS | Key status endpoint HTTP 200, about 1.2 s, quota 8/5000 used. Live NRT pull succeeded with 0 new detections in the region. The latest stored acquisition is 2026-09-30 (archive) |
| Open-Meteo | HTTP 200, 1.0–3.6 s, current temperature returned |
| Ollama (`http://localhost:11434`, `qwen3:8b`) | Reachable, model installed. A real assistant question was answered in under 20 s. Data-only fallback is unchanged |
| ML inference | Model loaded; inference check about 8–14 ms |
| BLACKOUT | Inputs and stored evaluation outputs present |
