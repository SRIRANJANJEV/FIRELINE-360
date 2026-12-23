# PS1 "THE BLACKOUT: Wind Shift" — Competition Status (final audit)

Last updated: 2026-12-22. All figures below come from these artifacts of the final pipeline run (generated 13:32:06 UTC, 560 s):
- `backend/competition_outputs/blackout/evaluation.json`
- `transition_model.json`
- `resources/benchmark.json`
- `backend/data/competition/blackout/physics_experiment.json`

## 1. Verified completed features

| Feature | Evidence |
|---|---|
| Data audit of all 10 CSVs; ZIP untouched; raw-file hashes verified by test | `docs/BLACKOUT_DATA_AUDIT.md`, `raw_manifest.json` |
| Cleaning | Units (pct→fraction, km/h→m/s, ft→m), `-999` / NaN / invalid codes, exact-duplicate removal with conflict check, imputation flags (`data.py`) |
| Temporal gate | Single `available()` filter (`available_step <= cutoff`); leakage tests on the final feature set (§2) |
| Features | 73 per cell. Thermal windows and per-sensor quality, latency and disagreement; neighbourhoods; IDW weather; terrain and fuel; wind-relative spread; iterative ignition-based propagation |
| Next-step ignition model | Validated across 120 historical scenarios |
| Two-stage CAL01 models | Forward-chaining selection, one-SE rule, out-of-fold stacking |
| Blind inference | 10 checkpoints (BLIND01/02 × 18/30/42/54/66). Reproduced exactly from saved artifacts |
| Feasibility mask | Exact constraint and boundary tests (§3) |
| Resource allocation | 3-policy benchmark on identical inputs (§4) |
| API | `/api/blackout/{status,scenarios,benchmark,<scenario>/<cutoff>}`; truth only for CAL01, under a separate key; benchmark with trade-off guidance |
| UI | `/blackout` page: selectors, probability / thresholded / truth-comparison maps, wind compass and history, sensor table, unit plan, policy benchmark panel |

## 2. Model metrics and validation methodology

**Validation:**
- **Data:** CAL01 is the only labelled scenario. Training uses 5 checkpoints × 3,890 burnable cells (19,450 rows).
- **Primary split:** forward chaining. Train on checkpoints earlier than *c* and test on *c* ∈ {30, 42, 54, 66}, 3,890 rows each.
- **Reported figure:** the mean of the 4 per-checkpoint PR-AUCs.
- **Secondary:** spatial block CV (16 blocks of 16×16 cells).
- **Thresholds:** max-F1 from inner CV, then Platt calibration.
- **Stacking:** stage-1 (affected) inputs to stage 2 are always out-of-fold.
- **Cross-scenario validation** is possible only for the next-step ignition model.

| Target | Final model (one-SE rule) | Forward PR-AUC (per cutoff 30/42/54/66) | Best baseline | Base rate | Forward ROC-AUC | Spatial PR-AUC |
|---|---|---|---|---|---|---|
| affected_now | HGB, **full** feature set | **0.947** (0.915/0.942/0.952/0.979) | 0.709 | 0.434 | 0.961 | 0.953 |
| burning_now | RF, transferable | **0.300** (0.352/0.430/0.215/0.202) | 0.244 (physics front) | 0.087 | 0.821 | 0.433 |
| new_affected_3 | physics-front rule (no ML) | **0.146** (0.123/0.229/0.099/0.133) | 0.146 | 0.053 | 0.803 | 0.213 |
| new_affected_6 | physics-front rule (no ML) | **0.252** (0.227/0.319/0.181/0.281) | 0.252 | 0.098 | 0.811 | 0.355 |
| next-step ignition | Logistic Regression | **0.578** (GroupKFold over 120 historical scenarios) | 0.197 | 0.197 | 0.832 | — |

The **0.411** quoted for "Variant C" is the unweighted mean of the first four forward PR-AUCs. It is a decision aggregate, not the score of any single model.

**Deployed thresholds** (forward out-of-fold predictions, cutoffs 30–66):

| Target | Threshold | Precision | Recall | F1 | Brier |
|---|---|---|---|---|---|
| affected_now | 0.416 | 0.882 | 0.867 | **0.875** | 0.0815 |
| burning_now | 0.168 | 0.254 | 0.546 | 0.346 | 0.0705 |
| new_affected_3 | 0.087 | 0.140 | 0.587 | 0.226 | 0.0478 |
| new_affected_6 | 0.130 | 0.245 | 0.684 | 0.360 | 0.0803 |

- **affected_now on its calibration source** (spatial OOF, all 5 checkpoints): P 0.898, R 0.933, F1 0.915, Brier 0.0457.
- **Calibration deciles** (predicted → observed): 0.555 → 0.540, 0.911 → 0.910, 0.975 → 0.976. These come from the spatial OOF calibration data, despite the field name `forward_oof_calibration_deciles`.
- **Weakest checkpoint:** cutoff 30 (recall 0.49), where the forward model has only cutoff 18 to learn from.

**Audit findings and corrections in this round:**

1. **The earlier "affected F1 0.68"** came from a threshold fitted on all-checkpoint (spatial) scores being applied to forward-fold scores. Those come from models trained on fewer checkpoints and run systematically lower. It was a threshold-transfer effect, not leakage. After the changes below, forward F1 at the deployed threshold is 0.875.
2. **Checkpoint-identity leakage risk.** `wx_age_mean`, `wind_shift_12` and `wind_ms_change_12` are constant within a checkpoint and differ across all 5, so they can act as checkpoint IDs. They were removed from the transferable set. No feature reads labels; the only mention of `calibration_truth` in `features.py` is a docstring.
3. **Physics upgrade (controlled experiment, rule fixed in advance).** Added iterative propagation from the step-0 ignition, stepped every 10 minutes with time-varying observed wind. Burn duration D = 12 steps was fitted **only on cutoff-18 labels**, which are never a forward test fold.
   - Physics alone is weaker than the trained models (affected 0.75 vs 0.93).
   - As features it improved every target. The rule was "adopt if mean forward PR-AUC improves and affected_now does not drop > 0.01".

   | Target (forward PR-AUC) | Previous | B: identity features removed | C: + physics (adopted) |
   |---|---|---|---|
   | affected_now | 0.932 | 0.924 | **0.947** |
   | burning_now | 0.193 | 0.226 | **0.300** |
   | new_affected_3 | 0.099 | 0.133 | **0.146** |
   | new_affected_6 | 0.156 | 0.238 | **0.252** |
   | **Mean** | — | 0.380 | **0.411** |

4. **Western spread at CAL01 cutoff 30.** Wind conventions were verified correct:
   - The truth centroid moves toward 238–260° under ~70° wind, then north-west after the shift.
   - The old features used only the *latest* wind plus sparse thermal readings, so burned-out cells upwind of the current front were invisible.
   - The ignition-based propagation with the wind history addresses this. CAL01 cutoff-42 predicted affected is now 1,204 vs 1,211 true (previously 755).
   - Cutoff 30 remains the weakest point.

## 3. Physics simulation capabilities and feasibility mask

**Propagation.** `spread.propagate_from_ignition` runs a mean-field iterative spread on the 64 × 64 grid.
- One update per 10-minute step from the step-0 ignition cell (C2015) to the cutoff, then 3 and 6 forecast steps.
- Each step uses the wind field observed by the cutoff (latest station observation with event_step ≤ step, among packets with available_step ≤ cutoff, interpolated by IDW).
- After the cutoff the last wind persists; no future observations are used.
- Ignition probabilities per neighbour come from the transition model: fuel, moisture, slope from source to target, wind projected onto the source→target direction, and distance.
- Cells burn for 12 steps, then stop spreading.

**Verified by tests:**
- one iteration per step (cutoff + 6);
- monotone affected area and burn-out;
- downwind spread more than 2× upwind;
- uphill and drier/denser fuel raise ignition probability;
- future weather has no effect;
- wind-from-270° pushes spread toward +col.

**What the system shows, and how each is labelled:**
- **Observed sensor detections:** thermal packets, summarised as sensor availability in `meta/`.
- **Predicted burning / affected:** model outputs (`p_*` and binary columns).
- **Simulated future propagation:** physics features `phys_*` and `fa_sim*`; used as model inputs and directly as the new_affected predictors.
- **Ground truth:** CAL01 labels, returned only as `ground_truth` by the API and drawn separately in the UI.

**Feasibility mask (exact).** A cell (r, c) may be predicted affected at cutoff *t* with horizon *h* ∈ {0, 3, 6} only if

  max(|r − r₀|, |c − c₀|) ≤ t + h, where (r₀, c₀) is the catalogued step-0 ignition cell.

- **Basis.** Historical transitions contain only 8-neighbour hops (100 m / 141.42 m) per step, so fire moves at most 1 Chebyshev cell per 10 minutes. All three scenarios share `initial_step = 0` and C2015.
- **Not CAL01-derived.** CAL01 is used only to confirm the mask is never violated; its observed maximum rate is ~0.56 cells/step.
- **Wind-independent**, so valid under any wind shift.
- **Binding range.** It binds only at cutoffs 18 and 30 (a 37 × 37 square at 18) and covers the whole grid from cutoff 32 on.
- **Assumption:** no spotting (long-range embers). Nothing in the data shows spotting; if the blind scenarios contained it, the mask would suppress valid predictions.
- **Tested:** boundary cell allowed, next cell masked, diagonal allowed, (2k+1)² count, saturation at 66, identical for all scenarios.

## 4. Resource-optimisation benchmark

Identical inputs for all policies: the same final predictions, unit start cells, speed, capacity, cooldown, horizon and candidate pool.
- `nearest` (baseline): each unit takes the at-risk cells nearest to it.
- `greedy_current` (deployed): fastest unit first takes the highest-risk reachable cell.
- `global_marginal`: repeatedly assigns the (unit, cluster) pair with the largest predicted risk covered.

| Scenario | Policy | Predicted risk covered | High-risk (p ≥ 0.5) cells uncovered | Travel (km) | Mean arrival (min) | Utilisation |
|---|---|---|---|---|---|---|
| CAL01 (70 high-risk) | nearest | 69.5 | 63 | **19.0** | **9.7** | 1.0 |
| | greedy_current | 83.4 | 41 | 45.0 | 23.0 | 1.0 |
| | global_marginal | **89.0** | **31** | 53.3 | 27.2 | 1.0 |
| BLIND01 (29 high-risk) | nearest | 85.3 | 27 | **27.1** | **11.3** | 1.0 |
| | greedy_current | 96.0 | 13 | 64.7 | 26.9 | 1.0 |
| | global_marginal | **106.1** | **11** | 63.2 | 26.6 | 1.0 |
| BLIND02 (39 high-risk) | nearest | 84.4 | 39 | **29.0** | **12.2** | 1.0 |
| | greedy_current | 98.7 | 22 | 65.2 | 27.2 | 1.0 |
| | global_marginal | **107.0** | **18** | 66.0 | 27.2 | 1.0 |

**No policy is superior on every metric.**
- `global_marginal` covers 24–28 % more predicted risk than `nearest` and leaves the fewest high-risk cells uncovered.
- It travels **2.3–2.8× farther** and arrives about 15 minutes later.
- `greedy_current` sits between them.
- **Burned area and time to containment were not simulated or measured.** The supplied data contain no information on what a unit does to fire spread, so any suppression effect would be invented.

## 5. Output locations (`backend/competition_outputs/blackout/`)

- **Blind predictions:**
  - `predictions/BLIND01/cutoff_{18,30,42,54,66}.csv`
  - `predictions/BLIND02/cutoff_{18,30,42,54,66}.csv`
  - `predictions/submission_BLIND01.csv`, `predictions/submission_BLIND02.csv` (truth-shaped)
- **CAL01 out-of-fold:** `predictions/CAL01/cutoff_{30,42,54,66}.csv` (cutoff 18 has no honest out-of-fold prediction) and `predictions/submission_CAL01.csv`.
- **Other outputs:** `meta/*.json` (wind, sensors), `resources/{CAL01,BLIND01,BLIND02}.json`, `resources/benchmark.json`, `evaluation.json`, `transition_model.json`, `manifest.json` (38 entries, all verified).
- **Models** (`backend/competition_models/blackout/`, git-ignored; regenerate with the pipeline):
  - `cal01_models.joblib`, SHA-256 prefix `4e4208d2c7fd487d`
  - `transition_model.joblib`, prefix `7e2dd7b05ff506d8`

**Plausibility counts** (affected cells; a sanity check, not accuracy):

| | 18 | 30 | 42 | 54 | 66 |
|---|---|---|---|---|---|
| CAL01 truth | 170 | 569 | 1,211 | 2,060 | 2,920 |
| CAL01 out-of-fold | — | 293 | 1,204 | 2,414 | 2,732 |
| BLIND01 | 125 | 555 | 1,279 | 2,215 | 3,050 |
| BLIND02 | 177 | 602 | 1,316 | 2,178 | 3,131 |

## 6. Known scientific limitations

1. **One labelled scenario.** Checkpoint-model performance on BLIND01/02, whose wind shifts go to 245° and 316°, is unknown.
2. **Full feature set for affected_now.** It was chosen by the one-SE rule (0.947 vs 0.943 transferable) and includes elapsed time, distance to ignition and absolute wind. These may transfer worse to scenarios with different wind histories.
3. **Weak new-affected forecasts.** They are best served by a physics rule (PR-AUC 0.146 / 0.252 vs base rates 0.053 / 0.098). Precision is low, and deployed thresholds over-flag (e.g. CAL01 cutoff 54: 871 predicted vs 226 true new-within-3).
4. **Burning-now has large checkpoint variance** (0.20–0.43). Its spatial-CV figure (0.43) is optimistic.
5. **Physics simplifications.** Mean-field spread treats neighbour ignitions as independent; no spotting; burn duration (12 steps) fitted on one checkpoint; wind persisted after the cutoff; straight-line travel for units.
6. **Unknown inputs.** The reference-weather hour → scenario step mapping is unknown (used only as a fallback). Grid north-up orientation is inferred from x/y and is consistent internally.
7. **Resources.** No effectiveness model, so containment benefit is unmeasured.

## 7. Exact test and build results (final run)

| Check | Result |
|---|---|
| `python -m compileall app` | exit 0 |
| `pytest -q` (whole backend) | **122 passed** (final submission run) |
| `pytest -q tests/test_blackout.py` | **38 passed** (25 original + 6 mask, 4 physics, 2 benchmark, 1 benchmark API) |
| Physics + mask subset | 10 passed |
| Leakage subset (future thermal/weather, availability, control, propagation) | 4 passed |
| Nilgiris regression (`test_ml_pipeline`, `test_ml_optimization`, `test_risk_integration`, `test_firms_service`) | 30 passed |
| Native scripts | `start_backend.ps1` served `/api/blackout/status` (port 8012); `start_frontend.ps1` Vite ready in 292 ms, listening (port 5175) |
| Integrity | ZIP SHA-256 unchanged; NASA key in 0 files outside `backend/.env`; project is not a git repository |
| `npx tsc --noEmit` / `npm run build` | exit 0 / built |
| Blind reproducibility, all 10 checkpoints recomputed from saved artifacts | max prob diff 0.0, 0 binary mismatches |
| Live API | `/api/blackout/status` and 4 checkpoint routes → 200; CAL01 truth separate; blind truth null |
| Nilgiris engine | `ml_models/` unchanged since 17:20–17:21 (before this work); live model v2.0.0, validated; no Nilgiris module imports the competition package |

## 8. Remaining work for competition submission

1. **Confirm the official submission format and metric.** None is in the ZIP; our `submission_*.csv` follows the truth schema, and thresholds maximise F1.
2. **Decide the operating point** (precision vs recall) for burning/new-affected once the scoring rule is known.
3. **Resource policy:** choose based on the organisers' priority (coverage vs response time). Do not claim containment.
4. **Optional:** sensitivity analysis on burn duration and on the full-vs-transferable choice for affected_now. This can only be informed by CAL01; never tune on blind outputs.

## Readiness against the official evaluation criteria (evidence-based)

| Criterion | Status | Evidence / gap |
|---|---|---|
| Use every relevant dataset | ✅ | All 10 CSVs used. Reference weather is a fallback prior only (time mapping unknown). |
| Data cleaning (units, sentinels, missing, duplicates) | ✅ | Audit doc + 9 data tests |
| No future information at checkpoints | ✅ | Single gate; byte-identical features under future-packet corruption; propagation test |
| Supervised models with appropriate validation | ✅ (with stated limits) | Forward chaining + spatial CV + 120-scenario CV for ignition; one labelled scenario |
| Baseline comparison (LR / RF / HGB / baselines) | ✅ | All five targets; physics rule wins two targets outright |
| Imbalance, PR-AUC, ROC, F1, calibration | ✅ | §2 |
| Blind predictions, reproducible, separate from metrics | ✅ | 10 files; exact recomputation; never evaluated |
| Wind-shift intelligence | ✅ | Time-varying wind propagation and wind history/shift; no causal claims |
| Resource optimisation | ⚠️ partial | Constraint-respecting allocation + 3-policy benchmark. **Containment effectiveness not measurable from the supplied data.** |
| Dashboard integration | ✅ | `/blackout` page; predictions vs truth clearly separated |
| Automated tests | ✅ | 37 competition, 121 total |
| Predictive skill | ⚠️ mixed | affected_now strong (0.947 vs 0.434 base). burning / new-affected only modestly above base rates; blind performance unknown |


Final submission document: `docs/BLACKOUT_FINAL_SUBMISSION.md`.
