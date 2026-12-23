"""CAL01 supervised models for the four checkpoint targets, with spatial and temporal validation.

Only CAL01 has labels. Validation therefore measures within-scenario generalisation
(to unseen map blocks, and forward in time), NOT generalisation to new scenarios.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (average_precision_score, brier_score_loss, confusion_matrix, f1_score, precision_recall_curve,
                             precision_score, recall_score, roc_auc_score)
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from app.competition.blackout.data import GRID
from app.competition.blackout.spread import select_one_se

TARGETS = ["burning_now", "affected_now", "new_affected_3", "new_affected_6"]
# A-priori single-feature baselines (fixed before modelling, not tuned)
BASELINE_FEATURE = {"burning_now": "nb3_ev6", "affected_now": "nb3_hot_all", "new_affected_3": "sim_new_3", "new_affected_6": "sim_new_6"}
COMPLEXITY = {"baseline": 0, "logistic_regression": 1, "hist_gradient_boosting": 2, "random_forest": 3}
BLOCK = 16  # spatial CV block size in cells (16x16 -> 16 blocks)
SEED = 11


def candidates() -> dict:
    imp = lambda: SimpleImputer(strategy="constant", fill_value=-1.0)
    return {
        "logistic_regression": lambda: Pipeline([("i", imp()), ("s", StandardScaler()),
                                                 ("m", LogisticRegression(C=0.5, class_weight="balanced", max_iter=3000))]),
        "random_forest": lambda: Pipeline([("i", imp()), ("m", RandomForestClassifier(
            n_estimators=300, min_samples_leaf=5, max_features="sqrt", class_weight="balanced_subsample", n_jobs=-1, random_state=SEED))]),
        "hist_gradient_boosting": lambda: HistGradientBoostingClassifier(
            learning_rate=0.05, max_iter=300, max_leaf_nodes=31, min_samples_leaf=20, l2_regularization=1.0,
            class_weight="balanced", random_state=SEED),
    }


def spatial_block(cell_ids: pd.Series) -> np.ndarray:
    n = cell_ids.str[1:].astype(int).to_numpy()
    r, c = n // GRID, n % GRID
    return (r // BLOCK) * (GRID // BLOCK) + (c // BLOCK)


def max_f1_threshold(y, p) -> float:
    if y.sum() == 0:
        return 0.5
    prec, rec, thr = precision_recall_curve(y, p)
    f1 = 2 * prec[:-1] * rec[:-1] / np.clip(prec[:-1] + rec[:-1], 1e-12, None)
    return float(thr[int(np.nanargmax(f1))]) if len(thr) else 0.5


def metrics(y, p, thr) -> dict:
    pred = (p >= thr).astype(int)
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
    probs = p.min() >= 0 and p.max() <= 1
    return {"n": int(len(y)), "positives": int(y.sum()), "base_rate": float(y.mean()),
            "pr_auc": float(average_precision_score(y, p)) if y.sum() else None,
            "roc_auc": float(roc_auc_score(y, p)) if 0 < y.sum() < len(y) else None,
            "brier": float(brier_score_loss(y, p)) if probs else None, "threshold": float(thr),
            "precision": float(precision_score(y, pred, zero_division=0)), "recall": float(recall_score(y, pred, zero_division=0)),
            "f1": float(f1_score(y, pred, zero_division=0)), "tp": int(tp), "fp": int(fp), "fn": int(fn), "tn": int(tn)}


def _score(name: str, X_tr, y_tr, X_te, base_tr, base_te):
    if name == "baseline":
        return base_te
    return candidates()[name]().fit(X_tr, y_tr).predict_proba(X_te)[:, 1]


def _inner_threshold(name, X, y, g, base) -> float:
    oof = np.zeros(len(y))
    for tr, te in GroupKFold(n_splits=3).split(X, y, g):
        oof[te] = _score(name, X[tr], y[tr], X[te], base[tr], base[te])
    return max_f1_threshold(y, oof)


def evaluate_target(df: pd.DataFrame, feats: list[str], target: str) -> dict:
    X, y = df[feats].to_numpy(dtype=float), df[target].to_numpy()
    base = np.nan_to_num(df[BASELINE_FEATURE[target]].to_numpy(dtype=float))
    blocks = spatial_block(df["cell_id"])
    names = ["baseline"] + list(candidates())
    out: dict = {"spatial": {n: [] for n in names}, "temporal": {}, "oof": {}}
    oof = {n: np.zeros(len(y)) for n in names}
    for tr, te in GroupKFold(n_splits=4).split(X, y, blocks):
        for n in names:
            p = _score(n, X[tr], y[tr], X[te], base[tr], base[te])
            oof[n][te] = p
            thr = _inner_threshold(n, X[tr], y[tr], blocks[tr], base[tr])
            out["spatial"][n].append(metrics(y[te], p, thr))
    # temporal: earlier checkpoints -> later checkpoints
    early = df["cutoff_step"].isin([18, 30, 42]).to_numpy()
    for n in names:
        p = _score(n, X[early], y[early], X[~early], base[early], base[~early])
        thr = _inner_threshold(n, X[early], y[early], blocks[early], base[early])
        out["temporal"][n] = metrics(y[~early], p, thr)
    fold_pr = {n: [m["pr_auc"] for m in out["spatial"][n]] for n in names}
    out["selection"] = select_one_se(fold_pr, COMPLEXITY)
    out["spatial_mean"] = {n: {k: float(np.mean([m[k] for m in out["spatial"][n] if m[k] is not None]))
                               for k in ("pr_auc", "roc_auc", "precision", "recall", "f1", "base_rate")} for n in names}
    out["oof_scores"] = oof
    return out


def platt(raw: np.ndarray, y: np.ndarray) -> tuple[float, float]:
    p = np.clip(raw, 1e-6, 1 - 1e-6)
    lr = LogisticRegression(C=1e6, max_iter=1000).fit(np.log(p / (1 - p)).reshape(-1, 1), y)
    return float(lr.coef_[0, 0]), float(lr.intercept_[0])


def apply_platt(raw: np.ndarray, a: float, b: float) -> np.ndarray:
    p = np.clip(raw, 1e-6, 1 - 1e-6)
    return 1 / (1 + np.exp(-(a * np.log(p / (1 - p)) + b)))


class TargetModel:
    """Final per-target model: chosen estimator (or baseline feature) + Platt calibration + threshold."""

    def __init__(self, target: str, name: str, feats: list[str], estimator, a: float, b: float, threshold: float):
        self.target, self.name, self.feats, self.estimator = target, name, feats, estimator
        self.a, self.b, self.threshold = a, b, threshold

    def raw(self, df: pd.DataFrame) -> np.ndarray:
        if self.name == "baseline":
            return np.clip(np.nan_to_num(df[BASELINE_FEATURE[self.target]].to_numpy(dtype=float)), 1e-6, 1 - 1e-6)
        return self.estimator.predict_proba(df[self.feats].to_numpy(dtype=float))[:, 1]

    def predict_proba(self, df: pd.DataFrame) -> np.ndarray:
        return apply_platt(self.raw(df), self.a, self.b)


def fit_final(df: pd.DataFrame, feats: list[str], target: str, ev: dict) -> tuple[TargetModel, dict]:
    name = ev["selection"]["chosen"]
    y = df[target].to_numpy()
    raw_oof = ev["oof_scores"][name]
    if name == "baseline":
        raw_oof = np.clip(raw_oof, 1e-6, 1 - 1e-6)
    a, b = platt(raw_oof, y)
    cal_oof = apply_platt(raw_oof, a, b)
    thr = max_f1_threshold(y, cal_oof)
    est = None if name == "baseline" else candidates()[name]().fit(df[feats].to_numpy(dtype=float), y)
    model = TargetModel(target, name, feats, est, a, b, thr)
    deciles = pd.qcut(cal_oof, 10, duplicates="drop")
    calib = pd.DataFrame({"p": cal_oof, "y": y}).groupby(deciles, observed=True).agg(mean_predicted=("p", "mean"), observed=("y", "mean"))
    by_cp = {int(c): metrics(y[m], cal_oof[m], thr) for c in sorted(df["cutoff_step"].unique()) for m in [df["cutoff_step"].to_numpy() == c]}
    blocks = spatial_block(df["cell_id"])
    by_block = {}
    for blk in np.unique(blocks):
        m = blocks == blk
        if y[m].sum() >= 5:
            by_block[int(blk)] = {"positives": int(y[m].sum()), "pr_auc": float(average_precision_score(y[m], cal_oof[m])),
                                  "base_rate": float(y[m].mean())}
    return model, {"chosen": name, "platt": {"a": a, "b": b}, "threshold": thr,
                   "oof_calibrated_metrics": metrics(y, cal_oof, thr),
                   "oof_calibration_deciles": calib.reset_index(drop=True).to_dict("records"),
                   "oof_by_checkpoint": by_cp, "oof_by_spatial_block": by_block, "oof_calibrated": cal_oof}


def consistent_labels(pred: dict[str, np.ndarray], burnable: np.ndarray) -> dict[str, np.ndarray]:
    """Enforce the truth table's structural rules on binary predictions.

    burning ⊂ affected is enforced by GATING burning with the (much more accurate) affected prediction, rather than
    letting weak burning predictions inflate the affected set."""
    a = pred["affected_now"].astype(bool) & burnable.astype(bool)
    b = pred["burning_now"].astype(bool) & a
    n3 = pred["new_affected_3"].astype(bool) & ~a & burnable.astype(bool)
    n6 = (pred["new_affected_6"].astype(bool) | n3) & ~a & burnable.astype(bool)
    return {"burning_now": b.astype(int), "affected_now": a.astype(int), "new_affected_3": n3.astype(int), "new_affected_6": n6.astype(int)}
