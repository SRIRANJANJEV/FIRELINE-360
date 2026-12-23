# ML Architecture

## Two separate outputs

| | Heuristic fire-weather indicator | ML detection-likelihood model |
|---|---|---|
| Code | `app/services/heuristic_risk.py` | `app/ml/{features,dataset_builder,train,inference_service}.py` |
| Input | current temperature, RH, wind, precipitation | 30-day daily weather history per 0.25° grid cell, season, cell location |
| Output | Low / Moderate / High / Very High + score 0–1 | calibrated probability per cell for today and tomorrow (UTC) |
| Validated? | **No** — fixed thresholds, never fitted to outcomes | only served if it passes the acceptance gate on held-out years |
| API | `heuristic_assessment` fields | `/api/risk/model-status`, `/api/risk/ml-forecast` |

They are never combined into one number. The old `MLIntegrationService` (`app/ml/fire_prediction_model.py`) returned a hard-coded 0.5 "ML prediction" trained on 5 invented rows; it is no longer imported anywhere.

## Prediction target

`y(cell, D) = 1` if ≥1 nominal/high-confidence **VIIRS S-NPP** (FIRMS `VIIRS_SNPP_SP`) detection falls in the 0.25° cell on UTC day D; `0` if no detection; cell-days with only low-confidence detections are dropped. This is the probability of a **satellite detection**, not of a confirmed wildfire, and `0` means "nothing detected", not "no fire".

## Data (all real, downloaded and cached under `backend/data/raw/`, git-ignored)

- Labels: FIRMS area API, `VIIRS_SNPP_SP`, bbox 76–77°E × 11–12°N, 2013-01-01 → 2026-09-30, 5-day chunks.
- Features: Open-Meteo historical archive (ERA5-based reanalysis), daily `temperature_2m_max/mean`, `relative_humidity_2m_min/mean`, `precipitation_sum`, `wind_speed_10m_max`, `et0_fao_evapotranspiration` at each of the 16 cell centres.
- Provenance file: `backend/data/processed/training_dataset_provenance.json` (period, label definition, row counts, SHA-256).

## Features (`app/ml/features.py`, shared by training and inference)

Previous-day values (T max, RH min, wind max, precipitation, ET0), 7-day means/sums, 30-day precipitation, days since ≥1 mm rain, day-of-year sin/cos, cell centre lat/lon.

**Leakage control**: features for day D use weather from D-1 and earlier only (unit test perturbs day-D weather and asserts unchanged features). No detection-history features are used, so missing ingestion can never be mistaken for "no fire" at inference time.

## Validation design (`app/ml/train.py`)

- Temporal split: train ≤ 2021, validation 2022–2023, test ≥ 2024. No shuffling across time.
- Spatial check: GroupKFold (4 folds) by grid cell on training years.
- Models: Logistic Regression (baseline, standardised, class-balanced), Random Forest (balanced_subsample), HistGradientBoosting (class-balanced). XGBoost/LightGBM are not installed; sklearn's HistGradientBoosting is the gradient-boosting representative (no new dependency, small CPU footprint; the GPU is not needed for ~80k rows).
- Reference baseline: climatology (training-period detection rate per cell × month).
- Selection on validation PR-AUC; sigmoid calibration fitted on validation years; decision threshold = max-F1 on validation; test years evaluated once.
- Metrics: PR-AUC, ROC-AUC, precision, recall, F1, confusion matrix, Brier score, calibration curve.
- Acceptance gate (test years): PR-AUC ≥ 2× base rate, ROC-AUC ≥ 0.70, PR-AUC > climatology. `validated` in metadata is set only if all pass; the API refuses unvalidated or schema-mismatched artifacts.

## Artifacts (`backend/ml_models/`)

- `wildfire_model.joblib` — `{"model": calibrated estimator, "feature_columns": [...]}`
- `wildfire_model_metadata.json` — version, target, gate results, threshold, test & climatology metrics, dataset provenance, limitations
- `evaluation_report.json` — every model's validation/test/spatial-CV metrics, calibration curves, feature importance

## Inference

`MLInferenceService.predict_grid()` fetches 40 past days + today of daily weather for the 16 cell centres from the Open-Meteo forecast API, computes features with the same function, and returns calibrated probabilities (cached 30 min). Known shift: training used reanalysis, inference uses forecast-model data.
