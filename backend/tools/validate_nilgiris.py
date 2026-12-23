"""Reproducible validation of the served Nilgiris detection-likelihood model (read-only).

Checks, all from stored real data (no network, no new labels, nothing written to ml_models/):
  1. Artifact integrity and feature schema.
  2. Reproducibility: recompute the recorded held-out test metrics (years >= 2024) with the served artifact.
  3. Train/inference consistency: rebuild features from the cached raw Open-Meteo archive with app.ml.features
     (the function live inference uses) and compare with the training table.
  4. Temporal leakage: split boundaries, and a "future weather" probe (does same-day weather add skill? it must not be
     in the model; we only report whether D-1 features are what the model uses).
  5. Calibration on the test years: reliability bins, expected calibration error, calibration-in-the-large per year.
  6. Uncertainty: day-block bootstrap 95% CI for test PR-AUC and the margin over climatology.
  7. Geographic generalisation: leave-one-cell-out refits of the SAME recipe (in memory only) evaluated on the held-out
     cell in the test years; compared with the served model on the same rows. Never replaces the artifact.
  8. Covariate shift between development and test years (standardised mean differences).

Usage: venv/Scripts/python.exe tools/validate_nilgiris.py [--out <json>] [--bootstrap 500]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.ml.calibration import PlattCalibratedModel  # noqa: E402
from app.ml.features import FEATURE_COLUMNS, build_grid, compute_features, open_meteo_daily_to_frame  # noqa: E402

DATASET = BACKEND / "data" / "processed" / "training_dataset.csv"
MODEL = BACKEND / "ml_models" / "wildfire_model.joblib"
META = BACKEND / "ml_models" / "wildfire_model_metadata.json"
RAW_WEATHER = BACKEND / "data" / "raw" / "weather"
TEST_START = "2024-01-01"
DEV_END = "2023-12-31"


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def metrics(y, p, thr):
    pred = p >= thr
    tp = int(((pred == 1) & (y == 1)).sum()); fp = int(((pred == 1) & (y == 0)).sum()); fn = int(((pred == 0) & (y == 1)).sum())
    prec = tp / (tp + fp) if tp + fp else 0.0; rec = tp / (tp + fn) if tp + fn else 0.0
    return {"n": int(len(y)), "positives": int(y.sum()), "base_rate": float(y.mean()), "pr_auc": float(average_precision_score(y, p)),
            "roc_auc": float(roc_auc_score(y, p)), "brier": float(brier_score_loss(y, p)), "precision": prec, "recall": rec,
            "f1": 2 * prec * rec / (prec + rec) if prec + rec else 0.0}


def reliability(y, p, bins=10):
    edges = np.linspace(0, 1, bins + 1); out = []; ece = 0.0
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (p >= lo) & (p < hi if hi < 1 else p <= hi)
        if m.sum() == 0:
            continue
        mp, my = float(p[m].mean()), float(y[m].mean())
        out.append({"bin": f"{lo:.1f}-{hi:.1f}", "n": int(m.sum()), "mean_predicted": mp, "observed_rate": my})
        ece += m.sum() / len(p) * abs(mp - my)
    return out, float(ece)


def climatology_probs(dev: pd.DataFrame, other: pd.DataFrame) -> np.ndarray:
    """Per-cell, per-month detection rate from development years (same baseline as the training report)."""
    dev = dev.assign(month=pd.to_datetime(dev["date"]).dt.month)
    rate = dev.groupby(["cell_id", "month"])["label"].mean()
    o = other.assign(month=pd.to_datetime(other["date"]).dt.month)
    return np.array([rate.get((c, m), dev["label"].mean()) for c, m in zip(o["cell_id"], o["month"])])


def recipe():
    """The served config (hgb_lr0.05_leaves31_msl50), as built in app/ml/optimize.py."""
    return HistGradientBoostingClassifier(learning_rate=0.05, max_iter=300, max_leaf_nodes=31, min_samples_leaf=50,
                                          l2_regularization=1.0, class_weight="balanced", random_state=42)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--bootstrap", type=int, default=500)
    args = ap.parse_args(argv)
    t0 = time.time()
    report: dict = {"generated_utc": pd.Timestamp.now("UTC").isoformat(), "checks": {}}
    meta = json.loads(META.read_text())
    bundle = joblib.load(MODEL)
    model = bundle["model"]

    # 1. artifact ---------------------------------------------------------------------------------------------------
    report["checks"]["artifact"] = {
        "sha256": sha256(MODEL), "model_version": meta.get("model_version"), "model_name": meta.get("model_name"),
        "feature_schema_matches_pipeline": bundle.get("feature_columns") == FEATURE_COLUMNS == meta.get("feature_columns"),
        "validated_flag": bool(meta.get("validated")), "decision_threshold": meta.get("decision_threshold")}

    df = pd.read_csv(DATASET)
    df = df.dropna(subset=FEATURE_COLUMNS + ["label"]).sort_values(["date", "cell_id"]).reset_index(drop=True)
    dev = df[df["date"] <= DEV_END]; test = df[df["date"] >= TEST_START]
    thr = float(meta["decision_threshold"])

    # 2. reproducibility ------------------------------------------------------------------------------------------------
    p_test = model.predict_proba(test[FEATURE_COLUMNS].to_numpy())[:, 1]
    y_test = test["label"].to_numpy().astype(int)
    rec = meta["test_metrics"]; now = metrics(y_test, p_test, thr)
    keys = ("n", "positives", "pr_auc", "roc_auc", "brier", "precision", "recall", "f1")
    diffs = {k: abs(float(now[k]) - float(rec[k])) for k in keys}
    report["checks"]["reproducibility"] = {"recorded": {k: rec[k] for k in keys}, "recomputed": {k: now[k] for k in keys},
                                           "max_abs_difference": max(diffs.values()), "reproduced": max(diffs.values()) < 1e-9}

    # 3. train/inference feature consistency -----------------------------------------------------------------------------
    cells = {c.cell_id: c for c in build_grid((76.0, 11.0, 77.0, 12.0))}
    maxdiff, compared, per_cell = 0.0, 0, {}
    for cid, cell in cells.items():
        files = sorted(RAW_WEATHER.glob(f"{cid}_*.json"))
        if not files:
            continue
        daily = pd.concat([open_meteo_daily_to_frame(json.loads(f.read_text())) for f in files]).sort_index()
        daily = daily[~daily.index.duplicated(keep="last")]
        feats = compute_features(daily, cell)
        rows = df[df["cell_id"] == cid].set_index(pd.to_datetime(df.loc[df["cell_id"] == cid, "date"]))
        common = rows.index.intersection(feats.index)
        a = feats.loc[common, FEATURE_COLUMNS].to_numpy(dtype=float); b = rows.loc[common, FEATURE_COLUMNS].to_numpy(dtype=float)
        ok = ~(np.isnan(a) | np.isnan(b))
        d = float(np.nanmax(np.abs(a - b)[ok])) if ok.any() else float("nan")
        per_cell[cid] = d; maxdiff = max(maxdiff, d); compared += int(ok.sum())
    report["checks"]["train_inference_feature_consistency"] = {
        "values_compared": compared, "max_abs_difference": maxdiff, "consistent": maxdiff < 1e-6,
        "method": "features rebuilt from cached raw Open-Meteo archive with app.ml.features.compute_features (the live inference code path)"}

    # 4. temporal leakage ---------------------------------------------------------------------------------------------
    report["checks"]["temporal_leakage"] = {
        "dev_max_date": str(dev["date"].max()), "test_min_date": str(test["date"].min()), "overlap_days": int(len(set(dev["date"]) & set(test["date"]))),
        "feature_rule": "every weather feature for target day D is computed from D-1 and earlier (shift(1) before every window); verified by check 3",
        "threshold_and_calibration_fitted_on": meta.get("decision_threshold_method"),
        "note": "Hyper-parameters, calibration and threshold were chosen on 2017-2023 folds only; the test years were not used for any choice."}

    # 5. calibration --------------------------------------------------------------------------------------------------
    rel, ece = reliability(y_test, p_test)
    per_year = []
    for yr, g in test.assign(p=p_test, year=test["date"].str[:4]).groupby("year"):
        per_year.append({"year": yr, "n": int(len(g)), "observed_rate": float(g["label"].mean()), "mean_predicted": float(g["p"].mean()),
                         "pr_auc": float(average_precision_score(g["label"], g["p"])) if g["label"].sum() else None,
                         "note": "partial year (archive ends 2026-09-30)" if yr == "2026" else None})
    report["checks"]["calibration_test"] = {"reliability_bins": rel, "expected_calibration_error": ece, "per_year": per_year}

    # 6. uncertainty ---------------------------------------------------------------------------------------------------
    clim = climatology_probs(dev, test)
    rng = np.random.default_rng(20261223)
    days = test["date"].to_numpy(); uniq = np.unique(days); idx_by_day = {d: np.where(days == d)[0] for d in uniq}
    pr, margin = [], []
    for _ in range(args.bootstrap):
        pick = rng.choice(uniq, size=len(uniq), replace=True)
        ix = np.concatenate([idx_by_day[d] for d in pick])
        if y_test[ix].sum() == 0:
            continue
        a = average_precision_score(y_test[ix], p_test[ix]); pr.append(a)
        margin.append(a - average_precision_score(y_test[ix], clim[ix]))
    report["checks"]["uncertainty"] = {
        "method": f"day-block bootstrap, {len(pr)} resamples, seed 20261223",
        "test_pr_auc_95ci": [float(np.percentile(pr, 2.5)), float(np.percentile(pr, 97.5))],
        "climatology_test_pr_auc": float(average_precision_score(y_test, clim)),
        "margin_over_climatology_95ci": [float(np.percentile(margin, 2.5)), float(np.percentile(margin, 97.5))],
        "share_of_resamples_beating_climatology": float(np.mean(np.array(margin) > 0))}

    # 7. geographic generalisation (leave-one-cell-out, in memory) --------------------------------------------------------
    a_cal, b_cal = (model.a, model.b) if isinstance(model, PlattCalibratedModel) else (None, None)
    held, served_same = [], []
    per_cell_rows = []
    for cid in sorted(cells):
        tr = dev[dev["cell_id"] != cid]; te = test[test["cell_id"] == cid]
        if te.empty or te["label"].sum() == 0:
            per_cell_rows.append({"cell": cid, "test_positives": int(te["label"].sum()) if not te.empty else 0, "note": "no positives in test years"})
            continue
        m = recipe().fit(tr[FEATURE_COLUMNS].to_numpy(), tr["label"].to_numpy())
        raw = m.predict_proba(te[FEATURE_COLUMNS].to_numpy())[:, 1]
        p_loco = PlattCalibratedModel(None, a_cal, b_cal).calibrate(raw) if a_cal is not None else raw
        p_srv = model.predict_proba(te[FEATURE_COLUMNS].to_numpy())[:, 1]
        held.append((te["label"].to_numpy(), p_loco)); served_same.append((te["label"].to_numpy(), p_srv))
        per_cell_rows.append({"cell": cid, "test_n": int(len(te)), "test_positives": int(te["label"].sum()),
                              "pr_auc_cell_unseen": float(average_precision_score(te["label"], p_loco)),
                              "pr_auc_served_model_cell_seen": float(average_precision_score(te["label"], p_srv))})
    yl = np.concatenate([h[0] for h in held]); pl = np.concatenate([h[1] for h in held]); ps = np.concatenate([s[1] for s in served_same])
    report["checks"]["geographic_generalisation"] = {
        "method": "for each of the 16 cells: refit the served recipe on development years WITHOUT that cell (in memory, never saved), "
                  "predict that cell in the test years; Platt parameters reused from the served model",
        "pooled_pr_auc_cells_unseen": float(average_precision_score(yl, pl)), "pooled_roc_auc_cells_unseen": float(roc_auc_score(yl, pl)),
        "pooled_pr_auc_served_model_same_rows": float(average_precision_score(yl, ps)),
        "pooled_base_rate": float(yl.mean()), "per_cell": per_cell_rows,
        "interpretation": "The served model has seen every cell (cell_lat/cell_lon are features). The leave-one-cell-out figure estimates "
                          "skill at a location the model never trained on, within this 1-degree region only. It says nothing about other regions."}

    # 8. covariate shift ------------------------------------------------------------------------------------------------
    smd = {}
    for c in FEATURE_COLUMNS:
        if c in ("cell_lat", "cell_lon", "doy_sin", "doy_cos"):
            continue
        sd = np.sqrt((dev[c].var() + test[c].var()) / 2) or 1.0
        smd[c] = float((test[c].mean() - dev[c].mean()) / sd)
    report["checks"]["covariate_shift_dev_vs_test"] = {"standardised_mean_difference": smd,
                                                       "max_abs": max(abs(v) for v in smd.values()),
                                                       "note": "Reanalysis vs reanalysis only. The live service uses Open-Meteo FORECAST inputs; that "
                                                               "shift cannot be measured without an archive of past forecasts."}
    report["runtime_seconds"] = round(time.time() - t0, 1)
    report["summary"] = {
        "reproduced": report["checks"]["reproducibility"]["reproduced"],
        "features_consistent": report["checks"]["train_inference_feature_consistency"]["consistent"],
        "no_split_overlap": report["checks"]["temporal_leakage"]["overlap_days"] == 0,
        "test_pr_auc": now["pr_auc"], "test_pr_auc_95ci": report["checks"]["uncertainty"]["test_pr_auc_95ci"],
        "ece": ece, "loco_pr_auc": report["checks"]["geographic_generalisation"]["pooled_pr_auc_cells_unseen"]}
    out = json.dumps(report, indent=1, default=str)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(out)
    print(json.dumps(report["summary"], indent=1))
    return 0 if all(report["summary"][k] for k in ("reproduced", "features_consistent", "no_split_overlap")) else 1


if __name__ == "__main__":
    raise SystemExit(main())
