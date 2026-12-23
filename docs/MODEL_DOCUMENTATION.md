# Model documentation

All models are listed with metrics and deployment state at Platform → Models & monitoring (`/api/intel/models`). No model is replaced automatically; promotion requires human validation and approval, and "deployed" means the engine was verified (SHA-256) to serve that artifact.

## Nilgiris detection-likelihood model (v2.0.0, deployed)

| Field | Value |
|---|---|
| Quantity | Calibrated probability that VIIRS S-NPP detects ≥ 1 nominal/high-confidence thermal anomaly in a 0.25° cell (~28 km) on a UTC day. **Not** a probability of fire, spread or severity |
| Model | HistGradientBoosting (`hgb_lr0.05_leaves31_msl50`), Platt-calibrated; decision threshold 0.175 (max F1 on pooled out-of-fold predictions 2017–2023) |
| Training data | 2013-01-01 → 2026-09-30, Nilgiris bbox 76–77°E, 11–12°N, 16 cells. Labels: NASA FIRMS VIIRS_SNPP_SP (9,904 detections). Features: Open-Meteo ERA5-based archive, D-1 and earlier only (no leakage). 80,022 rows, 3.9 % positive |
| Validation | Rolling-origin folds 2017–2023 for selection (paired one-SE rule); held-out test years ≥ 2024 |
| Test metrics (n = 15,967) | PR-AUC **0.276** (base rate 0.047, climatology 0.203), ROC-AUC 0.884, Brier 0.038, F1 0.339 (precision 0.274, recall 0.442) |
| Limitations | Live inference uses Open-Meteo forecast data while training used reanalysis (distribution shift). Single sensor for labels (VIIRS S-NPP, which ended 2026-11-02). Regional cell likelihood, not point forecasts. Modest skill over climatology: use it to rank cells and days, not as an alarm |
| Fallback | If the model cannot load, the platform serves the rule-based fire-weather indicator and says so (`prediction_mode`) |
| Details | [MODEL_EVALUATION.md](MODEL_EVALUATION.md), [ML_ARCHITECTURE.md](ML_ARCHITECTURE.md) |

## BLACKOUT engine (PS1 competition grid; simulation data, not real fires)

| Model | Role | Validation and key metric |
|---|---|---|
| Transition model (logistic regression) | P(cell ignites next step given a burning neighbour) | GroupKFold over 120 historical scenarios: PR-AUC 0.578 vs base rate 0.197 |
| v2 ensemble (primary) | 400-run stochastic cellular automaton from the ignition cell, observed wind history, burn duration 6, thermal-likelihood weighting (25 % effective sample size), Platt calibration | CAL01 forward checkpoints 30/42/54/66. Mean PR-AUC over 4 targets **0.526**: affected 0.963, burning 0.446, new ≤ 3 steps 0.255, new ≤ 6 steps 0.440 |
| v1 two-stage (fallback) | HGB/RF + mean-field physics rules | Same protocol: mean 0.411 |

**Limitations:**
- Only CAL01 is labelled, so **blind performance is unknown**.
- v1 and v2 were compared on the same CAL01 checkpoints.
- No spotting; wind is assumed to persist after the cutoff.
- Monte-Carlo variation of up to ±0.03 PR-AUC.
- Resource what-if results depend on an assumed effectiveness.

Details: [BLACKOUT_FINAL_SUBMISSION.md](BLACKOUT_FINAL_SUBMISSION.md).

## Heuristic fire-weather indicator

A rule-based score from current temperature, humidity, wind and rain. It is not trained and has no accuracy claim. It is labelled as heuristic wherever it is shown.

## Monitoring

Each tracked Nilgiris run records:
- model version, artifact hash and input hash;
- duration, status and missing inputs;
- the output distribution.

The monitoring page shows the failure rate, runs with missing inputs, and a heuristic shift indicator.
