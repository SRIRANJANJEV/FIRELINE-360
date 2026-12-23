# PS1 "THE BLACKOUT: Wind Shift" — Competition Status (advancement round)

Last updated: 2026-12-22.
- **Previous status** (v1 final audit): `docs/archive/BLACKOUT_COMPETITION_STATUS_v1_2026-12-22.md`.
- **Submission document:** `docs/BLACKOUT_FINAL_SUBMISSION.md`.
- **Lineage:** `docs/BLACKOUT_DATA_LINEAGE.md`.

## 0. Preservation (done first)

| Item | State |
|---|---|
| v1 models and outputs | Untouched in place. A copy is in `backend/competition_archive/v1_final_2026-12-22/`. v1 manifest (38 hashes) re-verified by `test_v1_outputs_preserved_next_to_v2` |
| Old policies | `nearest`, `greedy_current` and `global_marginal` re-run on v1 predictions: **identical** to the stored v1 `benchmark.json` for all 3 scenarios |
| Nilgiris engine | Not touched (`app/ml`, `ml_models/`) |
| Raw data and ZIP | Unmodified; hash test passes |
| Previous docs | `docs/archive/*_v1_2026-12-22.md` |

## 1. Progress by phase

| Phase | Status | Evidence |
|---|---|---|
| 1 Dataset utilisation | ✅ Two gaps fixed: `sensor_sources.csv` was unused; horizons were hard-coded. Lineage doc written | `features.sensor_registry`, `data.forecast_horizons`, 2 tests, `BLACKOUT_DATA_LINEAGE.md` |
| 2 Physics simulation | ✅ Stochastic ensemble replaces mean-field (v2). Western weakness diagnosed as mean-field over-diffusion and fixed. Directional tests for 4 wind directions | `experiments/physics_v2.py` → `physics_v2.json`; `spread.ensemble_ignition_times` |
| 2b Thermal assimilation | ✅ Fixed tempering rejected (weight collapse); adaptive ESS tempering adopted | `assimilation.json`, `assimilation_adaptive.json` |
| 3 Resource optimisation | ✅ Hungarian and travel-penalised Hungarian added; conflicts, utilisation and re-planning measured; what-if intervention with assumed effectiveness, clearly labelled | `resources.py`, `blackout_v2/resources/benchmark.json`, `intervention_whatif.json` |
| 4 Robustness | ✅ 0.947 and 0.411 recomputed from fold records; per-checkpoint, per-sector, calibration and seed-stability figures | `robustness.json`, `blackout_v2/evaluation.json` |
| 5 Wind-shift intelligence | ✅ Station wind vectors on the grid, direction and speed history, shift, predicted spread and advance bearings, truth bearing (CAL01); association wording only | API `wind_field`, `spread`; dashboard panel 7 |
| 6 Judge-ready UI | ✅ 10-step workflow, version selector, observed-thermal view, consistent legend, baseline-vs-optimised panel, 7-policy table, what-if table, directional robustness, limitations | `BlackoutPage.tsx` |
| 7 Offline | ✅ No network code in the competition path; network-blocked test runs v2 inference, allocation and the API | `test_competition_inference_and_api_run_with_network_blocked` |
| 8 Verification | See §4 | |
| 9 Presentation | ✅ README, submission, status, lineage | |

## 2. Key results (CAL01 forward PR-AUC, tested on 30/42/54/66)

| Target | v1 | v2 | v2 F1 at forward thresholds |
|---|---|---|---|
| affected_now | 0.947 | **0.963** | 0.905 |
| burning_now | 0.300 | **0.446** | 0.473 |
| new_affected_3 | 0.146 | **0.255** | 0.269 |
| new_affected_6 | 0.252 | **0.440** | 0.451 |
| Mean | 0.411 | **0.526** | |

- **Adoption:** decided by a rule fixed before the comparison (≥ +0.02 mean, affected_now not down > 0.01). v2 is primary; v1 is still served with `?version=v1`.
- **Caveat:** both versions were compared on the same CAL01 checkpoints. v2's two settings were chosen on cutoff 18 only.

## 3. Defects and design issues found this round

1. **Mean-field propagation over-spread.** It predicted 2,594 cells at CAL01 cutoff 42 against 1,211 true, so it under-weighted the dominant downwind directions. This was the root of the "western weakness". Fixed in v2 by the stochastic ensemble; v1 is unchanged.
2. **`sensor_sources.csv` documented but unused**, and **horizons hard-coded.** Both fixed (§1).
3. **Fixed-tempering assimilation collapses** to one effective run as observations accumulate. Rejected in favour of adaptive ESS tempering.
4. **Encoding bug introduced and fixed during this round.** A script wrote `blackout.py` in cp1252. It was re-encoded to UTF-8, and all competition sources were checked.
5. **Two v1 API tests assumed the default version was v1.** They now request `?version=v1` explicitly, which tests the same v1 behaviour.

## 4. Verification

| Check | Result |
|---|---|
| `pytest -q` (whole backend) | **144 passed** (was 122; +22 in `tests/test_blackout_v2.py`) |
| `tests/test_blackout.py` (v1 competition, incl. data integrity, leakage, mask, physics, blind reproducibility) | 38 passed (4 API calls now pin `?version=v1`) |
| `tests/test_blackout_v2.py` | 22 passed: dataset lineage (2), downwind spread for 4 wind directions, determinism, bounds and burnout, future-packet corruption, assimilation sensitivity, likelihood sign, treatment hook, 3 policy tests, v2 manifest, blind schema (2), blind reproducibility, decision and no blind metrics, v1 preservation, API, network-blocked run |
| Nilgiris regression | Included in the 144 (unchanged modules) |
| `npx tsc --noEmit` / `npm run build` | exit 0 / built (pre-existing chunk-size warning only) |
| Live UI (in-app browser) | BLIND01 step 42 map with wind vectors, units, ignition and advance arrow; wind-shift panel; baseline-vs-optimised table; CAL01 compare view. 0 console errors |
| `start_backend.ps1 -Port 8013 -NoReload` | Served `/api/blackout/status` (available, primary v2, mean 0.526) and `BLIND02/66?version=v2` → 200; stopped after the check |
| `start_frontend.ps1 -Port 5176` | `/blackout` → 200; stopped after the check |
| v1 policy regression | nearest / greedy / global identical to the stored v1 benchmark (3 scenarios) |
| v2 runtime | 133.5 s on CPU for 15 checkpoints + the CAL01 second-seed pass |
| What-if intervention run | Completed (~25 min CPU). `intervention_whatif.json`, served under `what_if` with an "ASSUMED / not measured" label; competition tests re-run afterwards: 60 passed |
| Integrity | ZIP SHA-256 prefix `ecc1ed79…` unchanged; NASA key found in 0 project source/doc files outside `backend/.env` |

## 5. Remaining limitations

1. **One labelled scenario; no untouched holdout.** Blind performance is unknown.
2. **v2 model assumptions.** 8-neighbour spread with the historical transition probabilities, no spotting, and wind persisted for 60 minutes after the cutoff.
3. **Monte-Carlo noise:** ≤ 0.03 PR-AUC between seeds.
4. **Directional gaps.** v2 has weaker E-sector recall for affected_now and almost no S-sector recall for new_affected_6 on CAL01.
5. **Short-horizon forecasts remain the weakest** (new ≤ 3: 0.255).
6. **Resources.** Coverage and logistics only. The what-if results depend on an assumed effectiveness and are not outcomes.
7. **Scoring rule unknown.** No official scoring rule or submission format is supplied; thresholds maximise F1. The project is not a git repository.
