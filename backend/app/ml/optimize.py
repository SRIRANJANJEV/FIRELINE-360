"""Validation-only model optimisation for FIRELINE 360 (v2 protocol).

Usage (from backend/):  python -m app.ml.optimize            # evaluate + promote if gate passes
                        python -m app.ml.optimize --no-promote

Pre-registered protocol (fixed in this file before any test-year evaluation):
1. Candidates: small grid over Logistic Regression, Random Forest, HistGradientBoosting.
2. Rolling-origin validation: for each year Y in 2017..2023 train on years < Y, score year Y.
   Test years (>= 2024) are never touched in steps 1-5.
3. Selection: highest mean fold PR-AUC; any config whose paired mean difference to the best is within
   one standard error of that difference is "equivalent", and the least complex equivalent wins
   (LR < HGB < RF; ties broken by mean PR-AUC).
4. Calibration: Platt sigmoid fitted on the pooled out-of-fold (2017-2023) predictions of the chosen config.
5. Decision threshold: max F1 on the pooled calibrated out-of-fold predictions.
   selection.json is written at this point, before any test metric exists.
6. Final model: chosen config refit on all years <= 2023, wrapped with the step-4 calibrator.
7. Test (>= 2024), evaluated once. Same acceptance gate as v1: PR-AUC >= 2x base rate, ROC-AUC >= 0.70, and
   PR-AUC > climatology (climatology built from the same training years, <= 2023).
8. Promotion: if and only if the gate passes. Test scores of other candidates or of the current model are
   reported but never used to choose. Previous artifacts are copied to ml_models/archive/<version>/ first.
"""
from __future__ import annotations

import argparse
import json
import logging
import shutil
import sys
from datetime import datetime
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from app.core.config import settings
from app.ml.calibration import PlattCalibratedModel
from app.ml.features import FEATURE_COLUMNS
from app.ml.train import DATASET, PROVENANCE, best_f1_threshold, calibration_table, climatology, metrics_at

logger = logging.getLogger("optimize")

VAL_YEARS = list(range(2017, 2024))
FINAL_TRAIN_END = 2023
TEST_START = 2024
MODEL_VERSION = "2.0.0"
COMPLEXITY = {"logistic_regression": 0, "hist_gradient_boosting": 1, "random_forest": 2}
ACTIVE_FILES = ("wildfire_model.joblib", "wildfire_model_metadata.json", "evaluation_report.json", "bootstrap_vs_climatology.json")


def candidate_configs() -> dict[str, tuple[str, callable]]:
    c: dict[str, tuple[str, callable]] = {}
    for C in (0.1, 1.0):
        c[f"lr_C{C}"] = ("logistic_regression", lambda C=C: Pipeline([
            ("scale", StandardScaler()), ("clf", LogisticRegression(C=C, class_weight="balanced", max_iter=5000))]))
    for leaf in (20, 50):
        for mf in ("sqrt", 0.5):
            c[f"rf_leaf{leaf}_mf{mf}"] = ("random_forest", lambda leaf=leaf, mf=mf: RandomForestClassifier(
                n_estimators=300, min_samples_leaf=leaf, max_features=mf, class_weight="balanced_subsample",
                n_jobs=-1, random_state=42))
    for lr in (0.05, 0.1):
        for leaves in (15, 31):
            for msl in (50, 200):
                c[f"hgb_lr{lr}_leaves{leaves}_msl{msl}"] = ("hist_gradient_boosting", lambda lr=lr, leaves=leaves, msl=msl: HistGradientBoostingClassifier(
                    learning_rate=lr, max_iter=300, max_leaf_nodes=leaves, min_samples_leaf=msl,
                    l2_regularization=1.0, class_weight="balanced", random_state=42))
    return c


def select_config(fold_scores: dict[str, list[float]], families: dict[str, str]) -> dict:
    """Pure selection rule (unit-tested): best mean, then paired one-SE rule toward simpler models."""
    names = list(fold_scores)
    means = {n: float(np.mean(fold_scores[n])) for n in names}
    best = max(names, key=lambda n: means[n])
    b = np.asarray(fold_scores[best])
    equivalent = []
    for n in names:
        d = b - np.asarray(fold_scores[n])
        se = float(np.std(d, ddof=1) / np.sqrt(len(d))) if len(d) > 1 else 0.0
        if n == best or float(np.mean(d)) <= se:
            equivalent.append(n)
    chosen = min(equivalent, key=lambda n: (COMPLEXITY[families[n]], -means[n]))
    return {"best_by_mean": best, "equivalent_within_1se": sorted(equivalent), "chosen": chosen, "means": means}


def _pr(y, p):
    return float(average_precision_score(y, p)) if y.sum() > 0 else float("nan")


def run(promote: bool = True) -> dict:
    df = pd.read_csv(DATASET, parse_dates=["date"])
    df["year"], df["month"] = df["date"].dt.year, df["date"].dt.month
    dev = df[df["year"] <= FINAL_TRAIN_END].reset_index(drop=True)
    X, y = dev[FEATURE_COLUMNS].to_numpy(), dev["label"].to_numpy()
    configs = candidate_configs()
    families = {n: f for n, (f, _) in configs.items()}

    # ---- steps 1-2: rolling-origin validation (no test data) ------------------------------------
    fold_scores: dict[str, list[float]] = {n: [] for n in configs}
    oof: dict[str, np.ndarray] = {n: np.full(len(dev), np.nan) for n in configs}
    clim_scores, fold_info = [], []
    clim_oof = np.full(len(dev), np.nan)
    for Y in VAL_YEARS:
        tr, va = dev["year"] < Y, dev["year"] == Y
        clim = climatology(dev[tr], dev[va])
        clim_oof[va.to_numpy()] = clim
        clim_scores.append(_pr(y[va], clim))
        fold_info.append({"year": Y, "train_rows": int(tr.sum()), "val_rows": int(va.sum()), "val_positives": int(y[va].sum()),
                          "climatology_pr_auc": clim_scores[-1]})
        for n, (_, make) in configs.items():
            m = make().fit(X[tr], y[tr])
            p = m.predict_proba(X[va])[:, 1]
            oof[n][va.to_numpy()] = p
            fold_scores[n].append(_pr(y[va], p))
        logger.info("fold %d done (val positives %d)", Y, y[va].sum())

    # ---- step 3: selection --------------------------------------------------------------------
    sel = select_config(fold_scores, families)
    chosen = sel["chosen"]
    mask = dev["year"].isin(VAL_YEARS).to_numpy()
    y_oof, p_oof_raw = y[mask], oof[chosen][mask]

    # ---- steps 4-5: calibration + threshold on pooled OOF ---------------------------------------
    a, b = PlattCalibratedModel.fit_params(p_oof_raw, y_oof)
    p_oof = PlattCalibratedModel(None, a, b).calibrate(p_oof_raw)
    thr = best_f1_threshold(y_oof, p_oof)
    oof_metrics = metrics_at(y_oof, p_oof, thr)

    # Diagnostics on validation folds only
    oof_df = dev.loc[mask, ["cell_id", "date", "month", "label", "n_confident"]].copy()
    oof_df["p"] = p_oof
    oof_df["pred"] = (oof_df["p"] >= thr).astype(int)
    pos = oof_df[oof_df.label == 1]
    bucket = pd.cut(pos["n_confident"], [0, 1, 3, 1000], labels=["1", "2-3", ">=4"])
    missed = {
        "recall_by_detections_in_cell_day": {str(k): {"positives": int(len(g)), "recall": float(g["pred"].mean())} for k, g in pos.groupby(bucket, observed=True)},
        "recall_by_month": {int(k): {"positives": int(len(g)), "recall": float(g["pred"].mean())} for k, g in pos.groupby("month")},
    }
    thresholds = []
    for t in sorted({0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.4, 0.5, round(thr, 4)}):
        mt = metrics_at(y_oof, p_oof, t)
        thresholds.append({k: mt[k] for k in ("threshold", "precision", "recall", "f1")} | {"flagged": int((p_oof >= t).sum())})
    per_cell_oof = {}
    for cell, g in oof_df.groupby("cell_id"):
        per_cell_oof[cell] = {"positives": int(g.label.sum()), "pr_auc": _pr(g.label.to_numpy(), g.p.to_numpy()),
                              "base_rate": float(g.label.mean()), "recall_at_threshold": float(g.loc[g.label == 1, "pred"].mean()) if g.label.sum() else None}

    # Geographic: leave-one-cell-out on development years with the chosen config
    loco = {}
    make = configs[chosen][1]
    for k, (i_tr, i_te) in enumerate(GroupKFold(n_splits=16).split(X, y, dev["cell_id"])):
        cell = dev.loc[i_te[0], "cell_id"]
        p = make().fit(X[i_tr], y[i_tr]).predict_proba(X[i_te])[:, 1]
        loco[cell] = {"positives": int(y[i_te].sum()), "pr_auc": _pr(y[i_te], p),
                      "roc_auc": float(roc_auc_score(y[i_te], p)) if 0 < y[i_te].sum() < len(i_te) else None,
                      "base_rate": float(y[i_te].mean())}
    loco_valid = [v["pr_auc"] for v in loco.values() if v["positives"] >= 20]
    weak = sorted((c for c, v in loco.items() if v["positives"] >= 20 and v["pr_auc"] < 2 * v["base_rate"]), key=lambda c: loco[c]["pr_auc"])

    out_dir = settings.resolved_ml_model_dir / "candidates" / MODEL_VERSION
    out_dir.mkdir(parents=True, exist_ok=True)
    selection = {
        "written_at_utc": datetime.utcnow().isoformat() + "Z", "note": "Written before any test-year metric was computed.",
        "protocol": __doc__, "folds": fold_info, "fold_scores": fold_scores, "selection": sel,
        "chosen_family": families[chosen], "calibration": {"method": "Platt on pooled OOF 2017-2023", "a": a, "b": b},
        "threshold": thr, "oof_metrics_calibrated": oof_metrics, "oof_calibration_curve": calibration_table(y_oof, p_oof),
        "threshold_tradeoffs_oof": thresholds, "missed_positives_oof": missed, "per_cell_oof": per_cell_oof,
        "leave_one_cell_out": {"per_cell": loco, "mean_pr_auc_cells_with_20plus_positives": float(np.mean(loco_valid)), "weak_cells": weak},
        "climatology_fold_pr_auc_mean": float(np.mean(clim_scores)),
    }
    (out_dir / "selection.json").write_text(json.dumps(selection, indent=2, default=float))
    logger.info("Selected %s (best by mean %s); OOF PR-AUC %.4f thr %.4f", chosen, sel["best_by_mean"], oof_metrics["pr_auc"], thr)

    # ---- step 6: final fit on <= 2023 ----------------------------------------------------------
    final = PlattCalibratedModel(make().fit(X, y), a, b)

    # ---- step 7: test, once --------------------------------------------------------------------
    test = df[df["year"] >= TEST_START].reset_index(drop=True)
    Xt, yt = test[FEATURE_COLUMNS].to_numpy(), test["label"].to_numpy()
    pt = final.predict_proba(Xt)[:, 1]
    test_metrics = metrics_at(yt, pt, thr)
    clim_t = climatology(dev, test)
    clim_metrics = metrics_at(yt, clim_t, best_f1_threshold(y_oof, clim_oof[mask]))  # climatology threshold also from OOF
    gate = {
        "pr_auc_at_least_2x_base_rate": test_metrics["pr_auc"] >= 2 * test_metrics["base_rate"],
        "roc_auc_at_least_0_70": (test_metrics["roc_auc"] or 0) >= 0.70,
        "beats_climatology_pr_auc": test_metrics["pr_auc"] > clim_metrics["pr_auc"],
    }
    gate["passed"] = all(gate.values())
    per_cell_test = {c: {"positives": int(g.label.sum()), "pr_auc": _pr(g.label.to_numpy(), pt[g.index])}
                     for c, g in test.groupby("cell_id")}
    per_year_test = {int(yr): {"positives": int(g.label.sum()), "pr_auc": _pr(g.label.to_numpy(), pt[g.index]),
                               "climatology_pr_auc": _pr(g.label.to_numpy(), clim_t[g.index])}
                     for yr, g in test.groupby("year")}

    provenance = json.loads(PROVENANCE.read_text())
    metadata = {
        "model_version": MODEL_VERSION, "model_name": chosen, "model_family": families[chosen],
        "trained_at_utc": datetime.utcnow().isoformat() + "Z", "validated": bool(gate["passed"]), "acceptance_gate": gate,
        "target": "Probability that >=1 nominal/high-confidence VIIRS S-NPP satellite thermal anomaly is detected in a 0.25° cell on UTC day D",
        "not_a": "Not a probability of a confirmed wildfire; not a fire-spread, severity or safety model",
        "feature_columns": FEATURE_COLUMNS, "decision_threshold": thr,
        "decision_threshold_method": "max F1 on pooled calibrated out-of-fold predictions 2017-2023",
        "test_metrics": test_metrics, "climatology_test_metrics": clim_metrics,
        "selection_protocol": "rolling-origin validation 2017-2023, paired one-SE rule; test years never used for selection",
        "test_set_note": "Test years (>=2024) were also used to evaluate v1 and were inspected then; v2 selection did not use them.",
        "dataset": {k: provenance.get(k) for k in ("period", "region", "label_source", "feature_source", "rows", "positives", "positive_rate", "sha256")},
        "split": {"development": f"<= {FINAL_TRAIN_END}", "validation_folds": VAL_YEARS, "test": f">= {TEST_START}"},
        "sklearn_version": sklearn.__version__,
        "known_limitations": [
            "Training features use ERA5-based reanalysis; live inference uses Open-Meteo forecast-model data (distribution shift).",
            "Labels come from one sensor (VIIRS S-NPP); clouds and overpass timing cause missed detections.",
            "0.25° cells (~28 km) are coarse; predictions are regional likelihoods, not point forecasts.",
            "Skill over seasonal climatology is modest; use probabilities to rank cells/days, not as alarms.",
        ],
    }
    report = {"selection_file": "selection.json", "test_metrics": test_metrics, "climatology_test_metrics": clim_metrics,
              "test_calibration_curve": calibration_table(yt, pt), "per_cell_test": per_cell_test, "per_year_test": per_year_test, "gate": gate}
    joblib.dump({"model": final, "feature_columns": FEATURE_COLUMNS}, out_dir / "wildfire_model.joblib")
    (out_dir / "wildfire_model_metadata.json").write_text(json.dumps(metadata, indent=2, default=float))
    (out_dir / "evaluation_report.json").write_text(json.dumps(report, indent=2, default=float))
    logger.info("Test: PR-AUC %.4f (base %.4f, climatology %.4f) ROC %.4f F1 %.3f gate=%s",
                test_metrics["pr_auc"], test_metrics["base_rate"], clim_metrics["pr_auc"], test_metrics["roc_auc"], test_metrics["f1"], gate["passed"])

    promoted = False
    if promote and gate["passed"]:
        promoted = promote_candidate(out_dir)
    return {"chosen": chosen, "gate": gate, "promoted": promoted, "candidate_dir": str(out_dir)}


def promote_candidate(candidate_dir: Path, model_dir: Path | None = None) -> bool:
    """Archive the active artifacts (copy), then install the candidate. Refuses unvalidated candidates."""
    model_dir = model_dir or settings.resolved_ml_model_dir
    meta = json.loads((candidate_dir / "wildfire_model_metadata.json").read_text())
    if not meta.get("validated"):
        logger.warning("Candidate %s not validated; active model kept", meta.get("model_version"))
        return False
    active_meta = model_dir / "wildfire_model_metadata.json"
    if active_meta.exists():
        old_version = json.loads(active_meta.read_text()).get("model_version", "unknown")
        archive = model_dir / "archive" / old_version
        archive.mkdir(parents=True, exist_ok=True)
        for f in ACTIVE_FILES:
            if (model_dir / f).exists():
                shutil.copy2(model_dir / f, archive / f)
    for f in ("wildfire_model.joblib", "wildfire_model_metadata.json", "evaluation_report.json"):
        shutil.copy2(candidate_dir / f, model_dir / f)
    stale = model_dir / "bootstrap_vs_climatology.json"
    if stale.exists():
        stale.unlink()  # belonged to v1; a copy is in the archive
    logger.info("Promoted %s", meta.get("model_version"))
    return True


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-promote", action="store_true")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    print(json.dumps(run(promote=not args.no_promote), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
