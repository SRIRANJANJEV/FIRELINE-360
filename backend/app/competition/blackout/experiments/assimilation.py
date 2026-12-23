"""Experiment 2: thermal data assimilation for the stochastic ensemble (CAL01 only).

Usage (from backend/):  python -m app.competition.blackout.experiments.assimilation

Pre-registered protocol (written before running):
- Ensemble: 400 runs, burn duration D=6 (selected on CAL01 cutoff 18 in experiment physics_v2).
- Each run is weighted by exp(tau * quality-weighted thermal log-likelihood) of the packets AVAILABLE at the cutoff
  (data.available, available_step <= cutoff). tau in {0, 0.03, 0.1, 0.3, 1.0}; tau = 0 is the plain ensemble.
- tau is selected ONLY on CAL01 cutoff 18 by mean PR-AUC over the four targets. Cutoffs 30-66 are diagnostics.
- Candidate C (no fitting): equal-weight mean of the deployed v1 forward-out-of-fold probability and the selected
  ensemble, evaluated on 30-66 only (v1 has no out-of-fold prediction at 18).
Output: competition_outputs/blackout_analysis/assimilation.json
"""
from __future__ import annotations

import json
import time

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score

from app.competition.blackout import data as D
from app.competition.blackout.spread import ensemble_ignition_times, ensemble_summary, thermal_log_likelihood, wind_field_by_step

TARGETS = ["affected_now", "burning_now", "new_affected_3", "new_affected_6"]
KEY = {"affected_now": "ens_affected", "burning_now": "ens_burning", "new_affected_3": "ens_new3", "new_affected_6": "ens_new6"}
TAUS = (0.0, 0.03, 0.1, 0.3, 1.0)
BURN, RUNS = 6, 400


def thermal_obs(scenario_id: str, cutoff: int) -> pd.DataFrame:
    th, _ = D.load_thermal()
    o = D.available(th, scenario_id, cutoff).dropna(subset=["thermal_frac"])
    return o.assign(n=o["cell_id"].str[1:].astype(int))[["n", "event_step", "thermal_frac", "quality_hint"]]


def weights(ll: np.ndarray, tau: float) -> np.ndarray:
    z = tau * (ll - ll.max())
    w = np.exp(z)
    return w / w.sum()


def run() -> dict:
    from app.core.config import BACKEND_DIR
    out_dir = BACKEND_DIR / "competition_outputs" / "blackout_analysis"
    out_dir.mkdir(parents=True, exist_ok=True)
    terrain, _ = D.load_terrain()
    tmodel = joblib.load(D.ARTIFACT_DIR / "transition_model.joblib")
    truth = D.load_truth()
    burn = terrain["burnable"].to_numpy() == 1
    res: dict = {"protocol": __doc__, "checkpoints": {}}
    for c in (18, 30, 42, 54, 66):
        t0 = time.time()
        tr = truth[truth["cutoff_step"] == c].assign(n=lambda d: d["cell_id"].str[1:].astype(int)).sort_values("n")
        t_ign = ensemble_ignition_times("CAL01", c, tmodel, terrain, BURN, runs=RUNS, seed=1000 + c,
                                        wind_fields=wind_field_by_step("CAL01", c, terrain))
        ll = thermal_log_likelihood(t_ign, thermal_obs("CAL01", c), BURN)
        row = {}
        for tau in TAUS:
            w = weights(ll, tau)
            summ = ensemble_summary(t_ign, c, BURN, w)
            row[f"tau_{tau}"] = {**{t: float(average_precision_score(tr[t].to_numpy()[burn], summ[KEY[t]][burn])) for t in TARGETS},
                                 "effective_runs": round(float(1 / np.sum(w ** 2)), 1)}
        row["seconds"] = round(time.time() - t0, 1)
        res["checkpoints"][c] = row
        print(c, {k: round(np.mean([v[t] for t in TARGETS]), 3) for k, v in row.items() if isinstance(v, dict)},
              {k: v["effective_runs"] for k, v in row.items() if isinstance(v, dict)}, row["seconds"], flush=True)
    sel = {f"tau_{t}": float(np.mean([res["checkpoints"][18][f"tau_{t}"][k] for k in TARGETS])) for t in TAUS}
    chosen = max(sel, key=sel.get)
    res["selection_on_cutoff_18"] = {"mean_pr_auc": sel, "chosen": chosen}
    res["diagnostic_mean_over_30_66"] = {f"tau_{t}": {k: float(np.mean([res["checkpoints"][c][f"tau_{t}"][k] for c in (30, 42, 54, 66)]))
                                                      for k in TARGETS} for t in TAUS}
    (out_dir / "assimilation.json").write_text(json.dumps(res, indent=1))
    return res


if __name__ == "__main__":
    r = run()
    print(json.dumps({"selection": r["selection_on_cutoff_18"], "diag": r["diagnostic_mean_over_30_66"]}, indent=1))


# ---------------- Experiment 3 (pre-registered after experiment 2 showed weight collapse) ------------------------------
# Adaptive tempering: per checkpoint, choose tau (label-free) so the effective sample size equals a target fraction of the
# runs. Target in {0.1, 0.25, 0.5}; selected ONLY on CAL01 cutoff 18 by mean PR-AUC of the four targets; 30-66 diagnostic.
ESS_TARGETS = (0.1, 0.25, 0.5)


def tau_for_ess(ll: np.ndarray, frac: float) -> float:
    lo, hi = 1e-6, 10.0
    for _ in range(60):
        mid = np.sqrt(lo * hi)
        w = weights(ll, mid)
        if 1 / np.sum(w ** 2) / len(ll) > frac:
            lo = mid
        else:
            hi = mid
    return float(lo)


def run_adaptive() -> dict:
    from app.core.config import BACKEND_DIR
    out_dir = BACKEND_DIR / "competition_outputs" / "blackout_analysis"
    terrain, _ = D.load_terrain()
    tmodel = joblib.load(D.ARTIFACT_DIR / "transition_model.joblib")
    truth = D.load_truth()
    burn = terrain["burnable"].to_numpy() == 1
    res: dict = {"protocol": "Experiment 3: adaptive tempering to a target ESS fraction; see module comments.", "checkpoints": {}}
    for c in (18, 30, 42, 54, 66):
        tr = truth[truth["cutoff_step"] == c].assign(n=lambda d: d["cell_id"].str[1:].astype(int)).sort_values("n")
        t_ign = ensemble_ignition_times("CAL01", c, tmodel, terrain, BURN, runs=RUNS, seed=1000 + c,
                                        wind_fields=wind_field_by_step("CAL01", c, terrain))
        ll = thermal_log_likelihood(t_ign, thermal_obs("CAL01", c), BURN)
        row = {}
        for frac in (0.0, *ESS_TARGETS):
            tau = 0.0 if frac == 0.0 else tau_for_ess(ll, frac)
            summ = ensemble_summary(t_ign, c, BURN, weights(ll, tau))
            row[f"ess_{frac}"] = {**{t: float(average_precision_score(tr[t].to_numpy()[burn], summ[KEY[t]][burn])) for t in TARGETS},
                                  "tau": tau}
        res["checkpoints"][c] = row
        print(c, {k: round(np.mean([v[t] for t in TARGETS]), 3) for k, v in row.items()}, flush=True)
    keys = [f"ess_{f}" for f in (0.0, *ESS_TARGETS)]
    sel = {k: float(np.mean([res["checkpoints"][18][k][t] for t in TARGETS])) for k in keys}
    res["selection_on_cutoff_18"] = {"mean_pr_auc": sel, "chosen": max(sel, key=sel.get)}
    res["diagnostic_mean_over_30_66"] = {k: {t: float(np.mean([res["checkpoints"][c][k][t] for c in (30, 42, 54, 66)])) for t in TARGETS}
                                         for k in keys}
    (out_dir / "assimilation_adaptive.json").write_text(json.dumps(res, indent=1))
    return res
