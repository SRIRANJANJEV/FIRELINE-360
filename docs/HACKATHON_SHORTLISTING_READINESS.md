# FIRELINE 360: shortlisting and technical presentation readiness (1.1.0-rc.2)

All figures below are measured. Nothing here claims field deployment, users or field accuracy, because none exist yet.

## Problem

Wildfire monitoring in hill forests such as the Nilgiris suffers from three gaps:
- situational awareness arrives late;
- the information is fragmented (satellite hotspots, weather, field reports and resource positions live in different places);
- there is no transparent record of what is detected, what is predicted and what people have confirmed.

## Solution

FIRELINE 360 is one platform that keeps the following apart and labelled:
- **observations:** NASA FIRMS satellite thermal anomalies, marked unverified;
- **environment:** Open-Meteo weather;
- **predictions:** a validated ML detection-likelihood model;
- **simulations:** the independent BLACKOUT engine;
- **human decisions:** incidents, field verification, resources and an audit trail.

## Architecture

```
NASA FIRMS ─┐                      ┌─ Nilgiris ML (HistGradientBoosting, calibrated) ─┐
Open-Meteo ─┼─> ingestion (retry,  ├─ heuristic indicator                             ├─> FastAPI (/api, RBAC, audit) ─> React SPA
OSM geocode ┘   validation, dedup) └─ BLACKOUT simulation (independent, seeded)        ┘        │                 (map, dashboards)
                       │                                                                       └─ Ollama (local LLM, grounded,
                    SQLite (WAL, migrations v1–v8, signed backups)                                 safety-filtered)
```

## Technology stack

| Layer | Technology |
|---|---|
| Backend | Python 3.13, FastAPI, SQLAlchemy, SQLite (WAL) |
| ML | scikit-learn |
| Frontend | React 18, TypeScript, Vite, Tailwind 4, Recharts, Leaflet |
| Local AI | Ollama (`qwen3:8b`) |
| Deployment assets | Docker, systemd and nginx configs: written but not executed here |

## Key differentiators

**Scientific transparency:**
- The ML Performance page labels every metric by split (validation, temporal holdout, spatial holdout, baseline).
- It shows "Not evaluated" instead of inventing numbers, and flags accuracy as misleading.
- Curves are only shown if they reproduce the recorded metrics exactly.

**Honest health:**
- The System Health page verifies each integration live (the FIRMS key status, Open-Meteo, Ollama, database integrity).
- Configuration alone is never shown as healthy.

**Human in the loop:**
- Satellites and models never create or confirm incidents.
- Field verification requires field evidence and a written basis, and every step is audited.

**Local, safe AI:**
- The assistant runs on a local model and is grounded in platform data.
- A numeric grounding check runs on every answer.
- A safety filter removes evacuation advice and "no fire" claims (strengthened in this release).

**Engine independence:**
- BLACKOUT stays separate from the real-region model and is bitwise reproducible.

## Verified features (evidence)

| Feature | Evidence |
|---|---|
| Real NASA FIRMS integration | Live key-status call (HTTP 200); 9,904 archived VIIRS detections; live NRT pulls recorded |
| Geospatial processing | Map with detections, incidents, weather points and ML cells; server-side place search with model-coverage warnings (Ooty, Coonoor, Kotagiri in the grid; Salem and Chennai outside) |
| ML pipeline | Leakage-safe D-1 features; reproduced test metrics; calibrated (ECE 0.003) |
| BLACKOUT simulation | Seeded, bitwise reproducible; truth isolated |
| Incident management and field verification | Tests; browser |
| Operational monitoring | System Health; 272 backend tests; production-like harness 34/34 (rc.1) |
| Local AI assistant | Live answer from qwen3:8b on 2026-12-23 |

## ML metrics (evidence-backed)

Temporal holdout, test years 2024 to 2026-09, 15,967 cell-days, 744 with a detection:

| Metric | Model | Climatology baseline |
|---|---|---|
| PR-AUC | **0.276** (95% CI 0.234–0.320) | 0.203 |
| ROC-AUC | 0.884 | — |
| Precision / recall / F1 at threshold 0.175 | 27.4% / 44.2% / 0.339 | — |

Other evaluations:
- Validation (rolling-origin 2017–2023): PR-AUC 0.248.
- Spatial holdout (cells never seen): PR-AUC 0.172. The model should not be used outside its grid.
- Field accuracy: not yet measured.

## Demonstration workflow (about 8 minutes)

1. **Command overview:** KPIs, satellite detections per month, current conditions, system tile.
2. **Operational map:** search "Kotagiri", then "Salem" (out-of-region warning); toggle layers; open a detection (unverified pixel caveat).
3. **Risk intelligence:** run a live ML forecast (the first run takes about 6 s while live weather is fetched).
4. **ML performance:** headline vs baseline; PR and ROC curves; calibration; spatial-holdout limitation; "Insufficient data" for field validation.
5. **BLACKOUT simulation:** reproducible scenario run.
6. **Incidents:** create one from a detection, start the review, add a field observation, mark it Field verified (with a basis), and show the audit trail.
7. **AI assistant:** ask for a summary; show the grounding and disclaimers. Ask a safety question to show the fixed safety response.
8. **System health:** live probes, FIRMS quota, Ollama model, database integrity, background tasks.

**Pre-demo checklist:**
- Ollama running with `qwen3:8b` pulled.
- Internet available for FIRMS, Open-Meteo and map tiles.
- Run one FIRMS and weather ingestion beforehand so data freshness shows as recent.

## Current limitations

- Labels are satellite detections; field accuracy is unknown.
- The model is valid only in the 16-cell Nilgiris grid, and its skill margin narrowed in 2026.
- SQLite with a single worker. PostgreSQL, high availability, MFA, a penetration test and notification delivery are not implemented.
- Linux, Docker and HTTPS deployment assets have never been executed.
- The live database still needs owner actions: v8 migration on restart, ACL hardening, FIRMS key rotation, scheduled verified backups.

## Future development

- A pilot season to collect field-verified labels, then recalibration.
- A multi-sensor label set (NOAA-20/21, MODIS).
- A forecast-archive to measure the shift between reanalysis and forecast inputs.
- PostgreSQL and multi-worker operation.
- Notification channels; MFA; an external security review.
- A DEM and fuel layers for terrain-aware analysis.
