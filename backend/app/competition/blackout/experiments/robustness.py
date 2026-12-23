"""Robustness audit (read-only on saved outputs; no training).

Usage (from backend/):  python -m app.competition.blackout.experiments.robustness

- Recomputes the reported v1 figures (affected_now 0.947, mean 0.411) from evaluation.json fold records.
- Recomputes PR-AUC from the saved CAL01 forward-out-of-fold prediction files of v1 and v2 against truth.
- Directional (8 sectors around the ignition cell) recall/precision at the deployed thresholds, v1 vs v2.
Output: competition_outputs/blackout_analysis/robustness.json
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score

from app.competition.blackout import data as D
from app.competition.blackout.experiments.physics_v2 import SECTORS, _sector_index
from app.competition.blackout.pipeline_v2 import V2_OUT

TARGETS = ["affected_now", "burning_now", "new_affected_3", "new_affected_6"]


def run() -> dict:
    from app.core.config import BACKEND_DIR
    ev = json.loads((D.OUTPUT_DIR / "evaluation.json").read_text())
    rep: dict = {"v1_reported_figures": {}}
    means = {}
    for t in TARGETS:
        ch = ev["targets"][t]["selection"]["chosen"]
        folds = ev["targets"][t]["folds"]["forward"][ch]
        means[t] = float(np.mean([f["pr_auc"] for f in folds]))
        rep["v1_reported_figures"][t] = {"chosen": ch, "fold_pr_auc": {f["test_cutoff"]: round(f["pr_auc"], 4) for f in folds},
                                         "mean": round(means[t], 4)}
    rep["v1_reported_figures"]["mean_of_four"] = round(float(np.mean(list(means.values()))), 4)
    truth = D.load_truth()
    sect = _sector_index()
    rep["from_saved_files"], rep["by_sector"] = {}, {}
    for ver, root in (("v1", D.OUTPUT_DIR), ("v2", V2_OUT)):
        pr, secs = {t: {} for t in TARGETS}, {t: {s: {"tp": 0, "fp": 0, "fn": 0} for s in SECTORS} for t in TARGETS}
        for c in (30, 42, 54, 66):
            p = pd.read_csv(root / "predictions" / "CAL01" / f"cutoff_{c:02d}.csv").sort_values(["row", "col"])
            tr = truth[truth["cutoff_step"] == c].assign(n=lambda d: d["cell_id"].str[1:].astype(int)).sort_values("n")
            b = p["burnable"].to_numpy() == 1
            for t in TARGETS:
                y, s, yhat = tr[t].to_numpy(), p[f"p_{t}"].to_numpy(), p[t].to_numpy()
                pr[t][c] = round(float(average_precision_score(y[b], s[b])), 4)
                for k, name in enumerate(SECTORS):
                    m = b & (sect == k)
                    secs[t][name]["tp"] += int(((y == 1) & (yhat == 1) & m).sum())
                    secs[t][name]["fp"] += int(((y == 0) & (yhat == 1) & m).sum())
                    secs[t][name]["fn"] += int(((y == 1) & (yhat == 0) & m).sum())
        rep["from_saved_files"][ver] = {t: {"by_checkpoint": pr[t], "mean": round(float(np.mean(list(pr[t].values()))), 4)} for t in TARGETS}
        rep["by_sector"][ver] = {t: {s: {"recall": round(v["tp"] / max(v["tp"] + v["fn"], 1), 3),
                                         "precision": round(v["tp"] / max(v["tp"] + v["fp"], 1), 3), "positives": v["tp"] + v["fn"]}
                                     for s, v in secs[t].items()} for t in TARGETS}
    rep["note"] = ("Saved-file PR-AUC for v1 can differ slightly from the fold records because the files store calibrated, "
                   "feasibility-masked and rounded probabilities (5 decimals).")
    out = BACKEND_DIR / "competition_outputs" / "blackout_analysis" / "robustness.json"
    out.write_text(json.dumps(rep, indent=1))
    return rep


if __name__ == "__main__":
    r = run()
    print(json.dumps(r["v1_reported_figures"], indent=1))
    print(json.dumps({v: {t: x["mean"] for t, x in d.items()} for v, d in r["from_saved_files"].items()}, indent=1))
    for t in ("affected_now", "new_affected_6"):
        for v in ("v1", "v2"):
            print(t, v, {s: x["recall"] for s, x in r["by_sector"][v][t].items()})
