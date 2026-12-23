"""Train and evaluate FIRELINE 360 detection-likelihood models.

Usage (from backend/, after app.ml.dataset_builder):
    python -m app.ml.train

Design
- Temporal split (no shuffling): train <= 2021, validation 2022-2023, test 2024 onwards.
- Spatial check: GroupKFold by grid cell on the training years (unseen-cell generalisation).
- Models: Logistic Regression (baseline), Random Forest, HistGradientBoosting (sklearn; no extra deps).
- Reference baseline: climatology (training-period positive rate per cell x month).
- Imbalance: class weighting; probabilities re-calibrated (sigmoid) on the validation years.
- Model selection and decision threshold: validation years only. Test years are touched once.
- Acceptance gate (all on the test years): PR-AUC >= 2x base rate, ROC-AUC >= 0.70, and
  PR-AUC above the climatology baseline. Only a model passing the gate is served by the API.
"""
from __future__ import annotations

import json
import logging
import sys
from datetime import datetime
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.calibration import CalibratedClassifierCV, calibration_curve
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.frozen import FrozenEstimator
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    precision_recall_curve,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from app.core.config import BACKEND_DIR, settings
from app.ml.features import FEATURE_COLUMNS

logger = logging.getLogger("train")

DATASET = BACKEND_DIR / "data" / "processed" / "training_dataset.csv"
PROVENANCE = BACKEND_DIR / "data" / "processed" / "training_dataset_provenance.json"
TRAIN_END_YEAR = 2021
VAL_YEARS = (2022, 2023)
TEST_START_YEAR = 2024
MODEL_VERSION = "1.0.0"


def make_models() -> dict[str, object]:
    return {
        "logistic_regression": Pipeline([
            ("scale", StandardScaler()),
            ("clf", LogisticRegression(class_weight="balanced", max_iter=5000)),
        ]),
        "random_forest": RandomForestClassifier(
            n_estimators=300, min_samples_leaf=20, max_features="sqrt",
            class_weight="balanced_subsample", n_jobs=-1, random_state=42,
        ),
        "hist_gradient_boosting": HistGradientBoostingClassifier(
            learning_rate=0.05, max_iter=300, max_leaf_nodes=31, min_samples_leaf=50,
            l2_regularization=1.0, class_weight="balanced", random_state=42,
        ),
    }


def metrics_at(y: np.ndarray, p: np.ndarray, threshold: float) -> dict:
    pred = (p >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
    return {
        "n": int(len(y)),
        "positives": int(y.sum()),
        "base_rate": float(y.mean()),
        "pr_auc": float(average_precision_score(y, p)),
        "roc_auc": float(roc_auc_score(y, p)) if 0 < y.sum() < len(y) else None,
        "brier": float(brier_score_loss(y, p)),
        "threshold": float(threshold),
        "precision": float(precision_score(y, pred, zero_division=0)),
        "recall": float(recall_score(y, pred, zero_division=0)),
        "f1": float(f1_score(y, pred, zero_division=0)),
        "confusion_matrix": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
    }


def best_f1_threshold(y: np.ndarray, p: np.ndarray) -> float:
    prec, rec, thr = precision_recall_curve(y, p)
    f1 = 2 * prec[:-1] * rec[:-1] / np.clip(prec[:-1] + rec[:-1], 1e-12, None)
    return float(thr[int(np.nanargmax(f1))]) if len(thr) else 0.5


def calibration_table(y: np.ndarray, p: np.ndarray, bins: int = 10) -> list[dict]:
    frac_pos, mean_pred = calibration_curve(y, p, n_bins=bins, strategy="quantile")
    return [{"mean_predicted": float(m), "observed_rate": float(f)} for m, f in zip(mean_pred, frac_pos)]


def climatology(train: pd.DataFrame, other: pd.DataFrame) -> np.ndarray:
    rates = train.groupby(["cell_id", "month"])["label"].mean()
    global_rate = train["label"].mean()
    keys = list(zip(other["cell_id"], other["month"]))
    return np.array([rates.get(k, global_rate) for k in keys], dtype=float)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if not DATASET.exists():
        logger.error("Dataset not found: %s. Run: python -m app.ml.dataset_builder", DATASET)
        return 2

    df = pd.read_csv(DATASET, parse_dates=["date"])
    df["year"] = df["date"].dt.year
    df["month"] = df["date"].dt.month
    train = df[df["year"] <= TRAIN_END_YEAR]
    val = df[df["year"].between(*VAL_YEARS)]
    test = df[df["year"] >= TEST_START_YEAR]
    for name, part in (("train", train), ("validation", val), ("test", test)):
        logger.info("%s: %d rows, %d positives (%.3f%%), %s..%s", name, len(part), part["label"].sum(),
                    100 * part["label"].mean(), part["date"].min().date(), part["date"].max().date())

    X_tr, y_tr = train[FEATURE_COLUMNS].to_numpy(), train["label"].to_numpy()
    X_va, y_va = val[FEATURE_COLUMNS].to_numpy(), val["label"].to_numpy()
    X_te, y_te = test[FEATURE_COLUMNS].to_numpy(), test["label"].to_numpy()

    report: dict = {
        "generated_at_utc": datetime.utcnow().isoformat() + "Z",
        "sklearn_version": sklearn.__version__,
        "split": {"train": f"<= {TRAIN_END_YEAR}", "validation": f"{VAL_YEARS[0]}-{VAL_YEARS[1]}", "test": f">= {TEST_START_YEAR}"},
        "feature_columns": FEATURE_COLUMNS,
        "models": {},
    }

    # Climatology reference
    clim_va = climatology(train, val)
    clim_te = climatology(train, test)
    report["climatology_baseline"] = {
        "description": "Training-period detection rate per grid cell x calendar month",
        "validation": metrics_at(y_va, clim_va, best_f1_threshold(y_va, clim_va)),
        "test": metrics_at(y_te, clim_te, best_f1_threshold(y_va, clim_va)),
    }

    fitted = {}
    groups = train["cell_id"].to_numpy()
    for name, model in make_models().items():
        logger.info("Training %s", name)
        model.fit(X_tr, y_tr)
        p_va_raw = model.predict_proba(X_va)[:, 1]

        # Spatial generalisation on training years: hold out whole grid cells
        spatial = []
        for k, (i_tr, i_te) in enumerate(GroupKFold(n_splits=4).split(X_tr, y_tr, groups)):
            m = make_models()[name]
            m.fit(X_tr[i_tr], y_tr[i_tr])
            p = m.predict_proba(X_tr[i_te])[:, 1]
            spatial.append({"fold": k, "pr_auc": float(average_precision_score(y_tr[i_te], p)),
                            "roc_auc": float(roc_auc_score(y_tr[i_te], p)), "base_rate": float(y_tr[i_te].mean())})

        report["models"][name] = {
            "validation_uncalibrated": {"pr_auc": float(average_precision_score(y_va, p_va_raw)),
                                        "roc_auc": float(roc_auc_score(y_va, p_va_raw))},
            "spatial_group_cv_train_years": {
                "folds": spatial,
                "mean_pr_auc": float(np.mean([f["pr_auc"] for f in spatial])),
                "mean_roc_auc": float(np.mean([f["roc_auc"] for f in spatial])),
            },
        }
        fitted[name] = model
        logger.info("%s validation PR-AUC %.4f ROC-AUC %.4f", name,
                    report["models"][name]["validation_uncalibrated"]["pr_auc"],
                    report["models"][name]["validation_uncalibrated"]["roc_auc"])

    best_name = max(report["models"], key=lambda n: report["models"][n]["validation_uncalibrated"]["pr_auc"])
    logger.info("Selected on validation PR-AUC: %s", best_name)

    # Calibrate every model on validation years (for a fair comparison), evaluate on test once.
    calibrated = {}
    for name, model in fitted.items():
        cal = CalibratedClassifierCV(FrozenEstimator(model), method="sigmoid")
        cal.fit(X_va, y_va)
        p_va = cal.predict_proba(X_va)[:, 1]
        thr = best_f1_threshold(y_va, p_va)
        p_te = cal.predict_proba(X_te)[:, 1]
        report["models"][name]["validation_calibrated"] = metrics_at(y_va, p_va, thr)
        report["models"][name]["test_calibrated"] = metrics_at(y_te, p_te, thr)
        report["models"][name]["test_calibration_curve"] = calibration_table(y_te, p_te)
        calibrated[name] = (cal, thr)

    best_test = report["models"][best_name]["test_calibrated"]
    clim_test = report["climatology_baseline"]["test"]
    gate = {
        "pr_auc_at_least_2x_base_rate": best_test["pr_auc"] >= 2 * best_test["base_rate"],
        "roc_auc_at_least_0_70": (best_test["roc_auc"] or 0) >= 0.70,
        "beats_climatology_pr_auc": best_test["pr_auc"] > clim_test["pr_auc"],
    }
    validated = all(gate.values())
    report["selected_model"] = best_name
    report["acceptance_gate"] = {**gate, "passed": validated}

    # Feature importance (permutation-free, model-native where available)
    importance = None
    est = fitted[best_name]
    if best_name == "random_forest":
        importance = dict(zip(FEATURE_COLUMNS, map(float, est.feature_importances_)))
    elif best_name == "logistic_regression":
        coefs = est.named_steps["clf"].coef_[0]
        importance = dict(zip(FEATURE_COLUMNS, map(float, coefs)))
    if importance is None:
        from sklearn.inspection import permutation_importance
        sample = val.sample(min(len(val), 20000), random_state=0)
        pi = permutation_importance(est, sample[FEATURE_COLUMNS].to_numpy(), sample["label"].to_numpy(),
                                    scoring="average_precision", n_repeats=5, random_state=0, n_jobs=-1)
        importance = dict(zip(FEATURE_COLUMNS, map(float, pi.importances_mean)))
    report["feature_importance"] = {"model": best_name, "method": {
        "random_forest": "impurity importance", "logistic_regression": "standardised coefficients",
    }.get(best_name, "permutation importance (validation PR-AUC)"), "values": importance}

    out_dir = settings.resolved_ml_model_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "evaluation_report.json").write_text(json.dumps(report, indent=2))

    cal, thr = calibrated[best_name]
    provenance = json.loads(PROVENANCE.read_text()) if PROVENANCE.exists() else {}
    metadata = {
        "model_version": MODEL_VERSION,
        "model_name": best_name,
        "trained_at_utc": report["generated_at_utc"],
        "validated": validated,
        "acceptance_gate": report["acceptance_gate"],
        "target": "Probability that >=1 nominal/high-confidence VIIRS S-NPP thermal anomaly is detected in a 0.25° cell on UTC day D",
        "not_a": "Not a probability of a confirmed wildfire; not a fire-spread or severity model",
        "feature_columns": FEATURE_COLUMNS,
        "decision_threshold": thr,
        "test_metrics": best_test,
        "climatology_test_metrics": clim_test,
        "dataset": {k: provenance.get(k) for k in ("period", "region", "label_source", "feature_source", "rows", "positives", "positive_rate", "sha256")},
        "split": report["split"],
        "sklearn_version": sklearn.__version__,
        "known_limitations": [
            "Training features use ERA5-based reanalysis; live inference uses Open-Meteo forecast-model data (distribution shift).",
            "Labels come from one sensor (VIIRS S-NPP); clouds and overpass timing cause missed detections.",
            "0.25° cells (~28 km) are coarse; predictions are regional likelihoods, not point forecasts.",
        ],
    }
    joblib.dump({"model": cal, "feature_columns": FEATURE_COLUMNS}, out_dir / "wildfire_model.joblib")
    (out_dir / "wildfire_model_metadata.json").write_text(json.dumps(metadata, indent=2))
    logger.info("Saved artifacts to %s (validated=%s)", out_dir, validated)
    logger.info("Test (%s): PR-AUC %.4f (base %.4f, climatology %.4f) ROC-AUC %.4f F1 %.3f",
                best_name, best_test["pr_auc"], best_test["base_rate"], clim_test["pr_auc"], best_test["roc_auc"], best_test["f1"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
