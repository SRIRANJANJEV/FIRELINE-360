# ML Pipeline Status

Last updated: 2026-12-22

## Current state: validated model deployed (modest skill) + separate heuristic indicator

| Component | Status |
|---|---|
| Labelled dataset | Built from real archives: 80,022 cell-days, 3,124 positives, 2013-01-01 → 2026-09-30 (`backend/data/processed/`, git-ignored, provenance JSON + SHA-256) |
| Label | ≥1 nominal/high VIIRS S-NPP detection in 0.25° cell on UTC day (satellite detection, not confirmed fire) |
| Leakage control | Features use D-1 and earlier only; unit-tested |
| Validation | v2: rolling-origin yearly folds 2017–2023 (selection, calibration, threshold), leave-one-cell-out, climatology baseline, test 2024+ evaluated once; v1 used train ≤2021 / val 2022–23 |
| Models compared | 14 configs of Logistic Regression (baseline), Random Forest, HistGradientBoosting |
| Selected | **v2.0.0 HistGradientBoosting** (lr 0.05, 31 leaves, min_samples_leaf 50), chosen by rolling-origin validation 2017–2023 with a one-SE rule; Platt-calibrated on out-of-fold data; threshold 0.175. v1.0.0 Random Forest archived in `ml_models/archive/1.0.0/` |
| Acceptance gate | **Passed** (v2 test PR-AUC 0.276 vs base rate 0.047 and climatology 0.203; ROC-AUC 0.884; F1 0.339 vs climatology 0.283) |
| Artifacts | `backend/ml_models/wildfire_model.joblib`, `wildfire_model_metadata.json`, `evaluation_report.json`, `bootstrap_vs_climatology.json` |
| Serving | `/api/risk/model-status`, `/api/risk/ml-forecast` (16 cells × today/tomorrow), `/api/risk/ml-forecast/point?latitude=&longitude=` (cell containing a point), Risk Analytics page, map overlay, assistant grounding. Not used by `/api/risk/predict` (single readings; needs 30-day history). Output is labelled as satellite thermal-detection probability. |
| Heuristic | `app/services/heuristic_risk.py`, kept separate and labelled unvalidated |

Details and full metrics: [MODEL_EVALUATION.md](MODEL_EVALUATION.md). Design: [ML_ARCHITECTURE.md](ML_ARCHITECTURE.md).

## Limitations

1. v2 skill over climatology: +0.073 PR-AUC (95 % CI 0.051–0.099), but 2026 alone is only 0.192 vs 0.182.
2. Off-season (Dec/Jan, May–Nov) and single-detection events are rarely flagged; weakest cells: r0c0, r2c0, r3c3, r2c3 (see MODEL_EVALUATION.md).
3. Test years were inspected during v1 evaluation; an untouched future season is needed for a clean confirmation.
4. Train/inference mismatch: training uses ERA5-based reanalysis, live inference uses Open-Meteo forecast-model data.
5. One sensor (VIIRS S-NPP) defines labels; its NRT stream ended 2026-11-02, so future retraining should add NOAA-20/21 archives.
6. 0.25° cells (~28 km) are coarse. There are no vegetation, fuel, land-use or human-activity features.
7. No confirmed-incident ground truth (e.g. Forest Department fire records) exists in the repo; the model cannot predict confirmed wildfires.

## Retraining

Rerun `app.ml.dataset_builder` with a later `--end`, then `python -m app.ml.optimize` (validation-only selection, promotes only if the gate passes, archives the previous model), then restart the backend. `app.ml.train` is the v1 protocol, kept for reference. A model that fails the gate is saved with `validated: false` and is **not** served.
