# ML Performance dashboard

**Where:**
- Navigation: **Analyse → ML performance** (`/ml-performance`).
- API: `GET /api/intel/ml/performance` (needs `engine.read`).

**Model:** the served Nilgiris detection-likelihood model, `hgb_lr0.05_leaves31_msl50` v2.0.0.

## What it measures

The probability that VIIRS S-NPP records at least one nominal- or high-confidence thermal anomaly in a 0.25° cell (~28 km) on a UTC day, in the 16-cell Nilgiris grid. These labels are **satellite detections**, not field-verified fires. The dashboard says so at the top.

## Data sources

**Every number is read from an artifact; nothing is estimated in the API.**

| Artifact | Contents | Produced by |
|---|---|---|
| `ml_models/wildfire_model_metadata.json` | Test and climatology metrics, gate, split, limitations | Training run (2026-12-22) |
| `ml_models/evaluation_report.json` | Calibration curve, per-year and per-cell test metrics | Training run |
| `ml_models/candidates/2.0.0/selection.json` | Rolling-origin **validation** (out-of-fold 2017–2023) metrics, written before any test metric existed | Training run |
| `ml_evaluation/nilgiris_2.0.0_evaluation.json` | PR and ROC curves (model and climatology), threshold sweep, score distribution, permutation importance, training feature reference by month | **New** `tools/export_ml_evaluation.py` |
| `ml_evaluation/nilgiris_2.0.0_validation.json` | Bootstrap CI, ECE, leave-one-cell-out, reproducibility | `tools/validate_nilgiris.py` (copy of `docs/ml-validation/…`) |

**Integrity guards:**
- `export_ml_evaluation.py` first recomputes the recorded test metrics with the served artifact and **refuses to write** unless they match exactly (difference < 1e-9).
- The API ignores an evaluation file whose `artifact_sha256` differs from the served artifact.
- Nothing in `ml_models/` was modified; the artifact hash is unchanged (794f0632…).

## Metrics shown, each labelled with its split

| Evaluation | Split label | PR-AUC | ROC-AUC | Precision | Recall | F1 | Accuracy | Rows (positives) |
|---|---|---|---|---|---|---|---|---|
| Training fit | Training | **Not evaluated** (in-sample scores overstate skill) | | | | | | |
| Rolling-origin validation | Validation | 0.248 | 0.889 | 27.2% | 44.3% | 0.337 | 94.0% | 40,747 (1,394) |
| Temporal holdout test (2024 to 2026-09) | Temporal holdout | **0.276** (95% CI 0.234–0.320) | 0.884 | 27.4% | 44.2% | 0.339 | 92.0% | 15,967 (744) |
| Climatology baseline, same rows | Baseline | 0.203 | 0.859 | 27.1% | 29.6% | 0.283 | 93.0% | 15,967 (744) |
| Leave-one-cell-out | Spatial holdout | 0.172 | 0.854 | n/a | n/a | n/a | n/a | — |
| Field validation | Field validation | **Insufficient evaluation data** (0 field-verified incidents) | | | | | | |

**Accuracy** comes from the stored confusion matrix. The dashboard flags it as misleading: with a 4.7% base rate, always predicting "no detection" scores 95.3%. Climatology also scores higher on accuracy than the model. PR-AUC is the headline metric.

## Visualisations

1. Confusion matrix (test or validation, switchable).
2. Precision–recall curve, model vs climatology.
3. ROC curve, model vs climatology, with the no-skill diagonal.
4. Model comparison across evaluations (PR-AUC and ROC-AUC).
5. Prediction distribution by outcome (share of each class per probability bin).
6. Calibration (reliability) chart, test years, ECE 0.0031.
7. Feature importance: permutation importance, the drop in test PR-AUC (5 repeats, seed 0). Top features: `et0_lag1`, `doy_sin`, `cell_lat`.
8. Threshold vs precision, recall and F1, with the operating threshold 0.175 (chosen on validation data) marked.
9. Skill by test year (model vs climatology): 2024 0.379/0.285, 2025 0.240/0.158, 2026 0.192/0.182.

## Model health

Checked on every request:
- artifact present (with sha256);
- model loaded;
- feature schema equals the live pipeline's 16 columns;
- an inference check (one row through the artifact, labelled an availability check, not a forecast);
- acceptance gate;
- metrics reproduce;
- no split overlap;
- last successful and last failed prediction (from `prediction_records`);
- last evaluation date and age.

## Monitoring

| Signal | Source |
|---|---|
| Runs, failure rate, runs with missing inputs | `prediction_records`, last 30 days |
| Output-distribution shift | Existing robust-z indicator; needs at least 6 runs |
| Live input features vs training | Each feature's live mean compared with development years (≤ 2023) for the **same calendar month**, shown as z; \|z\| > 2 is flagged "shifted". Available after a live grid forecast has run since the server started |

The page says plainly that a shift is a reason to look, not proof of degradation. Live inputs come from a forecast model; training used reanalysis.

## Limitations

- Training-fit metrics are deliberately not shown.
- Field accuracy is unknown until the pilot produces field-verified labels ([PILOT_VALIDATION_PLAN.md](PILOT_VALIDATION_PLAN.md)).
- Curves exist for the test split only; validation curves were not stored by the training run, and none were invented.

## Regenerating

From `backend/`, run both:

```
venv\Scripts\python.exe tools\validate_nilgiris.py --out ml_evaluation\nilgiris_<version>_validation.json
venv\Scripts\python.exe tools\export_ml_evaluation.py
```
