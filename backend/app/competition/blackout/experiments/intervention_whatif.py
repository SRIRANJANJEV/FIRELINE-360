"""What-if intervention simulation (ASSUMPTION-DRIVEN; not a measured outcome).

Usage (from backend/):  python -m app.competition.blackout.experiments.intervention_whatif

Question: if a unit's assigned cells became harder to ignite from its arrival step, how many fewer cells would the v2
ensemble expect to become newly affected within 6 steps of each checkpoint, under each allocation policy?

- The supplied data contain NO measurement of what a unit does to fire. Effectiveness e (the fraction by which a
  treated cell's ignition probability is reduced) is therefore an input assumption, reported at e = 0.5 and e = 1.0.
- Treatment = ignition dampening of not-yet-burning assigned cells from arrival (ceil(arrival_min / 10)) onward.
  Burning cells are not extinguished. Plans come from run_policy on the v2 predictions with identical inputs.
- Paired comparison: same seed, same thermal weights, same random draws with and without treatment.
Results are relative comparisons of policies inside a model, never claims of real burned-area or containment gains.
Output: competition_outputs/blackout_analysis/intervention_whatif.json
"""
from __future__ import annotations

import json
import math
import time

import joblib
import numpy as np
import pandas as pd

from app.competition.blackout import data as D
from app.competition.blackout.experiments.assimilation import thermal_obs, weights
from app.competition.blackout.pipeline_v2 import CONFIG, V2_OUT
from app.competition.blackout.resources import run_policy
from app.competition.blackout.spread import ensemble_ignition_times, ensemble_summary, thermal_log_likelihood, wind_field_by_step
from app.competition.blackout.experiments.assimilation import tau_for_ess

POLICIES = [("nearest", 0.0), ("greedy_current", 0.0), ("global_marginal", 0.0), ("hungarian", 0.0), ("hungarian", 0.5)]
EFFECTIVENESS = (0.5, 1.0)


def run() -> dict:
    from app.core.config import BACKEND_DIR
    out_dir = BACKEND_DIR / "competition_outputs" / "blackout_analysis"
    terrain, _ = D.load_terrain()
    tmodel = joblib.load(D.ARTIFACT_DIR / "transition_model.joblib")
    units = D.load_resources()
    B, R = CONFIG["burn_steps"], CONFIG["runs"]
    res: dict = {"protocol": __doc__, "scenarios": {}}
    for scen in ("CAL01", "BLIND01", "BLIND02"):
        fr = {int(p.stem.split("_")[1]): pd.read_csv(p) for p in sorted((V2_OUT / "predictions" / scen).glob("cutoff_*.csv"))}
        logs = {}
        for pol, lam in POLICIES:
            r = run_policy(fr, units, pol, travel_penalty_per_km=lam, record=True)
            logs[r["policy"]] = r["log"]
        srow: dict = {}
        for c in sorted(fr):
            t0 = time.time()
            fields = wind_field_by_step(scen, c, terrain)
            seed = CONFIG["seed_base"] + c
            base_t = ensemble_ignition_times(scen, c, tmodel, terrain, B, runs=R, seed=seed, wind_fields=fields)
            ll = thermal_log_likelihood(base_t, thermal_obs(scen, c), B)
            w = weights(ll, tau_for_ess(ll, CONFIG["ess_fraction"]))
            base_new6 = float(ensemble_summary(base_t, c, B, w)["ens_new6"].sum())
            row = {"expected_new6_no_intervention": round(base_new6, 1)}
            for name, log in logs.items():
                tr = [(np.array([int(x[1:]) for x in e["cells"]]), int(math.ceil(e["arrival_min"] / D.STEP_MIN)))
                      for e in log if e["cutoff"] == c]
                row[name] = {"treated_cells": int(sum(len(t[0]) for t in tr))}
                for eff in EFFECTIVENESS:
                    if not tr:
                        row[name][f"spared_e{eff}"] = 0.0
                        continue
                    tt = ensemble_ignition_times(scen, c, tmodel, terrain, B, runs=R, seed=seed, wind_fields=fields,
                                                 treatments=tr, effectiveness=eff)
                    new6 = float(ensemble_summary(tt, c, B, w)["ens_new6"].sum())
                    row[name][f"spared_e{eff}"] = round(base_new6 - new6, 2)
            srow[c] = row
            print(scen, c, round(time.time() - t0, 1), "s", {k: v.get("spared_e1.0") for k, v in row.items() if isinstance(v, dict)}, flush=True)
        tot = {name: {f"spared_e{e}": round(sum(srow[c][name][f"spared_e{e}"] for c in srow), 1) for e in EFFECTIVENESS}
               for name in logs}
        res["scenarios"][scen] = {"by_checkpoint": srow, "total_over_checkpoints": tot,
                                  "expected_new6_no_intervention_total": round(sum(srow[c]["expected_new6_no_intervention"] for c in srow), 1)}
    (out_dir / "intervention_whatif.json").write_text(json.dumps(res, indent=1))
    return res


if __name__ == "__main__":
    r = run()
    print(json.dumps({s: v["total_over_checkpoints"] for s, v in r["scenarios"].items()}, indent=1))
