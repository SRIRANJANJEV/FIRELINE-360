# Unified intelligence, data and model platform (Prompt 3)

Status as of 2026-12-22 (schema v5). Code: `backend/app/intelligence/`. API: `/api/intel/*` (login required).

## 1. Architecture

```
            ┌────────────────────────── /api/intel (standard envelope) ───────────────────────────┐
 frontend ─►│ catalog · sources · observations · environment · nilgiris · blackout · models · monitoring · geo │
            └──────┬──────────────┬───────────────┬──────────────┬───────────────┬────────────────┘
                   │              │               │              │               │
            ingestion.py    sources.py      monitoring.py   registry.py       geo.py
            (validate,      (inventory,     (tracked runs,  (discover,        (grids, bbox,
             normalise,      freshness)      history,        verify, human     precision,
             dedupe, retry)                  distributions)  promotion)        no invented lat/lon)
                   │                              │              │
      existing services (FIRMS, Open-Meteo)   Nilgiris engine (app/ml)   BLACKOUT engine (app/competition/blackout)
      unchanged                               unchanged, called read-only unchanged, outputs read-only
```

**Engines stay independent.** Each keeps its own implementation, payload and quantity. The intelligence layer calls only their public functions (`get_ml_service().predict_grid / point_forecast / get_model_status`, the BLACKOUT route functions and output files).

**Response envelope** (`contracts.py`). The envelope standardises metadata only: `kind`, `product`, `engine`, `model_version`, `quantity`, `generated_at`, `data_as_of`, `freshness`, `provenance`, `uncertainty`, `limitations` and `prediction_record_id`. The engine's own payload is passed through unchanged under `data`. Different quantities are never merged into one meaning:

| Quantity | Meaning |
|---|---|
| Nilgiris | Probability of a satellite detection |
| Heuristic | Rule-based indicator |
| BLACKOUT | Competition-grid cell states |
| FIRMS | Unverified thermal anomalies |

## 2. Data-source inventory (`GET /api/intel/sources`)

| Source | Kind | Access | Freshness rule |
|---|---|---|---|
| nasa_firms_nrt | Satellite thermal anomaly | Pull (FIRMS area API) | Live ≤ 12 h since the newest NRT detection, otherwise stale; not_configured without a key |
| nasa_firms_archive | Historical | Archive backfill | Static |
| open_meteo_current | Weather (NWP analysis) | Pull, stored snapshots | Live ≤ 3 h |
| open_meteo_forecast | Forecast inputs to the Nilgiris model | Pull per forecast run | on_demand (reported per run) |
| open_meteo_archive | ERA5 reanalysis (training features) | Archive | Static |
| blackout_competition, blackout_terrain | Simulation dataset, terrain/fuel | Local files | Static; works offline |
| nilgiris_terrain | Terrain (real region) | — | **not_configured**: no DEM or fuel map is integrated, and none is approximated |
| environmental_stations | Station observations | Push API | Live ≤ 3 h |
| iot_sensors | IoT sensors (future integrations) | Push API | Live ≤ 60 min |

Each entry reports:
- records, missing values and station counts;
- last attempt, last success and the last error;
- the total number of failed runs (from `ingestion_runs`).

## 3. Ingestion workflows

**Push: stations and IoT.** `POST /api/intel/observations/sensors` (`data.ingest` permission) accepts batches of up to 5,000 records. Each record goes through these steps in order:

1. **Identification:** `source_id` must start with `station` or `iot`.
2. **Missing values:** None, NaN, empty, −999 or −9999 are stored with `value = NULL` and `status = missing`. They are never stored as 0; a real 0 (for example rainfall) stays a valid 0.
3. **Unit normalisation** to canonical units:

   | Variable | Accepted units → canonical |
   |---|---|
   | Temperature | K or °F → °C |
   | Wind | km/h, mph or knots → m/s |
   | Humidity | fraction → % |
   | Precipitation | inches or cm → mm |
   | Pressure | kPa or Pa → hPa |
   | Fuel and soil moisture | % → fraction |

   Unknown units are rejected. Raw value and raw unit are kept.
4. **Range validation:** physically implausible values are rejected, not clipped.
5. **Time:** `observed_at` more than 5 minutes in the future is rejected. Timestamps are stored as naive UTC.
6. **Location:** latitude and longitude must both be given and valid. A declared location precision is stored as given; none is assumed.
7. **Duplicates:** the same (source, station, variable, time) with the same value counts as a duplicate. A different value is a **conflict**: rejected, and the first value is kept.
8. **Logging:** every batch is written to `ingestion_runs` (dataset `sensor`) and audited (`data.ingest`), with the outcome.

**Pull: providers.** `POST /api/intel/sources/{nasa_firms_nrt|open_meteo_current}/run` calls the existing services through `with_retry`.
- **Retry:** exponential backoff with jitter. FIRMS gets 2 attempts (it has a transaction budget); Open-Meteo gets 3.
- **Outage:** the run returns `ok: false` with the attempt log. The existing services record the failure, and **no observation is fabricated**. A test checks that the weather table is unchanged after an outage.

## 4. Engine integration

### Nilgiris

| Endpoint | Returns |
|---|---|
| `/intel/nilgiris/status` | Engine status, registry entry, last run, data availability |
| `/intel/nilgiris/forecast` and `/forecast/point` | Engine output unchanged, as a tracked run |
| `/intel/nilgiris/history` | Past runs |

Each run records:
- model version and artifact SHA-256;
- input hash (reproducibility) and duration;
- status: ok, partial (some cells lack weather history), unavailable or failed;
- missing inputs per cell and date;
- the output distribution and the per-cell values.

The engine caches its grid for 30 minutes. A cached result is not recorded as a new prediction: the existing record is returned.

### BLACKOUT

`/intel/blackout/overview` aggregates the engine's existing outputs:
- scenarios and checkpoints;
- CAL01 evaluation (v1 vs v2 and the adoption decision);
- **BLIND01/BLIND02 evaluation, which is `null` by construction**;
- directional performance (CAL01 sectors);
- per-checkpoint wind analysis;
- resource-policy comparison;
- the assumption-labelled what-if;
- registry entries.

Per-checkpoint simulation and ensemble maps remain at `/api/blackout/{scenario}/{cutoff}?version=`. Everything is read from local files and works offline (tested with the network blocked).

## 5. Model registry (`model_registry` table, `registry.py`)

**Fields:**
- engine, model ID, version, model type, quantity;
- artifact path and SHA-256;
- training dataset reference, trained-at date;
- evaluation metrics and validation methodology;
- limitations, status and status note;
- runtime-loaded flag, integrity, and validation and approval attribution.

**Lifecycle:**

| Stage | How it is reached |
|---|---|
| candidate → validated | A person with `models.manage` and a note (≥ 10 characters). Requires recorded metrics and methodology, passes the model's own acceptance gate, and the artifact must be intact |
| validated → approved | A person with `models.manage` and a note. Records the decision only |
| approved → deployed | **Set only by registry sync**, when runtime verification shows the engine serves that exact artifact (SHA-256 match) after an operator installs it |
| any non-served → retired | A person, or sync when an artifact stops being served |

**Safeguards:**
- No endpoint can set `deployed`.
- A higher score never changes status: a test registers a candidate with PR-AUC 0.99 and it stays a candidate.
- A served artifact cannot be retired.
- Every decision is audited.

**Discovery.** Sync finds:
- **Nilgiris:** `ml_models/` (deployed), `candidates/*` and `archive/*`.
- **BLACKOUT:** the transition model, the v1 two-stage models and the v2 ensemble calibration.

Byte-identical copies (the 2.0.0 candidate equals the deployed model) are registered once.

## 6. Prediction monitoring (`/intel/predictions`, `/intel/monitoring`)

Per engine, over a time window:
- runs and status counts;
- failure rate;
- runs with missing inputs;
- mean duration;
- model versions seen;
- output distribution series (mean, p90);
- a heuristic shift indicator: robust z-score against the trailing runs, labelled "look", not "wrong".

Source alerts list inputs that are stale, have no data, or are not configured.

**Uncertainty is reported separately:**
- **Model uncertainty:** registry metrics, calibration and the test metrics in the envelope.
- **Sensor or input uncertainty:** missing inputs, source freshness, provider quality and confidence fields.

## 7. Geospatial services (`geo.py`, `/intel/geo/*`)

| Capability | Detail |
|---|---|
| Distance | Haversine |
| Bounding boxes | Parsing and validation (`west,south,east,north`) and filtering |
| Nilgiris cell lookup | Uses the engine's own grid, including edge clamping (tested against `cell_for_point`) |
| BLACKOUT cells | Cell ↔ row/col ↔ local metres. **No latitude or longitude is produced: the competition grid is not georeferenced** |
| Layer catalogue | Every layer declares its CRS, geometry and honest precision: FIRMS pixel 375 m / 1 km, model grid ~28 km, NWP ~9–11 km |

## 8. Frontend

| Page | Content |
|---|---|
| Live Monitoring → **Satellite intelligence** | Four tabs, each with a kind badge. Thermal detections show acquisition vs ingestion time, pixel size, confidence (raw and level), processing and verification status. Confirmed incidents. Predicted activity (Nilgiris, missing inputs shown as missing). Monthly history |
| Environmental Intelligence → **Conditions & sensors** | Weather snapshot and stations with value, unit, quality, observation time and a freshness badge; missing shown as missing, stale as STALE with its age. Terrain and fuel availability stated honestly; BLACKOUT terrain summary |
| Environmental Intelligence → **Data sources** | Inventory, freshness, ingestion history and errors; "Pull now" (with retry) for users with `data.ingest` |
| Risk Forecasting → **Models & monitoring** | Registry, model detail (metrics, dataset, methodology, integrity), validate/approve/retire with notes for `models.manage`; monitoring statistics, distribution chart, shift indicator, recent runs |

## 9. Scientific limitations

- **Terrain and fuel:** there is no terrain or fuel data for the real Nilgiris region. The Nilgiris model never used terrain, and none is invented.
- **Weather values:** Open-Meteo "current" values are NWP analyses, not ground observations. Station and IoT data exist only once an organisation pushes them.
- **Thermal anomalies:** pixel-level detections. Location uncertainty is the pixel size; no detection does not mean no fire.
- **Nilgiris predictions:** VIIRS-detection probabilities for 0.25° cells over a day. They are not fire, spread or severity probabilities.
- **BLACKOUT:** competition simulation data. Blind performance is unknown and is never estimated.
- **Shift indicator:** heuristic. Seasonal weather legitimately moves forecasts.
- **Registry and deployment:** the registry records and verifies deployment decisions, but installing an artifact into an engine is a manual, documented operator step (copy the approved artifact and metadata into the engine's model directory, restart, then sync).
- **Permissions:** pushing data needs `data.ingest` (organisation admin or super admin). Dedicated machine identities for sensors (API keys or service accounts) are future work.
