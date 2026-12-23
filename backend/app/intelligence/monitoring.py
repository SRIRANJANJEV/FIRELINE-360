"""Prediction execution tracking, history and distribution monitoring.

Each tracked run records engine, model version, artifact hash, timing, status (ok / partial / unavailable / failed),
missing inputs, input freshness and an output summary. The engine's own output is passed through unchanged.
Model uncertainty (calibration, validation metrics) and input/sensor uncertainty (missing or stale inputs, provider
quality flags) are reported separately.
"""
from __future__ import annotations

import hashlib
import json
import statistics
import time
from datetime import timedelta

from sqlalchemy.orm import Session

from app.platform.models import PredictionRecord
from app.platform.timeutil import iso_z, utcnow


def _quantiles(values: list[float]) -> dict | None:
    if not values:
        return None
    v = sorted(values)
    q = lambda p: v[min(len(v) - 1, int(round(p * (len(v) - 1))))]  # noqa: E731
    return {"n": len(v), "min": v[0], "p25": q(0.25), "median": q(0.5), "p75": q(0.75), "p90": q(0.9), "max": v[-1],
            "mean": sum(v) / len(v)}


def summarise_nilgiris_grid(grid: dict) -> tuple[dict, list[dict], str]:
    """Output summary, missing inputs, status for an engine predict_grid() result (read-only)."""
    if not grid.get("available"):
        return {"available": False, "reason": grid.get("reason")}, [{"input": "engine", "reason": grid.get("reason")}], "unavailable"
    probs, missing, by_date = [], [], {}
    for c in grid.get("cells", []):
        if "error" in c:
            missing.append({"cell_id": c["cell_id"], "reason": c["error"]})
            continue
        for p in c.get("predictions", []):
            if p.get("probability") is None:
                missing.append({"cell_id": c["cell_id"], "date": p["date"], "reason": p.get("note", "missing")})
            else:
                probs.append(p["probability"])
                by_date.setdefault(p["date"], []).append(p["probability"])
    thr = grid.get("threshold")
    summary = {"cells": len(grid.get("cells", [])), "predictions": len(probs), "missing": len(missing), "threshold": thr,
               "distribution": _quantiles(probs),
               "by_date": {d: {**(_quantiles(v) or {}), "above_threshold": sum(x >= thr for x in v) if thr is not None else None} for d, v in by_date.items()},
               "engine_generated_at": grid.get("generated_at_utc"),
               "values": {c["cell_id"]: [p.get("probability") for p in c.get("predictions", [])] for c in grid.get("cells", []) if "predictions" in c}}
    status = "ok" if not missing else ("partial" if probs else "unavailable")
    return summary, missing, status


def record_run(db: Session, *, engine: str, quantity: str, subject: str, model_version: str | None, artifact_sha256: str | None,
               registry_entry_id: int | None, inputs: dict, output: dict, status: str, duration_ms: float | None, error: str | None,
               missing: list | None, input_freshness: dict | None, request_id: str | None, actor_user_id: int | None) -> PredictionRecord:
    rec = PredictionRecord(engine=engine, quantity=quantity, subject=subject, model_version=model_version or "unknown",
                           input_hash=hashlib.sha256(json.dumps(inputs, sort_keys=True, default=str).encode()).hexdigest(),
                           output=json.dumps(output, default=str), request_id=request_id, status=status, duration_ms=duration_ms,
                           error=error, missing_inputs=json.dumps(missing or []), input_freshness=json.dumps(input_freshness or {}, default=str),
                           artifact_sha256=artifact_sha256, registry_entry_id=registry_entry_id, actor_user_id=actor_user_id)
    db.add(rec)
    return rec


def timed(fn):
    t0 = time.perf_counter()
    try:
        return fn(), None, (time.perf_counter() - t0) * 1000
    except Exception as e:  # tracked as a model failure; re-raised by the caller if needed
        return None, f"{type(e).__name__}: {e}", (time.perf_counter() - t0) * 1000


def record_as_dict(r: PredictionRecord, include_output: bool = False) -> dict:
    d = {"id": r.id, "created_at": iso_z(r.created_at), "engine": r.engine, "model_version": r.model_version, "quantity": r.quantity,
         "subject": r.subject, "status": r.status, "duration_ms": r.duration_ms, "error": r.error, "input_hash": r.input_hash,
         "artifact_sha256": r.artifact_sha256, "registry_entry_id": r.registry_entry_id, "request_id": r.request_id,
         "missing_inputs": json.loads(r.missing_inputs or "[]"), "input_freshness": json.loads(r.input_freshness or "{}")}
    out = json.loads(r.output or "{}")
    d["summary"] = {k: v for k, v in out.items() if k != "values"} if not include_output else out
    return d


def monitoring_summary(db: Session, hours: int = 168) -> dict:
    since = utcnow() - timedelta(hours=hours)
    out = {}
    for engine in [e[0] for e in db.query(PredictionRecord.engine).distinct().all()]:
        rows = db.query(PredictionRecord).filter(PredictionRecord.engine == engine, PredictionRecord.created_at >= since) \
            .order_by(PredictionRecord.created_at).all()
        if not rows:
            continue
        status_counts: dict[str, int] = {}
        for r in rows:
            status_counts[r.status or "ok"] = status_counts.get(r.status or "ok", 0) + 1
        series = []
        for r in rows:
            dist = json.loads(r.output or "{}").get("distribution")
            if dist:
                series.append({"at": iso_z(r.created_at), "mean": dist["mean"], "p90": dist["p90"], "n": dist["n"], "model_version": r.model_version})
        drift = None
        if len(series) >= 6:
            trail = [s["mean"] for s in series[:-1]][-20:]
            med = statistics.median(trail)
            mad = statistics.median([abs(x - med) for x in trail]) or 1e-9
            z = (series[-1]["mean"] - med) / (1.4826 * mad)
            drift = {"latest_mean": series[-1]["mean"], "trailing_median": med, "robust_z": round(z, 2), "flag": abs(z) > 3.5,
                     "note": "Heuristic shift indicator on the output distribution (robust z vs trailing runs). A flag means 'look', "
                             "not 'the model is wrong'; seasonal weather legitimately moves forecasts."}
        last = rows[-1]
        durations = [r.duration_ms for r in rows if r.duration_ms is not None]
        out[engine] = {"runs": len(rows), "status_counts": status_counts, "failure_rate": round(status_counts.get("failed", 0) / len(rows), 3),
                       "last_run": record_as_dict(last), "mean_duration_ms": round(sum(durations) / len(durations), 1) if durations else None,
                       "model_versions": sorted({r.model_version for r in rows}), "distribution_series": series[-100:], "drift": drift,
                       "missing_input_runs": sum(1 for r in rows if json.loads(r.missing_inputs or "[]"))}
    return {"window_hours": hours, "engines": out}
