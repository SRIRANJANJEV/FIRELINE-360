"""Export evaluation curves for the served Nilgiris model, for the ML Performance dashboard (read-only).

Everything is computed from stored real data with the served artifact; nothing in ml_models/ is changed.
  * Held-out TEST years (>= 2024): precision-recall and ROC curves, threshold sweep, score distribution by class,
    permutation feature importance (drop in test PR-AUC, fixed seed).
  * The same curves for the climatology baseline (per-cell, per-month detection rate from years <= 2023).
The script first recomputes the recorded test metrics and refuses to write if they do not match exactly
(so the curves provably belong to the recorded evaluation).

Usage (from backend/):  venv/Scripts/python.exe tools/export_ml_evaluation.py
Output:                  ml_evaluation/nilgiris_<version>_evaluation.json
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, precision_recall_curve, roc_auc_score, roc_curve

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / "tools"))

from app.ml.features import FEATURE_COLUMNS  # noqa: E402
from validate_nilgiris import DATASET, DEV_END, META, MODEL, TEST_START, climatology_probs, metrics, sha256  # noqa: E402

OUT_DIR = BACKEND / "ml_evaluation"


def thin(xs, ys, extra=None, n=120):
    """Keep at most ~n points of a monotone curve (always the first and last)."""
    idx = np.unique(np.linspace(0, len(xs) - 1, min(n, len(xs))).round().astype(int))
    out = []
    for i in idx:
        pt = {"x": round(float(xs[i]), 5), "y": round(float(ys[i]), 5)}
        if extra is not None and i < len(extra):
            pt["threshold"] = round(float(extra[i]), 5)
        out.append(pt)
    return out


def curves(y, p):
    prec, rec, thr_pr = precision_recall_curve(y, p)
    fpr, tpr, thr_roc = roc_curve(y, p)
    order = np.argsort(rec)  # recall ascending for plotting
    return {"pr_auc": float(average_precision_score(y, p)), "roc_auc": float(roc_auc_score(y, p)),
            "pr_curve": thin(rec[order], prec[order]), "roc_curve": thin(fpr, tpr, np.clip(thr_roc, 0, 1))}


def main() -> int:
    t0 = time.time()
    meta = json.loads(META.read_text())
    model = joblib.load(MODEL)["model"]
    df = pd.read_csv(DATASET).dropna(subset=FEATURE_COLUMNS + ["label"]).sort_values(["date", "cell_id"]).reset_index(drop=True)
    dev, test = df[df["date"] <= DEV_END], df[df["date"] >= TEST_START]
    X, y = test[FEATURE_COLUMNS].to_numpy(), test["label"].to_numpy().astype(int)
    p = model.predict_proba(X)[:, 1]
    thr = float(meta["decision_threshold"])

    rec, now = meta["test_metrics"], metrics(y, p, thr)
    diff = max(abs(float(now[k]) - float(rec[k])) for k in ("n", "positives", "pr_auc", "roc_auc", "precision", "recall", "f1"))
    if diff >= 1e-9:
        print(f"Recorded test metrics not reproduced (max diff {diff}); nothing written.")
        return 2

    sweep = []
    for t in [round(x, 3) for x in np.concatenate([np.arange(0.01, 0.1, 0.01), np.arange(0.1, 0.61, 0.025)])]:
        m = metrics(y, p, t)
        sweep.append({"threshold": t, "precision": round(m["precision"], 4), "recall": round(m["recall"], 4), "f1": round(m["f1"], 4),
                      "flagged": int((p >= t).sum())})

    edges = [0, 0.01, 0.02, 0.05, 0.1, 0.15, 0.2, 0.3, 0.4, 0.5, 0.7, 1.0]
    hist = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (p >= lo) & ((p < hi) if hi < 1 else (p <= hi))
        hist.append({"bin": f"{lo:g}–{hi:g}", "lo": lo, "hi": hi, "positives": int((m & (y == 1)).sum()), "negatives": int((m & (y == 0)).sum())})

    rng = np.random.default_rng(0)
    base = average_precision_score(y, p)
    importance = []
    for j, name in enumerate(FEATURE_COLUMNS):
        drops = []
        for _ in range(5):
            Xp = X.copy()
            Xp[:, j] = rng.permutation(Xp[:, j])
            drops.append(base - average_precision_score(y, model.predict_proba(Xp)[:, 1]))
        importance.append({"feature": name, "pr_auc_drop_mean": round(float(np.mean(drops)), 5), "pr_auc_drop_std": round(float(np.std(drops)), 5)})
    importance.sort(key=lambda r: -r["pr_auc_drop_mean"])

    clim = climatology_probs(dev, test)
    # Reference distribution of each input feature in the development years (<= 2023), by calendar month, so that live
    # inputs can be compared with the same season (a shift is a prompt to look, not evidence that the model is wrong).
    dmon = dev.assign(month=pd.to_datetime(dev["date"]).dt.month)
    feature_ref = {str(mo): {f: {"mean": round(float(g[f].mean()), 4), "std": round(float(g[f].std()), 4)} for f in FEATURE_COLUMNS}
                   for mo, g in dmon.groupby("month")}
    out = {
        "generated_utc": pd.Timestamp.now("UTC").isoformat(),
        "generator": "backend/tools/export_ml_evaluation.py",
        "model": {"name": meta.get("model_name"), "version": meta.get("model_version"), "artifact_sha256": sha256(MODEL)},
        "dataset": {"file": "data/processed/training_dataset.csv", "sha256": sha256(DATASET)},
        "split": "test", "split_label": "Temporal holdout (test years >= 2024, never used for selection)",
        "rows": int(len(y)), "positives": int(y.sum()), "negatives": int((y == 0).sum()),
        "reproduced_recorded_metrics": True, "decision_threshold": thr,
        "model_curves": curves(y, p), "climatology_curves": curves(y, clim),
        "threshold_sweep": sweep, "score_distribution": hist,
        "permutation_importance": {"metric": "drop in test PR-AUC when one feature is shuffled (5 repeats, seed 0)",
                                   "baseline_pr_auc": float(base), "features": importance},
        "training_feature_reference": {"split": "development years (<= 2023)", "by_month": feature_ref},
        "runtime_seconds": round(time.time() - t0, 1),
    }
    OUT_DIR.mkdir(exist_ok=True)
    path = OUT_DIR / f"nilgiris_{meta.get('model_version')}_evaluation.json"
    path.write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(f"wrote {path.relative_to(BACKEND)} in {out['runtime_seconds']} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
