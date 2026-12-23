# Final engineering verification report: Master Prompt 11 (1.1.0-rc.2, 2026-12-23)

**Classification: RELEASE CANDIDATE.** This is unchanged from 1.1.0-rc.1: the owner actions that block a controlled pilot are still open (§9).

## 1. Summary

| Item | Result |
|---|---|
| Defects identified | 16 register entries ([COMPLETE_ERROR_AUDIT.md](COMPLETE_ERROR_AUDIT.md)) |
| Fixed and verified | 12 (2 × P1, 3 × P2, 6 × P3, 1 × P5) |
| Outstanding | 3 × P4 (duplicate alerts request after sign-in, 5.7 s first live forecast, live FIRMS fetch on each NASA Monitor visit) |
| Not a defect | 1 (expected 401 before sign-in) |
| Backend tests | **272 passed**, 0 failed, 1 warning (scikit-learn deprecation). 16 new |
| Frontend | TypeScript exit 0; production build OK; npm audit 0 vulnerabilities |
| New features | ML Performance dashboard; System Health dashboard; server-side place search; Ollama inference tracking |

## 2. API connection results (live, 2026-12-23)

| Integration | Result |
|---|---|
| NASA FIRMS | HTTP 200, about 1.2 s; key accepted; 8/5000 transactions per 10 min |
| Open-Meteo | HTTP 200, 1.0–3.6 s |
| Ollama (`localhost:11434`, `qwen3:8b`) | HTTP 200, about 2 s; model installed; real answer generated |
| OpenStreetMap Nominatim (server-side) | Results returned for "salem" |

## 3. ML metrics and their datasets

| Evaluation | Data | PR-AUC |
|---|---|---|
| Temporal holdout | 2024 to 2026-09, 15,967 rows, 744 positive | **0.276** (CI 0.234–0.320) vs climatology 0.203; ROC-AUC 0.884; F1 0.339 |
| Validation | Rolling-origin out-of-fold 2017–2023, 40,747 rows | 0.248 |
| Spatial holdout | Leave-one-cell-out | 0.172 |
| Training fit | — | Not evaluated (deliberately) |
| Field validation | — | Insufficient evaluation data |

Details: [ML_PERFORMANCE_DASHBOARD.md](ML_PERFORMANCE_DASHBOARD.md).

## 4. System health (scratch copy of the live data)

All components HEALTHY except backups (DEGRADED: no verified backup), so the overall status is DEGRADED. That is the correct result. Details: [SYSTEM_HEALTH_DASHBOARD.md](SYSTEM_HEALTH_DASHBOARD.md).

## 5. Pages verified in the browser

On the scratch instance (backend 8040, production build via vite preview 5190), signed in as a QA super admin:
- **All 26 routes** opened, the two new ones included. Every API request returned 200, and the console showed no errors except the pre-login probe.
- **Interactions exercised:**
  - place search and selection (Salem), with the coverage warning;
  - ML performance charts;
  - System health;
  - an AI assistant question answered by local Ollama.
- **Responsive:** the ML performance and System health pages at 375 px have no horizontal overflow (measured scrollWidth = clientWidth = 375). The other pages were **not** re-checked at every viewport in this round; their responsive verification dates from rc.2 (1.0.0-rc.2).

## 6. Performance findings

| Request | Time |
|---|---|
| Typical API calls | 2–30 ms |
| `/api/system/status` (first call, icacls) | About 1 s |
| `/api/intel/nilgiris/status` | About 1 s |
| `/api/risk/ml-forecast` (first call, live weather; cached 30 min) | About 5.7 s |
| `/api/fires/live` (live FIRMS) | About 2.2 s |
| System health | About 3.5 s with the probes running in parallel (previously 5.5 s sequential); cached afterwards |

New pages are lazy-loaded: ML performance 21 kB, System health 14 kB. Initial bundle unchanged (332 kB).

## 7. Security findings

- No secret appears in any API response or file except `backend/.env`. Scan: 0 files. A test asserts the FIRMS key never appears in the health response.
- Place search moved server-side: the browser CSP can stay `connect-src 'self'`, and user queries go to OpenStreetMap only from the server, with rate limiting and caching. Can be disabled with `GEOCODING_EXTERNAL_ENABLED=false`.
- Safety filter strengthened (E-03).
- **Unchanged and owner-dependent:** Windows ACLs; FIRMS key rotation; no MFA; no penetration test.

## 8. Data and model integrity

- Model artifacts unchanged (sha256 prefixes 794f0632 / 4e4208d2 / 7e2dd7b0). No engine source was changed except one additive output field.
  - The field is `input_summary` in the Nilgiris grid result, added for input monitoring.
  - Predictions are unchanged.
- The new evaluation file was written by a tool that refuses to write unless it reproduces the recorded metrics.
- The live database was not touched: still schema v7, 1 user. All testing used scratch copies.
- Original Master Prompt 8 text: not present in the repository. Nothing was fabricated.

## 9. Remaining limitations and blockers

1. Owner actions:
   - `harden_permissions.ps1 -Apply`;
   - rotate the FIRMS key;
   - schedule verified backups with off-host copies;
   - restart the server so migration v8 applies (it takes a backup first).
2. No field validation of the model; it is restricted to the Nilgiris grid.
3. Linux, Docker, HTTPS and PostgreSQL not executed or implemented; single worker; no MFA, penetration test or notification delivery.
4. The three outstanding P4 items (§1).
5. The page-by-page visual redesign was **not** redone in this round. The design system from rc.2 was kept, and changes were limited to defects found and the two new dashboards.
