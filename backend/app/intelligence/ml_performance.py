"""ML Performance dashboard payload for the served Nilgiris model.

Every number comes from a stored evaluation artifact or from the live database; nothing is estimated here.
  ml_models/wildfire_model_metadata.json         test + climatology metrics, gate, split, limitations (training run)
  ml_models/evaluation_report.json                calibration curve, per-year and per-cell test metrics (training run)
  ml_models/candidates/<v>/selection.json         rolling-origin validation (out-of-fold) metrics, written before testing
  ml_evaluation/nilgiris_<v>_evaluation.json      curves, threshold sweep, score distribution, permutation importance
                                                   (tools/export_ml_evaluation.py; refuses to write unless the recorded
                                                   test metrics are reproduced exactly)
  ml_evaluation/nilgiris_<v>_validation.json      tools/validate_nilgiris.py: bootstrap CI, ECE, leave-one-cell-out
Metrics that no artifact supports are returned as null with a reason, never as 0.
"""
from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.ml.features import FEATURE_COLUMNS
from app.ml.inference_service import get_ml_service

BACKEND = Path(__file__).resolve().parents[2]
EVAL_DIR = BACKEND / "ml_evaluation"
_sha_cache: dict[str, tuple[float, str]] = {}


def _load(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _sha256(path: Path) -> str | None:
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return None
    hit = _sha_cache.get(str(path))
    if hit and hit[0] == mtime:
        return hit[1]
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    _sha_cache[str(path)] = (mtime, h.hexdigest())
    return h.hexdigest()


def _accuracy(cm: dict | None) -> float | None:
    if not cm:
        return None
    n = sum(cm.get(k, 0) for k in ("tn", "fp", "fn", "tp"))
    return (cm["tn"] + cm["tp"]) / n if n else None


def _metric_set(key: str, split: str, label: str, dataset: str, m: dict | None, extra: dict | None = None, reason: str | None = None) -> dict:
    """One labelled evaluation. `split` is one of training|validation|test|temporal_holdout|spatial_holdout|field_validation|baseline."""
    if not m:
        return {"key": key, "split": split, "label": label, "dataset": dataset, "available": False, "reason": reason or "Not evaluated"}
    cm = m.get("confusion_matrix")
    n = m.get("n")
    pos = m.get("positives")
    out = {"key": key, "split": split, "label": label, "dataset": dataset, "available": True,
           "n": n, "positives": pos, "negatives": (n - pos) if n is not None and pos is not None else None, "base_rate": m.get("base_rate"),
           "accuracy": _accuracy(cm), "precision": m.get("precision"), "recall": m.get("recall"), "f1": m.get("f1"),
           "roc_auc": m.get("roc_auc"), "pr_auc": m.get("pr_auc"), "brier": m.get("brier"), "threshold": m.get("threshold"), "confusion_matrix": cm}
    if extra:
        out.update(extra)
    return out


def performance(db: Session) -> dict[str, Any]:
    from app.platform.models import Incident, PredictionRecord

    svc = get_ml_service()
    st = svc.get_model_status()
    model_dir = Path(st.get("model_dir") or BACKEND / "ml_models")
    meta = _load(model_dir / "wildfire_model_metadata.json") or {}
    report = _load(model_dir / "evaluation_report.json") or {}
    version = meta.get("model_version")
    selection = _load(model_dir / "candidates" / str(version) / "selection.json") or {}
    curves = _load(EVAL_DIR / f"nilgiris_{version}_evaluation.json")
    validation = _load(EVAL_DIR / f"nilgiris_{version}_validation.json")
    artifact = model_dir / "wildfire_model.joblib"
    sha = _sha256(artifact)
    # An evaluation file only counts if it was produced from the artifact that is served now.
    if curves and curves.get("model", {}).get("artifact_sha256") != sha:
        curves = None
    if validation and validation.get("checks", {}).get("artifact", {}).get("sha256") != sha:
        validation = None

    ds = meta.get("dataset", {})
    test_period = f"{meta.get('split', {}).get('test', '>= 2024')} to {ds.get('period', {}).get('end', '?')}"
    geo = (validation or {}).get("checks", {}).get("geographic_generalisation") or {}
    verified = db.query(Incident).filter(Incident.verification_status == "field_verified").count()
    not_verified = db.query(Incident).filter(Incident.verification_status == "not_verified").count()

    evaluations = [
        _metric_set("training", "training", "Training fit", "Development years (<= 2023)", None,
                    reason="Not evaluated. In-sample scores are not reported because they overstate skill; see validation and test."),
        _metric_set("validation", "validation", "Rolling-origin validation (out-of-fold)",
                    "Years 2017-2023, each scored by a model trained on earlier years only; used to select the model and threshold",
                    selection.get("oof_metrics_calibrated")),
        _metric_set("test", "temporal_holdout", "Temporal holdout test",
                    f"Test years {test_period}; never used for selection or threshold choice", meta.get("test_metrics")),
        _metric_set("climatology", "baseline", "Climatology baseline (same test rows)",
                    "Per-cell, per-month detection rate from years <= 2023", meta.get("climatology_test_metrics")),
        _metric_set("spatial", "spatial_holdout", "Spatial holdout (leave-one-cell-out)",
                    "Test years; each cell predicted by a refit that never saw that cell", {"pr_auc": geo.get("pooled_pr_auc_cells_unseen"),
                                                                                             "roc_auc": geo.get("pooled_roc_auc_cells_unseen")} if geo else None,
                    reason="Not evaluated (run tools/validate_nilgiris.py)"),
        _metric_set("field", "field_validation", "Field validation", "Incidents FIELD VERIFIED / NOT VERIFIED by people on the ground", None,
                    reason=f"Insufficient evaluation data: {verified} field-verified and {not_verified} not-verified incidents recorded; "
                           "a pilot season is needed (see PILOT_VALIDATION_PLAN)."),
    ]
    for e in evaluations:
        if e["key"] == "spatial" and e["available"]:
            e.update({"precision": None, "recall": None, "f1": None, "accuracy": None,
                      "note": "Only ranking metrics (PR-AUC, ROC-AUC) were computed for this holdout."})

    last_ok = db.query(PredictionRecord).filter(PredictionRecord.engine == "nilgiris", PredictionRecord.status.in_(["ok", "partial"])) \
        .order_by(PredictionRecord.id.desc()).first()
    last_fail = db.query(PredictionRecord).filter(PredictionRecord.engine == "nilgiris", PredictionRecord.status.in_(["failed", "unavailable"])) \
        .order_by(PredictionRecord.id.desc()).first()

    # Inference smoke test: one row through the loaded artifact (inputs = month-of-year reference means; availability only).
    smoke: dict[str, Any] = {"ok": False, "detail": "model not loaded"}
    if svc.available:
        try:
            import pandas as pd
            ref = (curves or {}).get("training_feature_reference", {}).get("by_month", {}).get(str(datetime.utcnow().month))
            row = {f: (ref[f]["mean"] if ref else 0.0) for f in FEATURE_COLUMNS}
            t0 = time.perf_counter()
            p = float(svc.predict_frame(pd.DataFrame([row]))[0])
            smoke = {"ok": 0.0 <= p <= 1.0, "duration_ms": round((time.perf_counter() - t0) * 1000, 1),
                     "detail": "artifact returned a probability in [0, 1] for a reference input (availability check, not a forecast)"}
        except Exception as e:  # report, never raise
            smoke = {"ok": False, "detail": f"inference failed ({type(e).__name__})"}

    # Input monitoring against the training distribution for the same calendar month.
    grid = svc._grid_cache[1] if getattr(svc, "_grid_cache", None) else None
    inputs: dict[str, Any] = {"available": False, "reason": "No live grid inference since the server started."}
    if grid and grid.get("input_summary") and curves:
        summ = grid["input_summary"]
        ref = curves.get("training_feature_reference", {}).get("by_month", {}).get(str(int(summ["date"][5:7])), {})
        rows = []
        for f, v in summ["feature_means"].items():
            r = ref.get(f)
            z = None if not r or not r.get("std") else round((v - r["mean"]) / r["std"], 2)
            rows.append({"feature": f, "live_mean": v, "reference_mean": r and r["mean"], "reference_std": r and r["std"], "z": z,
                         "flag": z is not None and abs(z) > 2 and f not in ("cell_lat", "cell_lon", "doy_sin", "doy_cos")})
        missing = sum(1 for c in grid.get("cells", []) if "error" in c or any(p.get("probability") is None for p in c.get("predictions", [])))
        inputs = {"available": True, "date": summ["date"], "cells_with_inputs": summ["cells"], "cells_missing_inputs": missing, "features": rows,
                  "reference": "development years (<= 2023), same calendar month",
                  "note": "A shifted input is a reason to look, not proof that the model has degraded. Live inputs come from a forecast model, "
                          "training inputs from reanalysis, so some offset is expected."}

    from app.intelligence.monitoring import monitoring_summary
    mon = monitoring_summary(db, hours=24 * 30).get("engines", {}).get("nilgiris")
    eval_at = (validation or {}).get("generated_utc") or meta.get("trained_at_utc")
    age_days = None
    if eval_at:
        try:
            age_days = round((datetime.now(timezone.utc) - datetime.fromisoformat(eval_at.replace("Z", "+00:00"))).total_seconds() / 86400, 1)
        except ValueError:
            age_days = None

    return {
        "model": {"name": meta.get("model_name"), "version": version, "family": meta.get("model_family"), "status": "served" if svc.available else "unavailable",
                  "trained_at_utc": meta.get("trained_at_utc"), "target": meta.get("target"), "not_a": meta.get("not_a"),
                  "decision_threshold": meta.get("decision_threshold"), "decision_threshold_method": meta.get("decision_threshold_method"),
                  "selection_protocol": meta.get("selection_protocol"), "test_set_note": meta.get("test_set_note"),
                  "acceptance_gate": meta.get("acceptance_gate"), "known_limitations": meta.get("known_limitations", []),
                  "feature_columns": meta.get("feature_columns", []), "artifact_sha256": sha},
        "dataset": {"period": ds.get("period"), "region": ds.get("region"), "rows": ds.get("rows"), "positives": ds.get("positives"),
                    "label_definition": (ds.get("label_source") or {}).get("label_definition"), "label_caveat": (ds.get("label_source") or {}).get("caveat"),
                    "feature_source": (ds.get("feature_source") or {}).get("provider"), "leakage_rule": (ds.get("feature_source") or {}).get("leakage_rule"),
                    "split": meta.get("split")},
        "evaluations": evaluations,
        "uncertainty": (validation or {}).get("checks", {}).get("uncertainty"),
        "calibration": {"curve": report.get("test_calibration_curve"), "split": "temporal_holdout",
                        "ece": (validation or {}).get("checks", {}).get("calibration_test", {}).get("expected_calibration_error"),
                        "method": selection.get("calibration", {}).get("method")},
        "per_year_test": report.get("per_year_test"),
        "per_cell": {"test_cell_seen": report.get("per_cell_test"), "spatial_holdout": geo.get("per_cell")},
        "curves": None if not curves else {k: curves[k] for k in ("split", "split_label", "rows", "positives", "negatives", "model_curves", "climatology_curves",
                                                                  "threshold_sweep", "score_distribution", "permutation_importance", "generated_utc", "generator")},
        "curves_unavailable_reason": None if curves else "No curve artifact for the served model (run tools/export_ml_evaluation.py).",
        "validation_checks": None if not validation else {
            "generated_utc": validation.get("generated_utc"), "reproduced": validation["summary"].get("reproduced"),
            "features_consistent": validation["summary"].get("features_consistent"), "no_split_overlap": validation["summary"].get("no_split_overlap"),
            "covariate_shift_max_smd": validation["checks"].get("covariate_shift_dev_vs_test", {}).get("max_abs")},
        "health": {
            "artifact_present": artifact.exists(), "model_loaded": svc.available, "load_error": st.get("reason_unavailable"),
            "feature_schema_compatible": svc.available and meta.get("feature_columns") == FEATURE_COLUMNS,
            "validated_flag": bool(meta.get("validated")), "acceptance_gate_passed": bool((meta.get("acceptance_gate") or {}).get("passed")),
            "inference_check": smoke,
            "last_successful_prediction": None if not last_ok else {"at": last_ok.created_at.isoformat() + "Z", "status": last_ok.status, "id": last_ok.id},
            "last_failed_prediction": None if not last_fail else {"at": last_fail.created_at.isoformat() + "Z", "id": last_fail.id},
            "last_evaluation_utc": eval_at, "evaluation_age_days": age_days,
        },
        "monitoring": {"window_days": 30, "runs": mon and mon["runs"], "failure_rate": mon and mon["failure_rate"],
                       "missing_input_runs": mon and mon["missing_input_runs"], "mean_duration_ms": mon and mon["mean_duration_ms"],
                       "output_drift": mon and mon["drift"], "output_series": (mon or {}).get("distribution_series", [])[-60:],
                       "inputs": inputs},
        "generated_at_utc": datetime.utcnow().isoformat() + "Z",
    }
