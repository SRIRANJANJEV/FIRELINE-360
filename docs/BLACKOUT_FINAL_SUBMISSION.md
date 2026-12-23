# FIRELINE 360 — Final Submission

| | |
|---|---|
| **Project** | FIRELINE 360 |
| **Competition** | Ooty Hacks 2026 — The Fireline / PS1 THE BLACKOUT: Wind Shift |
| **Team** | VISION X |
| **Team ID** | OTY255 |
| **Date** | 2026-12-22 (advancement round; previous version in `docs/archive/`) |

Every number in this document comes from a file named next to it:
- v1: `backend/competition_outputs/blackout/`
- v2: `backend/competition_outputs/blackout_v2/`
- experiments: `backend/competition_outputs/blackout_analysis/`

## 1. Problem overview

During a communications "blackout", incident teams receive delayed, noisy, duplicated thermal packets from four sensor types and weather packets from 64 stations, while the wind shifts. At five checkpoints (steps 18, 30, 42, 54 and 66; 1 step = 10 min), and using only packets that have **arrived** by then, the system must estimate for every cell of a 64 × 64 grid (100 m cells):
- burning now;
- affected now;
- newly affected within 3 steps;
- newly affected within 6 steps;

and plan six response units. Only the calibration scenario CAL01 has labels. BLIND01 and BLIND02 are blind.

## 2. Solution architecture

```
ZIP (unchanged) ─► raw/ + SHA-256 manifest ─► data.py: cleaning, units, sentinels, dedupe, available() gate
                                         │
        ┌────────────────────────────────┴──────────────────────────────────┐
  v1 baseline (kept)                                            v2 optimised (primary)
  features.py: 73 features                                      spread.py: transition model (120 historical scenarios)
  staged.py: HGB/RF two-stage + physics rules                   ─► 400-run cellular automaton from ignition C2015,
  ─► competition_outputs/blackout/                                  observed wind history, burn duration 6 steps
                                                                ─► thermal-likelihood run weights (ESS 25 %)
                                                                ─► Platt + max-F1 threshold (CAL01)
                                                                ─► competition_outputs/blackout_v2/
        └────────────────────────────────┬──────────────────────────────────┘
                     resources.py: 7 allocation policies, identical inputs
                     ─► /api/blackout/* (version=v1|v2) ─► /blackout dashboard
```

- **Separation:** the BLACKOUT engine is fully separate from the Nilgiris engine (`app/ml`, `ml_models/`, unchanged).
- **Lineage:** see `docs/BLACKOUT_DATA_LINEAGE.md`.

## 3. Dataset utilisation

All 10 CSVs are used in code; `docs/BLACKOUT_DATA_LINEAGE.md` maps each one to its consumers.

**Cleaning:**
- **Duplicates removed:** 1,354 thermal, 171 weather, 90 terrain and 120 transition rows.
- **Units:** pct → fraction, km/h → m/s, ft → m.
- **Invalid values:** `-999` sentinels; wind-direction codes 400, 721 and −45; speeds over 40 m/s; humidity outside 0–100.
- **Imputation:** fuel values imputed by land-cover median, with missing-value flags.

**Wired in this round:**
- `sensor_sources.csv` was previously loaded but never used. It now validates the thermal sources and their feature order, and supplies sensor types to the UI.
- `checkpoints.csv` now supplies the forecast horizons (validated equal to 3 and 6).

**Not used by v2:** temperature and humidity. The historical transitions that define fire behaviour contain neither.

## 4. AI / ML methodology

**v1 (baseline, unchanged artifacts)**
- **Models:** two-stage CAL01 models selected by forward-chaining PR-AUC with a one-SE rule.
  - Stage 1 is affected_now (HistGradientBoosting).
  - Stage 2 is burning_now (Random Forest) and new_affected_3/6 (mean-field physics rules), using fire-front features built from the out-of-fold stage-1 map.
- **Next-step ignition model** (shared by v1 and v2): logistic regression on `historical_transitions.csv`, GroupKFold over 120 scenarios. PR-AUC 0.578 against a base rate of 0.197.

**v2 (optimised, primary).** No new model is trained.
- **Simulation:** the saved transition model drives a stochastic cellular automaton.
  - 400 runs from the step-0 ignition cell, one update per 10-minute step.
  - Wind comes from the per-step observed field, using only packets with `available_step ≤ cutoff`; after the cutoff the last field persists.
  - A cell burns for 6 steps, then stops spreading.
- **Assimilation:** each run is weighted by the quality-weighted likelihood of every available thermal reading. The weighting strength is chosen per checkpoint, without labels, so that 25 % of the runs remain effective.
- **Calibration:** Platt scaling and a max-F1 threshold.
  - Forward evaluation fits them on earlier CAL01 checkpoints only.
  - Blind outputs use all five CAL01 checkpoints.

**How v2 was found** (pre-registered experiments; scripts in `app/competition/blackout/experiments/`):
1. **`physics_v2`:** mean-field vs stochastic ensemble, with burn duration chosen **on CAL01 cutoff 18 only**.
   - The deployed mean-field propagation predicted about twice the true burned area (2,594 vs 1,211 cells at cutoff 42) and blurred direction.
   - The ensemble matches true counts in all eight directions (1,341 vs 1,211).
2. **`assimilation`:** fixed tempering. The value chosen on cutoff 18 (0.1) collapsed to about one effective run by cutoff 30 and made later checkpoints worse. **Rejected.**
3. **`assimilation` adaptive:** tempering to a target effective sample size of {10, 25, 50} %, selected on cutoff 18. 25 % chosen.
4. **Adoption rule, fixed before the comparison:** v2 becomes primary if mean forward PR-AUC improves by ≥ 0.02 and affected_now does not drop by more than 0.01. Result: +0.115 and +0.016, so **v2 adopted**.

## 5. Physics simulation methodology

| Aspect | Implementation | Verified by |
|---|---|---|
| Neighbour spread | 8 neighbours, P(ignite) from the transition model: target fuel and moisture, slope source → target, wind projected on the spread direction, distance (100 / 141 m) | `test_slope_and_fuel_effects_follow_transition_data` |
| Wind direction | Downwind centroid displacement > 1 cell for winds from 270°, 90°, 180° and 0° | `test_ensemble_spreads_downwind_for_each_wind_direction` (4 cases) |
| Wind shifts | Per-step station wind (latest packet with event_step ≤ step, available ≤ cutoff), IDW to cells; transition matrix recomputed per wind regime | `test_ensemble_probs_ignore_future_packets` |
| Terrain | Elevation (ft → m), slope from the 100 m DEM; uphill raises ignition | Transition-model test |
| Fuel | Density and moisture per cell; rock unburnable | Ensemble burnable assertion |
| Burnout | Burn 6 steps, then no spreading; burning ≤ affected | `test_ensemble_is_deterministic_bounded_and_burns_out` |
| Spread bound | At most 1 Chebyshev cell per step (no spotting); feasibility mask max(\|Δr\|, \|Δc\|) ≤ t + h | Mask tests; ensemble bound test |
| Future conditions | Last observed wind persisted; no future packet read | Future-corruption tests |

**Western weakness (diagnosed and fixed).** The sector audit (`robustness.json`) shows the change in affected_now recall at deployed thresholds, CAL01 30–66:

| Sector | v1 recall | v2 recall |
|---|---|---|
| W | 0.873 | **0.965** |
| SW | 0.792 | **0.986** |
| S | 0.804 | **0.998** |

- **Cause:** mean-field over-diffusion. Fractional "partly burning" cells push spread pressure everywhere, so the observed western and south-western elongation was diluted.
- **New weakness:** v2 recall is lower in the E sector (0.836 vs 0.904). For new_affected_6 it is very low in the S sector (0.013).

## 6. Wind-shift intelligence

**Dashboard.** For each checkpoint the dashboard shows:
- the observed wind direction and speed history (packets only, up to the cutoff);
- the current direction and the 12-step shift;
- per-station wind vectors on the grid;
- the predicted spread bearing (ignition → affected centroid);
- the predicted 60-minute advance bearing (affected → 6-step forecast centroid);
- for CAL01, the true spread bearing.

**Example:**
- **Observation.** At BLIND01 step 42, wind blows from 247° (toward about 67°).
- **Prediction.** The predicted 60-minute advance bearing is 71°.
- **Interpretation.** The page presents this as an association. The simulator uses wind as an input, but the bearings are not a causal estimate.

## 7. Multi-agent coordination and resource optimisation

**Agents and constraints.** The six units are agents with start cell, speed, capacity and cooldown.
- A unit must be off cooldown.
- It must arrive within the forecast window, in straight-line travel.
- It may take at most its capacity in cells.
- No cell is assigned twice: 0 conflicts in every final plan.
- Every policy re-plans at each checkpoint from the units' current positions.

**Policies:**
- **`nearest`:** baseline.
- **`greedy_current`:** the deployed plan shown on the map.
- **`global_marginal`:** sequential best marginal gain.
- **`hungarian`:** optimal simultaneous unit-to-cluster assignment (scipy `linear_sum_assignment`, with conflict repair).
- **`hungarian_penalty_k`:** risk covered minus k × km travelled. k ∈ {0.5, 1, 2} are fixed points on a trade-off curve, not tuned.

**Benchmark on v2 predictions** (all checkpoints, identical inputs; `blackout_v2/resources/benchmark.json`):

| Scenario | Policy | Predicted risk covered | High-risk uncovered | Travel km | Mean arrival min |
|---|---|---|---|---|---|
| BLIND01 | nearest | 100.3 | 82 / 82 | **28.3** | **11.8** |
| | global_marginal | **126.1** | **49** / 82 | 58.2 | 24.4 |
| | hungarian | 125.8 | **49** / 82 | 59.5 | 24.9 |
| | hungarian_penalty_0.5 | 118.3 | 65 / 82 | 39.8 | 16.5 |
| BLIND02 | nearest | 101.7 | 174 / 187 | **28.3** | **12.0** |
| | global_marginal | **131.7** | 104 / 187 | 72.5 | 30.0 |
| | hungarian | 131.7 | **102** / 187 | 72.9 | 30.2 |
| | hungarian_penalty_0.5 | 120.8 | 122 / 187 | 42.8 | 17.9 |
| CAL01 (30–66) | nearest | 98.8 | 459 / 519 | **23.5** | **12.2** |
| | global_marginal | 122.4 | 391 / 519 | 64.0 | 32.6 |
| | hungarian_penalty_0.5 | **123.7** | **390** / 519 | 37.3 | 19.9 |

**Policy comparison.**
- **Hungarian vs global_marginal:** Hungarian matches global_marginal within ±0.4 risk units.
- **Balanced policy (penalty 0.5) vs global_marginal:**
  - BLIND01/02: 92–94 % of global_marginal's coverage with 59–68 % of its travel, arriving 8–12 minutes earlier.
  - CAL01: it covers the most risk outright (123.7) with 58 % of global_marginal's travel.
- **Overall:** no policy dominates on every metric.
- **Comparability:** v1 and v2 benchmark numbers are not directly comparable, because the calibrated probabilities, and so the candidate pools, differ.

**Intervention: what-if only.**
- **Why only what-if:** the data contain no measurement of what a unit does to a fire, so burned-area and containment claims are not made.
- **What was simulated** (`experiments/intervention_whatif.py`, `intervention_whatif.json`): assigned not-yet-burning cells have their ignition probability reduced by an **assumed** effectiveness e ∈ {0.5, 1.0} from the unit's arrival step. The run uses the same random draws and weights with and without treatment.

| Scenario | Expected new cells within 60 min, no intervention (sum over checkpoints) | Policy | Spared at e = 0.5 | Spared at e = 1.0 |
|---|---|---|---|---|
| CAL01 | 1446.8 | nearest | 50.3 | 123.4 |
|  |  | greedy_current | 39.6 | 92.0 |
|  |  | global_marginal | 37.6 | 90.1 |
|  |  | hungarian | 37.2 | 90.1 |
|  |  | hungarian_penalty_0.5 | 48.7 | 121.0 |
| BLIND01 | 1719.1 | nearest | 56.7 | 133.7 |
|  |  | greedy_current | 47.5 | 111.2 |
|  |  | global_marginal | 60.0 | 141.7 |
|  |  | hungarian | 58.3 | 140.8 |
|  |  | hungarian_penalty_0.5 | 63.3 | 153.9 |
| BLIND02 | 1697.2 | nearest | 56.9 | 139.7 |
|  |  | greedy_current | 52.6 | 119.8 |
|  |  | global_marginal | 54.2 | 132.2 |
|  |  | hungarian | 55.4 | 136.5 |
|  |  | hungarian_penalty_0.5 | 62.3 | 147.3 |

**What the what-if shows** (inside the model):
- **Balanced policy:** `hungarian_penalty_0.5` spares the most cells on BLIND01 and BLIND02, and is a close second to `nearest` on CAL01.
- **Coverage maximisers:** the policies that maximise predicted-risk coverage (`global_marginal`, `hungarian`) spare fewer cells than the faster-arriving policies on CAL01 and BLIND02.
- **Why:** arriving before the fire reaches a cell matters as much as how much predicted risk is covered.
- **Scale:** even at an assumed 100 % effectiveness, the best policy spares about 8–9 % of the cells the model expects to become newly affected.

These are comparisons inside a model under an assumed effectiveness, not predictions of real outcomes.

## 8. Quantitative results

**Forward PR-AUC** (CAL01; tested on 30 / 42 / 54 / 66; v2 calibrated on earlier checkpoints only; `blackout_v2/evaluation.json`):

| Target | Base rate | v1 per checkpoint | v1 mean | v2 per checkpoint | **v2 mean** | v2 P / R / F1 (forward thresholds) | v2 Brier |
|---|---|---|---|---|---|---|---|
| affected_now | 0.43 | .915 / .942 / .952 / .979 | 0.947 | .968 / .947 / .963 / .974 | **0.963** | 0.870 / 0.944 / **0.905** | 0.056 |
| burning_now | 0.09 | .352 / .430 / .215 / .202 | 0.300 | .602 / .518 / .384 / .280 | **0.446** | 0.427 / 0.549 / **0.473** | 0.062 |
| new_affected_3 | 0.05 | .123 / .229 / .099 / .133 | 0.146 | .331 / .309 / .164 / .218 | **0.255** | 0.295 / 0.256 / **0.269** | 0.045 |
| new_affected_6 | 0.10 | .227 / .319 / .181 / .281 | 0.252 | .581 / .497 / .306 / .374 | **0.440** | 0.454 / 0.451 / **0.451** | 0.069 |
| **Mean of 4** | | | **0.411** | | **0.526** | | |

**Notes on these figures:**
- **The two headline numbers.** "0.947" and "0.411" were recomputed from the v1 fold records (`robustness.json`):
  - 0.947 = mean of 0.9146 / 0.9425 / 0.9523 / 0.9794;
  - 0.411 = the unweighted mean over the four targets, not a single model's score.
- **Seed stability.** Re-running v2 with a different seed changes per-checkpoint PR-AUC by at most 0.010 (affected) to 0.030 (new ≤ 6).
- **Over-flagging reduced.** At CAL01 cutoff 54, v2 predicts 189 cells newly affected within 3 steps against 226 true; v1 predicted 871.
- **Calibration.** Forward-calibrated deciles for affected_now go from 0.85 predicted → 0.81 observed up to 1.00 → 0.99.

## 9. Limitations

1. **One labelled scenario.**
   - v1 and v2 are compared on the same CAL01 checkpoints, so there is no untouched labelled holdout.
   - v2's two settings (burn duration and ESS target) were chosen on cutoff 18 only.
   - Blind performance is unknown.
2. **Model assumption.** v2 assumes the fire spreads to the 8 neighbours with the historical transition probabilities, has no spotting, and that the last observed wind persists for 60 minutes. If the blind scenarios break these assumptions, v2 can be worse than v1. v1 is kept and served (`?version=v1`) as a fallback.
3. **Monte-Carlo noise:** up to ±0.03 PR-AUC between seeds.
4. **Directional gaps.** v2 has lower east-sector recall for affected_now. For new_affected_6 it has almost no recall south of the ignition on CAL01.
5. **Short-horizon forecasts remain the weakest targets** (new ≤ 3 PR-AUC 0.255 against a base rate of 0.05).
6. **Resources.** Coverage and logistics only. The what-if results depend entirely on the assumed effectiveness.
7. **Unknowns.** The official scoring rule and submission format are not supplied; thresholds maximise F1 and the files follow the truth schema. The reference-weather hour → step mapping is unknown (used only as a fallback).

## 10. Reproducibility (Windows, offline)

| Item | Command / location |
|---|---|
| Launch app | `powershell -ExecutionPolicy Bypass -File E:\FIRELINE-360\scripts\start_fireline.ps1` → http://localhost:5173/blackout |
| v1 outputs (kept) | `backend/competition_outputs/blackout/` (manifest 38 hashes); models `backend/competition_models/blackout/` (cal01 `4e4208d2c7fd487d…`, transition `7e2dd7b05ff506d8…`) |
| v2 outputs (primary) | `backend/competition_outputs/blackout_v2/`: `predictions/{BLIND01,BLIND02}/cutoff_{18..66}.csv`, `predictions/submission_{BLIND01,BLIND02,CAL01}.csv`, `calibration.json`, `raw/*.npz`, `resources/`, `evaluation.json`, `manifest.json` |
| Snapshot before this round | `backend/competition_archive/v1_final_2026-12-22/` |
| Regenerate v2 | `cd backend; venv\Scripts\python.exe -m app.competition.blackout.pipeline_v2` (≈ 2–3 min CPU, deterministic seeds) |
| Experiments | `venv\Scripts\python.exe -m app.competition.blackout.experiments.<physics_v2 \| assimilation \| intervention_whatif \| robustness>` |
| Tests | `cd backend; venv\Scripts\python.exe -m pytest -q` · `cd frontend; npx tsc --noEmit; npm run build` |
| Offline | No network call anywhere in the competition path; `test_competition_inference_and_api_run_with_network_blocked` blocks non-loopback sockets while running v2 inference, allocation and the API |

**API** (read-only):

| Endpoint | Returns |
|---|---|
| `/api/blackout/status` | Summary, v1/v2 comparison and decision |
| `/api/blackout/scenarios` | Scenarios and checkpoints |
| `/api/blackout/{scenario}/{cutoff}?version=v1\|v2` | Predictions, observed thermal grid, station wind, spread bearings, unit plan; truth for CAL01 only |
| `/api/blackout/benchmark?version=` | Policy benchmark and what-if (v2) |
| `/api/blackout/analysis` | Experiment reports |

## 11. Judge demonstration (≈ 4 minutes)

Open http://localhost:5173/blackout. The numbered chips at the top follow this order.

1. **Headline tiles.** v2 mean PR-AUC 0.526 vs v1 0.411; affected 0.963; new ≤ 6 0.440; the balanced allocation gain.
2. **Pick scenario and checkpoint.** Select BLIND01, step 42.
3. **Observed data.** View → *Observed thermal detections*. Cyan = sensor readings available at the cutoff.
4. **Predicted state.** View → *Predicted probability*. Layer → *Affected now*, then *Burning now*. Orange = prediction. White ✕ = ignition.
5. **Forecasts.** Layer → *New affected ≤ 3 / ≤ 6 steps*. Blue arrows show station wind; the pink arrow shows the predicted advance.
6. **Wind-shift panel.** The direction chart shows the shift around step 25. The table puts the wind next to the predicted spread bearings.
7. **Units.** White outlined cells and U1–U6 labels; the unit table below gives travel, arrival and cooldown.
8. **Baseline vs optimised.** Per-checkpoint v1 vs v2 table, plus nearest / balanced / max-coverage cards.
9. **Policy benchmark.** Seven policies, followed by the clearly labelled what-if table.
10. **Ground truth.** Switch to CAL01, View → *Prediction vs CAL01 truth*. Green = correct, red = false alarm, blue = missed. Tick *show v1 alongside* to compare the two versions.
11. **Limitations panel** at the bottom.
