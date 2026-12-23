# Nilgiris model validation report (2026-12-23)

- **Script:** `backend/tools/validate_nilgiris.py`, reproducible and read-only; 9.6 s.
- **Raw output:** [ml-validation/nilgiris_validation_2026-12-23.json](ml-validation/nilgiris_validation_2026-12-23.json).
- **Regression tests:** `tests/test_ml_validation.py`.
- **The served artifact was not modified** (SHA-256 `794f0632…`). Evaluation models for the geographic test were trained in memory and discarded.

**What the model predicts:** the probability that VIIRS S-NPP detects at least one nominal/high-confidence thermal anomaly in a 0.25° cell on a UTC day. **Not** fire, spread, severity or a confirmed incident.

## Results

| Check | Result | Verdict |
|---|---|---|
| Artifact integrity | SHA-256 matches; feature schema identical in artifact, metadata and live pipeline; `validated` flag set | Pass |
| Reproducibility | Recorded test metrics (n 15,967, 744 positives, PR-AUC 0.27622, ROC-AUC 0.88370, Brier 0.03814) recomputed **exactly** (max difference < 1e-9) | Pass |
| Train / inference consistency | 1,280,352 feature values rebuilt from the cached raw Open-Meteo archive with the **live inference function** (`compute_features`) equal the training table (max difference 0.0) | Pass |
| Temporal leakage | Development ≤ 2023-12-31, test ≥ 2024-01-01, 0 overlapping days. All weather features use D-1 and earlier (`shift(1)` before every window, confirmed by the consistency check). Hyper-parameters, calibration and threshold chosen on 2017–2023 folds only | No leakage found |
| Calibration (test years) | Expected calibration error **0.003**. Per year, observed vs mean predicted: 2024 0.052 / 0.045; 2025 0.038 / 0.039; 2026 (partial) 0.050 / 0.049 | Well calibrated |
| Uncertainty | Test PR-AUC **0.276, 95% CI 0.234–0.320** (day-block bootstrap, 500 resamples). Margin over climatology (0.203): **+0.049 to +0.097**; better than climatology in 100% of resamples | Modest, real skill |
| Year-to-year | PR-AUC 2024 0.379; 2025 0.240; 2026 (to Sep) 0.192 | **Declining**; monitor |
| **Geographic generalisation** | Leave-one-cell-out (same recipe, each cell held out): pooled PR-AUC **0.172** (ROC 0.854) vs **0.276** for the served model on the same rows. Weaker in 12 of 16 cells | **Limitation**: skill depends on having seen the location |
| Covariate shift (dev → test) | Up to 0.33 SD (test years windier, warmer, drier) | Moderate |

## What this means for a pilot

1. **Use inside the trained 16-cell Nilgiris grid only.** At a location it never trained on, the model does worse than a known cell's climatology. It has **no validity outside this 1° region**.
2. **Rank cells and days; don't alarm.** Precision at the threshold is 0.27, so roughly 3 in 4 flagged cell-days have no detection.
3. **Monitor the decline.** Re-run `tools/validate_nilgiris.py` after each season; retrain only through the registry promotion process.
4. **Unmeasured live-input shift.** Live inference uses **forecast** inputs, while training used reanalysis. Measuring that needs an archive of past forecasts (start collecting it during the pilot).

## Independent ground truth needed (not available, not fabricated)

| Data | Why | Source to approach |
|---|---|---|
| Field-verified fire occurrences (date, location, size) | FIRMS labels are satellite detections, not fires; omission and commission are unknown | Tamil Nadu Forest Department fire records; pilot incidents marked FIELD VERIFIED / NOT VERIFIED |
| Burned-area maps | Detection ≠ burned area | Sentinel-2 / Landsat burned-area products; FSI fire-prone area data |
| Detection-free verified days | Estimate false negatives (clouds, overpass timing) | Patrol logs |
| Archived forecasts | Measure the live-input shift | Store daily Open-Meteo forecasts during the pilot |

The pilot's field verification workflow (FIELD VERIFIED / NOT VERIFIED with evidence) is the intended source of the first independent labels. See [PILOT_VALIDATION_PLAN.md](PILOT_VALIDATION_PLAN.md).
