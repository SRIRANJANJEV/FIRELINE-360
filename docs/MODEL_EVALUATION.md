# Model Evaluation — FIRELINE 360 satellite-detection probability model

> **Active model: v2.0.0 (HistGradientBoosting)**, see the v2 section at the end. The sections below describe v1.0.0 (Random Forest), now archived in `backend/ml_models/archive/1.0.0/`.

Generated 2026-12-22 from `backend/ml_models/evaluation_report.json`, `wildfire_model_metadata.json` and `bootstrap_vs_climatology.json`. All numbers below were produced by `python -m app.ml.train` on the real dataset; nothing is estimated or copied from elsewhere.

## What is predicted

For each 0.25° grid cell (16 cells, 76–77°E × 11–12°N) and UTC day D: the probability that NASA FIRMS **VIIRS S-NPP** (`VIIRS_SNPP_SP`) records ≥1 nominal/high-confidence thermal anomaly in the cell. **This is not a probability of a confirmed wildfire.** A 0 label means "nothing detected by that sensor", not "no fire".

## Dataset

| Item | Value |
|---|---|
| Period | 2013-01-01 → 2026-09-30 (5,021 days; all 1,005 five-day FIRMS chunks downloaded, 0 missing days) |
| FIRMS detections in bbox | 9,904 (nominal 8,181 · low 1,131 · high 592; day 7,028 · night 2,876), 0 duplicates |
| Cell-days | 80,022 (314 low-confidence-only cell-days dropped as ambiguous; 0 rows with missing features) |
| Positives | 3,124 (3.90 %) |
| Seasonality (positive rate by month) | Jan 4.8 % · **Feb 12.4 % · Mar 17.0 % · Apr 8.0 %** · May 1.6 % · Jun–Nov ≤ 0.4 % · Dec 1.4 % |
| Features | Open-Meteo archive (ERA5-based), weather of D-1 and earlier only (see ML_ARCHITECTURE.md) |
| Dataset SHA-256 | `81799d42a1f039a1c7032ca4419053057f5d61972f6c40584cacd0ff8d35a2c5` |

| Split | Years | Rows | Positives | Base rate |
|---|---|---|---|---|
| Train | 2013–2021 | 52,422 | 1,977 | 3.77 % |
| Validation | 2022–2023 | 11,633 | 403 | 3.46 % |
| Test | 2024–2026-09 | 15,967 | 744 | 4.66 % |

## Results

Validation years (sigmoid-calibrated on validation; threshold = max-F1 on validation):

| Model | PR-AUC | ROC-AUC | Precision | Recall | F1 | Brier |
|---|---|---|---|---|---|---|
| Logistic Regression (baseline) | 0.216 | 0.880 | 0.259 | 0.402 | 0.315 | 0.0297 |
| **Random Forest** (selected) | **0.280** | 0.881 | 0.376 | 0.325 | 0.349 | 0.0286 |
| HistGradientBoosting | 0.277 | 0.875 | 0.322 | 0.362 | 0.341 | 0.0289 |
| Climatology (cell × month rate) | 0.192 | 0.861 | 0.243 | 0.325 | 0.278 | 0.0303 |

Test years (evaluated once, thresholds fixed from validation):

| Model | PR-AUC | ROC-AUC | Precision | Recall | F1 | Brier | TP / FP / FN / TN |
|---|---|---|---|---|---|---|---|
| Logistic Regression | 0.222 | 0.873 | 0.261 | 0.371 | 0.307 | 0.0395 | 276 / 780 / 468 / 14,443 |
| **Random Forest (served)** | **0.243** | 0.874 | 0.339 | 0.200 | 0.252 | 0.0393 | 149 / 291 / 595 / 14,932 |
| HistGradientBoosting | 0.258 | 0.875 | 0.312 | 0.285 | 0.298 | 0.0388 | 212 / 468 / 532 / 14,755 |
| Climatology | 0.203 | 0.858 | 0.271 | 0.296 | 0.283 | 0.0401 | 220 / 591 / 524 / 14,632 |

Spatial generalisation (GroupKFold by cell, training years; mean PR-AUC / ROC-AUC): LR 0.235 / 0.873 · RF 0.218 / 0.873 · HGB 0.192 / 0.867. Fold PR-AUC ranges 0.12–0.31, so skill varies a lot between cells.

Uncertainty (RF − climatology test PR-AUC, bootstrap over test days, 1,000 resamples): **+0.040, 95 % CI [+0.021, +0.060]**; no resample ≤ 0. Per test year (RF vs climatology PR-AUC): 2024 0.310 vs 0.290 · 2025 0.223 vs 0.152 · 2026 0.181 vs 0.184.

Calibration (RF, test, deciles): predictions track observed rates at low probabilities; in the top deciles the model **under-predicts** (mean predicted 0.083 → observed 0.116; 0.187 → 0.232), consistent with the higher test-period base rate (4.7 % vs 3.5 % in validation).

Most important features (RF impurity): day-of-year (sin), previous-day ET0, 7-day ET0 sum, day-of-year (cos), 7-day mean minimum RH, 30-day precipitation, previous-day minimum RH.

## Acceptance gate (fixed before training, evaluated on test years)

| Criterion | Result |
|---|---|
| PR-AUC ≥ 2 × base rate (0.243 ≥ 0.093) | pass |
| ROC-AUC ≥ 0.70 (0.874) | pass |
| PR-AUC > climatology (0.243 > 0.203) | pass |
| **Overall** | **PASSED → model served (`validated: true`)** |

## Honest interpretation

- The model has real but **modest** skill: about +0.04 PR-AUC over a simple seasonal climatology. Most of its signal is seasonality plus dryness (ET0, humidity, rain).
- At the validation-chosen threshold the served RF has **lower test F1 than climatology** (0.252 vs 0.283; recall 0.20). Use the probabilities as a relative ranking of cells and days, not as a yes/no alarm.
- HistGradientBoosting scored slightly better than RF on test (0.258). The selection rule (validation PR-AUC) was fixed in advance, so RF is kept; swapping after seeing test results would bias the evaluation.
- High ROC-AUC (~0.87) mostly reflects the many easy negatives in the wet season; PR-AUC is the more informative metric here.

## Reproduce

```powershell
cd E:\FIRELINE-360\backend
venv\Scripts\python.exe -m app.ml.dataset_builder --start 2013-01-01 --end 2026-09-30
venv\Scripts\python.exe -m app.ml.train
```

---

# v2.0.0 — validation-only optimisation (2026-12-22, active model)

Script: `backend/app/ml/optimize.py`. Outputs: `backend/ml_models/candidates/2.0.0/` (`selection.json`, model, metadata, evaluation). v1 is archived byte-identical in `backend/ml_models/archive/1.0.0/`.

## Why v1 chose Random Forest

`train.py` selected the highest validation-year (2022–23) PR-AUC: RF 0.2801 vs HGB 0.2769. A day-clustered bootstrap on those validation days gives RF − HGB 95 % CI [−0.019, +0.025] (RF ahead in 64 % of resamples). The choice was therefore a coin-flip on a single 2-year window. HGB's higher *test* score (0.258 vs 0.243) could not be used to switch, because that would be selecting on test data.

## v2 protocol (fixed in code before test evaluation)

| Step | Rule |
|---|---|
| Candidates | 14 configs: LR (C 0.1, 1), RF (min_samples_leaf 20/50 × max_features sqrt/0.5), HGB (lr 0.05/0.1 × leaves 15/31 × min_samples_leaf 50/200) |
| Validation | rolling origin: for each year 2017–2023, train on all earlier years and score that year (7 folds; test years never used) |
| Selection | best mean fold PR-AUC, then a paired one-SE rule choosing the least complex equivalent model (LR < HGB < RF) |
| Calibration | Platt sigmoid on pooled out-of-fold predictions 2017–2023 |
| Threshold | max F1 on pooled calibrated out-of-fold predictions |
| Final fit | chosen config refit on 2013–2023 |
| Test (2024 → 2026-09) | evaluated once; same 3-criterion gate as v1; climatology built from the same training years (≤ 2023) |
| Promotion | iff the gate passes; previous artifacts archived first |

`selection.json` was written (timestamp 11:50:23 UTC) before the test metrics were computed; a regression test checks this ordering.

## Validation results (mean PR-AUC over 7 yearly folds)

| Config | Mean | Folds 2017 … 2023 |
|---|---|---|
| **hgb_lr0.05_leaves31_msl50 (chosen)** | **0.262** | .259 .332 .402 .181 .127 .187 .343 |
| rf_leaf20_mf0.5 | 0.261 | .255 .307 .396 .177 .126 .211 .352 |
| hgb_lr0.05_leaves15_msl50 | 0.260 | .213 .343 .406 .184 .131 .198 .346 |
| rf_leaf20_mfsqrt (≈ v1 config) | 0.258 | .242 .323 .397 .171 .119 .206 .349 |
| lr_C0.1 | 0.209 | .176 .231 .362 .162 .124 .139 .266 |
| climatology | 0.197 | .175 .243 .333 .119 .119 .122 .266 |

- 10 of 14 configs (all RF and most HGB) were within one paired SE of the best, so RF and HGB are effectively tied. LR was clearly worse (outside the SE).
- The rule picked the least complex equivalent family (HGB), and within it the best mean, which was also the overall best.

## Threshold, calibration and missed positives (validation folds only)

| Threshold | Precision | Recall | F1 | Cell-days flagged |
|---|---|---|---|---|
| 0.05 | 0.136 | 0.777 | 0.232 | 7,939 |
| 0.10 | 0.189 | 0.632 | 0.291 | 4,660 |
| 0.15 | 0.245 | 0.506 | 0.330 | 2,887 |
| **0.175 (chosen)** | **0.272** | **0.443** | **0.337** | 2,270 |
| 0.20 | 0.294 | 0.367 | 0.326 | 1,740 |
| 0.30 | 0.377 | 0.129 | 0.192 | 478 |

- **Calibration** (out-of-fold deciles, mean predicted → observed): …0.032 → 0.036, 0.076 → 0.064, 0.201 → 0.205. It is well calibrated after Platt scaling, and the test top decile is 0.225 → 0.237. v1 under-predicted: 0.187 → 0.232.
- **Missed positives (recall at the threshold):**
  - By detections in the cell-day: 1 detection 0.35 · 2–3 detections 0.50 · ≥4 detections 0.65.
  - By month: Feb 0.51 · Mar 0.67 · Apr 0.33 · Jan 0.00 (151 positives) · Dec 0.00 (48) · May–Nov 0.00 (87).
  - Off-season and single-detection events are largely missed, because the seasonal signal dominates.

## Geographic generalisation (leave-one-cell-out, development years, chosen config)

Mean PR-AUC 0.225 over the 16 cells (all have ≥ 55 positives). No cell falls below 2× its base rate. The weakest cells (PR-AUC, base rate, cell centre):

| Cell | PR-AUC | Base rate | Centre (lat, lon) |
|---|---|---|---|
| r0c0 | 0.045 | 0.014 | 11.125, 76.125 |
| r2c0 | 0.120 | 0.016 | 11.625, 76.125 |
| r3c3 | 0.129 | 0.034 | 11.875, 76.875 |
| r2c3 | 0.140 | 0.033 | 11.625, 76.875 |
| r3c2 | 0.153 | 0.028 | 11.875, 76.625 |

The strongest cells are r0c2 0.487, r2c1 0.410, r1c2 0.390 and r1c1 0.306. On the test years the weakest cells were r0c0 0.10, r3c0 0.12, r3c1 0.12, r2c3 0.12 and r2c0 0.12.

## Before / after on the test years (2024 → 2026-09, n = 15,967, base rate 0.0466)

| | v1 Random Forest | **v2 HistGradientBoosting** | Climatology (≤ 2021) | Climatology (≤ 2023) |
|---|---|---|---|---|
| PR-AUC | 0.243 | **0.276** | 0.203 | 0.203 |
| ROC-AUC | 0.874 | **0.884** | 0.858 | 0.859 |
| Brier | 0.0393 | **0.0381** | 0.0401 | — |
| Threshold | 0.211 | 0.175 | — | — |
| Precision | 0.339 | 0.274 | 0.271 | — |
| Recall | 0.200 | **0.442** | 0.296 | — |
| F1 | 0.252 | **0.339** | 0.283 | 0.283 |
| TP / FP / FN | 149 / 291 / 595 | 329 / 870 / 415 | 220 / 591 / 524 | — |

- **Per test year** (v2 vs climatology PR-AUC): 2024 0.379 vs 0.285 · 2025 0.240 vs 0.158 · 2026 0.192 vs 0.182.
- **Bootstrap over test days** (reporting only): v2 − climatology +0.073, 95 % CI [0.051, 0.099]; v2 − v1 +0.034 [0.020, 0.050].
- **Gate:** passed (0.276 ≥ 0.093; 0.884 ≥ 0.70; 0.276 > 0.203). Promoted to active.

## Caveats

- The test years were already inspected when evaluating v1, and the v1 report showed HGB ahead on test. v2's choice of HGB came from the yearly validation folds plus a complexity tie-break fixed in code before testing. The RF-vs-HGB difference on validation is only 0.001, so this is effectively a tie, and a truly untouched test period (e.g. the 2027 fire season) is needed for a clean confirmation.
- Part of the improvement comes from training on two more seasons (2022–23) and from a threshold chosen on 7 years instead of 2.
- In 2026, skill is barely above climatology.
- Off-season and single-detection events are rarely flagged.
