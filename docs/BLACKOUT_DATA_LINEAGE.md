# PS1 THE BLACKOUT: dataset → feature → model → UI lineage

Last updated: 2026-12-22. Code paths are relative to `backend/app/competition/blackout/`. The counts come from the cleaning reports in `competition_outputs/blackout/evaluation.json` (`data_cleaning`).

**Rules that apply to every file:**
- The raw files under `backend/data/competition/blackout/raw/` are never modified. Their SHA-256 hashes are checked by `test_raw_files_unmodified_against_manifest`.
- Packet data (thermal and weather) reaches feature, simulation and assimilation code only through `data.available()`, which keeps rows with `available_step <= cutoff`.

## 1. Summary matrix

| Dataset | Loader | Training | Inference | Simulation | Resources | UI / API |
|---|---|---|---|---|---|---|
| `thermal_packets.csv` | `data.load_thermal` | v1 features | v1 features; v2 assimilation | v2 run weighting | — | Observed view, sensor table |
| `weather_packets.csv` | `data.load_weather_packets` | v1 features | v1 features | Wind field for v1 and v2 propagation | — | Wind panel, station vectors |
| `core_reference/terrain.csv` | `data.load_terrain` | v1 features | v1 and v2 | Fuel, moisture, slope, burnable | Candidate cells (burnable) | Grey rock cells |
| `core_reference/historical_transitions.csv` | `data.load_transitions` | Transition model (120 scenarios) | — | Neighbour ignition probabilities (v1 and v2) | — | Status: transition model |
| `core_reference/weather.csv` | `data.load_reference_weather` | — | Station coordinates; fallback speeds | Station coordinates; fallback speed before a station's first packet | — | — |
| `core_reference/resources.csv` | `data.load_resources` | — | — | What-if treatments | All policies | Units table, map outlines |
| `calibration_truth.csv` | `data.load_truth` | v1 labels; v2 Platt calibration and thresholds; v2 hyper-parameter selection (cutoff 18 only) | — | Evaluation only | — | CAL01 truth, compare view |
| `checkpoints.csv` | `data.load_checkpoints`, `data.forecast_horizons` | Checkpoint list | Checkpoint list, horizons 3/6 (validated) | Forecast horizon | Re-plan per checkpoint | Checkpoint selector |
| `scenario_catalog.csv` | `data.load_scenarios` | Split: only `calibration` has labels | Ignition cell C2015 | Ignition seed | — | Scenario selector |
| `sensor_sources.csv` | `data.load_sensor_sources`, `features.sensor_registry` | Validates the feature source order | Validates sources | — | — | Sensor type and description |

## 2. Gaps found and fixed in this round

1. **`sensor_sources.csv` was loaded by a function nobody called.** The four source names were hard-coded in `features.SOURCES`.
   - `features.sensor_registry()` now reads the CSV and checks it against `SOURCES`.
   - It also checks that every `source_id` in `thermal_packets.csv` is registered. A mismatch raises an error rather than silently reordering the feature columns the saved v1 model depends on.
   - The sensor type and description are attached to the per-source metadata and shown in the UI.
   - Test: `test_sensor_registry_matches_thermal_sources_and_feature_order`.
2. **Forecast horizons were hard-coded as 3 and 6.** `data.forecast_horizons()` now reads them from `checkpoints.csv`.
   - It checks that the horizons are identical for every checkpoint and match the `new_affected_3` / `new_affected_6` targets.
   - It checks that `cutoff_minute = 10 × cutoff_step`.
   - The feasibility mask uses these values (`pipeline.HORIZON`). Test: `test_forecast_horizons_read_from_checkpoints_csv`.
3. **Temperature and humidity are used by v1 only.** They feed v1's ML features (`wx_temp`, `wx_humidity`), but not v2.
   - v2's transition model is learned from `historical_transitions.csv`, which has no temperature or humidity column.
   - Adding them to v2 would require inventing a relationship that no data supports, so they were left out of v2.

## 3. Per-dataset detail

### `thermal_packets.csv` (60,533 rows)

- **Cleaning:**
  - 1,354 exact duplicates dropped, with 0 `packet_id` conflicts.
  - `pct` divided by 100. `-999` sentinels, NaN and unknown units become NaN (3,972 missing or sentinel).
  - Values above 1 (684) and below 0 (356) are flagged as artifacts and clipped to [0, 1].
  - Latency = `available_step − event_step`; it is never negative (asserted).
- **v1 features:**
  - Windows of 3, 6 and 12 steps by event age: max, quality-weighted mean, packet count and count of hot readings (≥ 0.5).
  - Time since last hot reading and since last observation; first-hot age.
  - Per-source 12-step maxima, number of sources, source disagreement, artifact and missing counts, latency and quality.
  - 3×3 and 7×7 neighbourhood evidence and coverage; distance to hot cells.
  - Seeds for the mean-field `sim_new_*` features.
- **v2:** `spread.thermal_log_likelihood` scores every ensemble run against every available valid reading.
  - Each reading f contributes `log f` if the run has that cell burning at the reading's `event_step`, otherwise `log(1 − f)`.
  - Each term is weighted by `quality_hint`.
  - Weights are tempered so the effective sample size equals 25 % of the runs (`experiments/assimilation.tau_for_ess`).
- **UI:** "Observed thermal detections" view (latest 6-step max per cell) and an "observed hot" overlay. Both are labelled as sensor readings, not predictions.

### `weather_packets.csv` (4,087 rows)

- **Cleaning:**
  - 171 exact duplicates dropped.
  - km/h converted to m/s; speeds outside 0–40 m/s are invalid.
  - Direction codes 400, 721 and −45 and `-999` are invalid; 360° becomes 0°.
  - Humidity outside 0–100 is invalid; `-999` temperature becomes NaN.
- **Wind field** (`spread.wind_field_by_step`): for each step s ≤ cutoff, each station's latest packet with `event_step <= s` is chosen, among packets with `available_step <= cutoff`.
  - Values are interpolated to cells by inverse distance squared and converted to toward-vectors.
  - After the cutoff the last field persists; no future packet is used (tested by corrupting future packets).
- **v1 features:** latest per-station speed, direction, temperature and humidity, interpolated by IDW. Wind-relative downwind alignment.
- **UI:** direction and speed history (observed packets only), compass, per-station wind vectors on the map, and a 12-step shift.

### `core_reference/terrain.csv` (4,186 rows)

- **Cleaning:**
  - 90 exact duplicates dropped.
  - 180 elevations converted from feet to metres.
  - Missing fuel density (70) and moisture (130) imputed with the land-cover median, keeping missing-value flags.
  - `rock` is unburnable (3,890 burnable cells).
  - Slope and aspect come from `np.gradient` on the 100 m grid.
- **Use:**
  - Every transition-probability evaluation (target fuel and moisture, slope from source to target).
  - The burnable mask for all models and policies.
  - v1 terrain features.

### `core_reference/historical_transitions.csv` (12,120 rows, 120 scenarios)

- **Cleaning:** 120 exact duplicates dropped; 300 missing moisture values imputed with the median, plus a flag.
- **Model:** next-step ignition. Logistic regression won under GroupKFold by scenario: PR-AUC 0.578 against a base rate of 0.197.
- **Use:** the neighbour ignition matrix for v1 features, the v1 physics rules and the whole v2 ensemble.
- **Conventions verified:** uphill and wind-toward-target raise the ignition probability.

### `core_reference/weather.csv` (1,536 rows, 64 stations × 24 hours)

- **Use:** station coordinates; a station's median speed (and v1's median temperature and humidity) as a fallback before its first packet.
- The mapping from hour to scenario step is not given, so hourly values are never aligned to steps. Only per-station medians are used.

### `core_reference/resources.csv` (6 units)

- **Fields used:** start cell, speed (m/min), capacity (cells), cooldown (min).
- **Policies:** all policies in `resources.run_policy` respect capacity, cooldown, start position, straight-line travel time within the forecast window and no double assignment. Each re-plans at every checkpoint from the units' current positions.

### `calibration_truth.csv` (20,480 rows, CAL01 × 5 checkpoints)

- **v1:** training labels with forward-chaining and spatial validation.
- **v2:** no model is trained. Labels are used for:
  1. selecting D = 6 and the 25 % ESS target, on cutoff 18 only;
  2. Platt calibration and the max-F1 threshold. In forward evaluation these are fitted on earlier checkpoints only; blind outputs use all five CAL01 checkpoints;
  3. evaluation.
- No label exists for BLIND01 or BLIND02, and none is read.

### `checkpoints.csv`, `scenario_catalog.csv`, `sensor_sources.csv`

See the summary matrix and section 2. The catalog's `split` column marks CAL01 as the only labelled scenario. Its `initial_ignition_cell` (C2015 for all three scenarios) seeds every simulation and the feasibility mask.

## 4. Model and output lineage

```
thermal + weather (available ≤ cutoff) ─┐
terrain ────────────────────────────────┼─► v1 features (73) ─► CAL01-trained HGB/RF + physics rules ─► competition_outputs/blackout/
historical transitions ─► transition LR ─┤
                                        └─► v2: 400-run cellular automaton (wind history, D=6) ─► thermal-likelihood weights
                                              ─► Platt + threshold (CAL01) ─► competition_outputs/blackout_v2/
v1 or v2 predictions + resources.csv ─► allocation policies ─► resources/*.json, benchmark.json ─► /api/blackout/* ─► /blackout page
```
