# FIRELINE 360 — Final Submission

| | |
|---|---|
| **Project** | FIRELINE 360 |
| **Competition** | Ooty Hacks 2026 — The Fireline / PS1 THE BLACKOUT: Wind Shift |
| **Team** | VISION X |
| **Team ID** | OTY255 |
| **Date** | 2026-12-22 |

## 1. Executive summary

**Problem.** During a communications "blackout", incident teams receive delayed, noisy, partly duplicated thermal and weather packets from four sensor types while the wind shifts direction. From only the information that has *arrived* by each checkpoint, they must estimate, for every cell of a 64 × 64 grid (100 m cells, 10-minute steps):
- which cells are burning now;
- which are affected now;
- which will become newly affected within 3 and 6 steps;

and decide where to send six response units.

**Solution.** FIRELINE 360 is an offline, native-Windows wildfire intelligence platform (FastAPI + React). We added a separate BLACKOUT competition engine that combines:
1. **Leakage-safe data engineering.** Every packet passes through one `available_step <= cutoff` gate.
2. **A physics-based iterative spread simulation.** It runs from the ignition point, uses the time-varying wind observed by each checkpoint, and gets its ignition probabilities from a model trained on 120 historical fire scenarios.
3. **Two-stage machine learning** for the four checkpoint targets, selected by forward-in-time validation.
4. **Constraint-respecting allocation of the six units**, with an honest three-policy benchmark.
5. **A judge-facing dashboard page** that keeps predictions and ground truth strictly separate.

**Architecture.**
```
competition ZIP (unchanged) ─► read-only extract + SHA-256 manifest
   ─► data.py (cleaning, units, sentinels, dedupe, available() gate)
   ─► features.py (73 features: sensors, neighbourhood, weather, terrain/fuel, wind-relative spread, iterative physics)
   ─► spread.py (transition model, 10-min iterative propagation, mean-field forecast)
   ─► staged.py (stage 1 affected → fire-front features → stage 2 burning / new-3 / new-6; forward-chaining selection)
   ─► resources.py (allocation + 3-policy benchmark)
   ─► pipeline.py → competition_outputs/blackout/ (predictions, meta, plans, evaluation, manifest)
   ─► /api/blackout/* (read-only FastAPI) ─► /blackout page (React, canvas grid, Recharts)
```
The competition engine is fully separate from the existing Nilgiris engine (`app/ml`, `ml_models/`), which is unchanged.

## 2. Technical implementation

**Data engineering** (`backend/app/competition/blackout/data.py`)
- **All 10 CSVs** audited (`docs/BLACKOUT_DATA_AUDIT.md`).
- **Thermal:** `pct`→fraction; `-999` and NaN treated as missing; out-of-range values clipped and flagged as artifacts.
- **Wind:** km/h→m/s. Invalid direction codes (400, 721, −45), humidity 145, 95 m/s and negative speeds set to missing.
- **Terrain:** ft→m. Fuel density and moisture imputed by land cover, with missing-value flags.
- **Duplicates:** exact duplicates removed (1,354 thermal, 171 weather, 90 terrain, 120 transitions) after verifying no conflicting duplicates.
- **Temporal gate:** the only path to packet data is `available()`.

**Predictive AI** (`staged.py`, `modeling.py`)
- **Stage 1:** affected_now, from HistGradientBoosting.
- **Stage 2:** its out-of-fold map seeds wind- and terrain-aware "fire-front" spread features for burning_now (Random Forest) and new_affected_3/6 (a physics-front rule won selection over ML).
- **Selection:** one-SE rule over baselines and LR/RF/HGB × {transferable, full} feature sets, using forward-chaining PR-AUC.
- **Thresholds:** max-F1, with Platt calibration.

**Physics-based simulation** (`spread.py`)
- **Engine:** mean-field iterative spread on 64 × 64 cells, one update per 10-minute step from the step-0 ignition cell (C2015).
- **Ignition probability** per neighbour comes from a logistic transition model using fuel density, moisture, slope (source → target), wind projected onto the spread direction, and distance (orthogonal or diagonal).
- **Burn duration:** 12 steps.
- **Forecast:** after the cutoff the last observed wind persists. No future observations are used.

**Wind-shift intelligence** (`features.weather_state`, `spread.wind_field_by_step`)
- Per-step station wind is interpolated by IDW using only packets that have arrived.
- Circular-mean wind history, 12-step shift and speed change are computed for each checkpoint.
- The simulation re-computes spread probabilities each time the observed wind regime changes (11–23 regimes per checkpoint).

**Multi-agent resource coordination and optimisation** (`resources.py`)
- **Agents:** the six units are individual agents with start cell, speed, capacity and cooldown.
- **Rules:** a unit is assigned only if available (not cooling down), can reach the targets before the forecast window, and stays within capacity. Each target cell goes to at most one unit.
- **Policies** benchmarked on identical inputs: `nearest`, `greedy_current` (shown on the map) and `global_marginal`.

**Geospatial interface** (`frontend/src/pages/BlackoutPage.tsx`)
- Scenario and checkpoint selectors.
- 64 × 64 canvas showing burning / affected / 3-step / 6-step layers, as probability or thresholded maps.
- CAL01 comparison view (correct / false / missed cells), with the ground-truth map drawn separately.
- Wind compass and wind history chart.
- Sensor availability and confidence table.
- Unit plan and policy benchmark.

**Offline operation**
- Runs natively on Windows (PowerShell scripts).
- The BLACKOUT engine needs no network: data, models and outputs are local, and SQLite is local.
- Only the separate Nilgiris live features call NASA FIRMS and Open-Meteo.

## 3. Quantitative results (actual, verified)

**Validation design**
- **Labels:** only CAL01 is labelled.
- **Primary metric:** forward chaining. Train on earlier checkpoints, test each of 30/42/54/66 (3,890 burnable cells each), and report the mean of the 4 PR-AUCs.

| Target | Model | Forward PR-AUC | Base rate | ROC-AUC | Deployed P / R / F1 |
|---|---|---|---|---|---|
| affected_now | HGB (stage 1) | **0.947** | 0.434 | 0.961 | 0.882 / 0.867 / **0.875** (Brier 0.0815) |
| burning_now | RF | **0.300** | 0.087 | 0.821 | 0.254 / 0.546 / 0.346 |
| new_affected_3 | physics-front rule | **0.146** | 0.053 | 0.803 | 0.140 / 0.587 / 0.226 |
| new_affected_6 | physics-front rule | **0.252** | 0.098 | 0.811 | 0.245 / 0.684 / 0.360 |
| next-step ignition | Logistic Regression | **0.578** (GroupKFold over 120 historical scenarios) | 0.197 | 0.832 | Brier 0.116 vs 0.158 baseline |

- The figure "0.411" quoted for this configuration is the unweighted mean of the first four PR-AUCs. It is not a single model's score.
- The physics features were adopted through a controlled experiment fixed in advance. Mean forward PR-AUC rose from 0.380 to 0.411, and affected_now from 0.924 to 0.947.

**Resource benchmark** (all checkpoints, identical inputs)

| Scenario | Policy | Predicted risk covered | High-risk cells uncovered | Travel km | Mean arrival min |
|---|---|---|---|---|---|
| BLIND01 | nearest | 85.3 | 27 / 29 | **27.1** | **11.3** |
| | greedy_current | 96.0 | 13 / 29 | 64.7 | 26.9 |
| | global_marginal | **106.1** | **11 / 29** | 63.2 | 26.6 |
| BLIND02 | nearest | 84.4 | 39 / 39 | **29.0** | **12.2** |
| | greedy_current | 98.7 | 22 / 39 | 65.2 | 27.2 |
| | global_marginal | **107.0** | **18 / 39** | 66.0 | 27.2 |
| CAL01 | nearest / greedy / global | 69.5 / 83.4 / 89.0 | 63 / 41 / 31 of 70 | 19.0 / 45.0 / 53.3 | 9.7 / 23.0 / 27.2 |

- `global_marginal` covers **24–28 % more predicted risk** than `nearest` but travels **2.3–2.8× farther** and arrives about 15 minutes later. No policy dominates.
- An earlier benchmark on pre-final predictions showed +5–7 % coverage at 2.4–3.1× travel. That run is superseded; the table above is final.
- **Burned area and containment time were not simulated or measured.**

## 4. Reproducibility

| Item | Location |
|---|---|
| Dataset | `PS1_THE_BLACKOUT_Wind_Shift_Datasets.zip` (SHA-256 `ecc1ed79…3e08`, verified unchanged). Extract at `backend/data/competition/blackout/raw/`; per-file hashes in `raw_manifest.json` (checked by test) |
| Models | `backend/competition_models/blackout/cal01_models.joblib` (SHA-256 `4e4208d2c7fd487d…`), `transition_model.joblib` (`7e2dd7b05ff506d8…`) |
| Blind predictions | `backend/competition_outputs/blackout/predictions/BLIND01/cutoff_{18,30,42,54,66}.csv`, `…/BLIND02/cutoff_{18,30,42,54,66}.csv`, `predictions/submission_BLIND01.csv`, `submission_BLIND02.csv` |
| CAL01 out-of-fold predictions | `predictions/CAL01/cutoff_{30,42,54,66}.csv`, `submission_CAL01.csv` |
| Other outputs | `meta/*.json` (wind and sensors per checkpoint), `resources/{scenario}.json`, `resources/benchmark.json`, `evaluation.json`, `transition_model.json`, `manifest.json` (38 hashes verified) |
| Regenerate everything | `cd backend; venv\Scripts\python.exe -m app.competition.blackout.pipeline` (~9–10 min, CPU) |
| Tests | `cd backend; venv\Scripts\python.exe -m pytest -q` (all) · `venv\Scripts\python.exe -m pytest -q tests\test_blackout.py` (competition) |
| Frontend checks | `cd frontend; npx tsc --noEmit; npm run build` |

**API endpoints** (read-only):

| Endpoint | Returns |
|---|---|
| `GET /api/blackout/status` | Validation summary and per-target metrics |
| `GET /api/blackout/scenarios` | Scenarios, checkpoints and prediction availability |
| `GET /api/blackout/{scenario}/{cutoff}` | Predictions, wind/sensor metadata, unit plan; `ground_truth` for CAL01 only |
| `GET /api/blackout/benchmark` | Three-policy benchmark and trade-off guidance |

## 5. Limitations (honest disclosure)

1. **Single labelled scenario (CAL01).** Within-scenario forward and spatial validation are the only checks for the checkpoint models. Cross-scenario validation exists only for the ignition model (120 historical scenarios).
2. **No ground truth for BLIND01/BLIND02.** Their 10 prediction sets are unevaluated, and their wind shifts (to ~245° and ~316°) differ from CAL01's.
3. **Resource effectiveness not established.** No data describe what a unit does to the fire, so containment and burned-area reduction are not claimed.
4. **Physics assumptions.**
   - Neighbour ignitions are treated as independent (mean-field).
   - **No spotting.** The feasibility mask allows at most 1 cell per 10-minute step, so long-range ember spread would be suppressed.
   - Burn duration (12 steps) is fitted on a single checkpoint.
   - Wind is persisted after the cutoff.
   - Units travel in straight lines.
5. **Weak short-horizon forecasts.** burning/new-affected precision is low, and the max-F1 thresholds over-flag new cells (e.g. CAL01 cutoff 54: 871 predicted vs 226 true new within 3 steps). affected_now uses the "full" feature set, which may transfer less well to different wind histories.
6. **Other gaps.**
   - No official submission format or scoring rule was supplied; the `submission_*.csv` files follow the truth schema.
   - The reference-weather hour → step mapping is unknown (used only as a fallback).
   - The project is not a git repository, so no commit history is available.

## 6. Judge demonstration (≈ 3 minutes)

1. **Launch:**
   ```powershell
   powershell -ExecutionPolicy Bypass -File E:\FIRELINE-360\scripts\start_fireline.ps1
   ```
   Then open http://localhost:5173 and click **BLACKOUT (competition)** in the sidebar.
2. **Scenario:** choose **BLIND01**, checkpoint **step 30**. The amber banner explains that blind predictions are unevaluated.
3. **Predictions:** switch **Layer** between *Burning now → Affected now → New affected ≤ 3 / ≤ 6 steps*. Toggle **View** between *Predicted probability* and *Predicted cells*.
4. **Wind shift:** in the Wind panel, the compass shows the current direction and the chart shows the shift history up to the cutoff. Change the checkpoint to **42** to see the turn.
5. **Sensors:** the table shows availability, quality and latency per sensor as of the cutoff.
6. **Ground-truth comparison:** switch to **CAL01**, step **42**, and View *Compare with CAL01 truth*. Green = correct, red = false alarm, blue = missed. The **GROUND TRUTH** map sits alongside and the out-of-fold metrics are listed.
7. **Resources:** the white squares and unit labels on the map are the deployed plan. Below it are the unit table and the **Resource policy benchmark** with the coverage-versus-travel trade-off.
8. **Validation:** the bottom panel shows the forward-chaining metrics and baselines.
