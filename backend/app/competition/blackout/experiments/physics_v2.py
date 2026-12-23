"""Physics v2 experiment: mean-field (deployed) vs stochastic-ensemble propagation, CAL01 only.

Usage (from backend/):  python -m app.competition.blackout.experiments.physics_v2

Pre-registered protocol (written before running):
- Candidates: mean-field D=12 (deployed), ensemble with D in {6, 9, 12, 18}.
- Burn duration for the ensemble is selected ONLY on CAL01 cutoff 18 (never a forward test fold), by mean PR-AUC of
  affected_now and burning_now, exactly as the deployed D=12 was chosen.
- All other cutoffs (30/42/54/66) are reported as diagnostics. BLIND labels do not exist and are never used.
- Directional diagnostics: truth vs predicted expected cell counts per 45-degree sector around the ignition cell.
Output: competition_outputs/blackout_analysis/physics_v2.json (outside the verified manifest folder).
"""
from __future__ import annotations

import json
import time

import joblib
import numpy as np
from sklearn.metrics import average_precision_score

from app.competition.blackout import data as D
from app.competition.blackout.features import PHYS_BURN_STEPS
from app.competition.blackout.spread import propagate_ensemble, propagate_from_ignition, wind_field_by_step


SECTORS = ["N(+row)", "NE", "E(+col)", "SE", "S(-row)", "SW", "W(-col)", "NW"]


def _sector_index() -> np.ndarray:
    ir, ic = D.cell_to_rc("C2015")
    rr, cc = np.mgrid[0:D.GRID, 0:D.GRID]
    bearing = (np.degrees(np.arctan2(cc - ic, rr - ir)) + 360) % 360  # 0 = +row, 90 = +col
    return (((bearing + 22.5) % 360) // 45).astype(int).ravel()


def _ap(y, p, m):
    return float(average_precision_score(y[m], p[m])) if y[m].sum() else None


def run() -> dict:
    from app.core.config import BACKEND_DIR
    out_dir = BACKEND_DIR / "competition_outputs" / "blackout_analysis"
    out_dir.mkdir(parents=True, exist_ok=True)
    terrain, _ = D.load_terrain()
    tmodel = joblib.load(D.ARTIFACT_DIR / "transition_model.joblib")
    truth = D.load_truth()
    burn = terrain["burnable"].to_numpy() == 1
    sect = _sector_index()
    res: dict = {"protocol": __doc__, "checkpoints": {}}
    for c in (18, 30, 42, 54, 66):
        t0 = time.time()
        tr = truth[truth["cutoff_step"] == c].assign(n=lambda d: d["cell_id"].str[1:].astype(int)).sort_values("n")
        y = {k: tr[k].to_numpy() for k in ("affected_now", "burning_now", "new_affected_3", "new_affected_6")}
        fields = wind_field_by_step("CAL01", c, terrain)
        mf = propagate_from_ignition("CAL01", c, tmodel, terrain, burn_steps=PHYS_BURN_STEPS)
        cand = {"meanfield_D12": {"affected_now": mf["phys_affected"], "burning_now": mf["phys_burning"],
                                  "new_affected_3": mf["phys_new3"], "new_affected_6": mf["phys_new6"]}}
        for d in (6, 9, 12, 18):
            e = propagate_ensemble("CAL01", c, tmodel, terrain, burn_steps=d, runs=200, seed=c, wind_fields=fields)
            cand[f"ensemble_D{d}"] = {"affected_now": e["ens_affected"], "burning_now": e["ens_burning"],
                                      "new_affected_3": e["ens_new3"], "new_affected_6": e["ens_new6"]}
        row = {}
        for name, pr in cand.items():
            m = {k: _ap(y[k], pr[k], burn) for k in y}
            m["expected_affected_cells"] = round(float(pr["affected_now"][burn].sum()), 1)
            m["sector_expected_affected"] = [round(float(pr["affected_now"][burn & (sect == s)].sum()), 1) for s in range(8)]
            row[name] = m
        row["truth_affected_cells"] = int(y["affected_now"].sum())
        row["truth_sector_affected"] = [int(y["affected_now"][sect == s].sum()) for s in range(8)]
        row["seconds"] = round(time.time() - t0, 1)
        res["checkpoints"][c] = row
        print(c, {n: round(v["affected_now"], 3) for n, v in row.items() if isinstance(v, dict)}, row["seconds"], flush=True)
    names = [n for n in res["checkpoints"][18] if isinstance(res["checkpoints"][18][n], dict)]
    sel18 = {n: float(np.mean([res["checkpoints"][18][n]["affected_now"], res["checkpoints"][18][n]["burning_now"]])) for n in names}
    best_ens = max((n for n in names if n.startswith("ensemble")), key=sel18.get)
    res["selection_on_cutoff_18"] = {"score_mean_affected_burning_pr_auc": sel18, "chosen_ensemble": best_ens}
    res["diagnostic_mean_over_30_66"] = {n: {k: float(np.mean([res["checkpoints"][c][n][k] for c in (30, 42, 54, 66)]))
                                             for k in ("affected_now", "burning_now", "new_affected_3", "new_affected_6")} for n in names}
    res["sectors"] = SECTORS
    (out_dir / "physics_v2.json").write_text(json.dumps(res, indent=1))
    return res


if __name__ == "__main__":
    r = run()
    print(json.dumps({"selection": r["selection_on_cutoff_18"], "diag": r["diagnostic_mean_over_30_66"]}, indent=1))
