"""PS1 THE BLACKOUT competition API (read-only; serves files produced by app.competition.blackout.pipeline).

Separate from the Nilgiris endpoints. Predictions and CAL01 ground truth are returned under different keys.
"""
import json
from functools import lru_cache

import numpy as np
import pandas as pd
from fastapi import APIRouter, HTTPException, Query

from app.competition.blackout import data as D
from app.core.config import BACKEND_DIR

router = APIRouter(tags=["blackout"])
TARGETS = ["burning_now", "affected_now", "new_affected_3", "new_affected_6"]
V2_DIR = BACKEND_DIR / "competition_outputs" / "blackout_v2"
ANALYSIS_DIR = BACKEND_DIR / "competition_outputs" / "blackout_analysis"
VERSION_LABEL = {"v1": "v1 · two-stage ML (HGB / RF) + mean-field physics rules",
                 "v2": "v2 · stochastic-ensemble physics + thermal data assimilation"}


def _out():
    return D.OUTPUT_DIR


def _json(path) -> dict | None:
    return json.loads(path.read_text()) if path.exists() else None


def _v2_eval() -> dict | None:
    return _json(V2_DIR / "evaluation.json")


def _primary() -> str:
    ev = _v2_eval()
    return "v2" if ev and ev.get("decision", {}).get("adopt_v2") else "v1"


def _root(version: str | None) -> tuple[str, object]:
    v = version or _primary()
    if v not in ("v1", "v2"):
        raise HTTPException(status_code=400, detail="version must be v1 or v2")
    root = _out() if v == "v1" else V2_DIR
    if not (root / "predictions").exists():
        raise HTTPException(status_code=404, detail=f"{v} outputs not generated")
    return v, root


def _centroid(w: np.ndarray) -> tuple[float, float] | None:
    w = np.clip(np.asarray(w, dtype=float), 0, None)
    if w.sum() <= 0:
        return None
    n = np.arange(D.GRID * D.GRID)
    return float((n // D.GRID * w).sum() / w.sum()), float((n % D.GRID * w).sum() / w.sum())


def _bearing(a, b) -> float | None:
    """Grid bearing from a to b in degrees: 0 = +row (grid north), 90 = +col (grid east)."""
    if a is None or b is None or (abs(b[0] - a[0]) < 1e-9 and abs(b[1] - a[1]) < 1e-9):
        return None
    return float(np.degrees(np.arctan2(b[1] - a[1], b[0] - a[0])) % 360)


def _comparison() -> dict | None:
    ev2 = _v2_eval()
    if not ev2:
        return None
    out = {}
    for t in TARGETS:
        v = ev2["targets"][t]
        out[t] = {"v1_forward_pr_auc": v["v1_forward_pr_auc"], "v2_forward_pr_auc": {k: v["per_checkpoint_pr_auc"][k] for k in ("30", "42", "54", "66")},
                  "v1_mean": v["v1_forward_mean_pr_auc"], "v2_mean": v["forward_mean_pr_auc"], "base_rate": v["base_rate"],
                  "v2_pooled_at_forward_thresholds": v["forward_pooled_at_forward_thresholds"],
                  "v2_seed_stability_max_abs_diff": v["seed_stability_max_abs_diff"]}
    return {"targets": out, "decision": ev2["decision"], "v2_config": ev2["config"], "v2_method": ev2["method"]}


@lru_cache(maxsize=1)
def _evaluation(mtime: float) -> dict:
    return json.loads((_out() / "evaluation.json").read_text())


def _eval() -> dict | None:
    p = _out() / "evaluation.json"
    return _evaluation(p.stat().st_mtime) if p.exists() else None


def _checkpoints() -> dict[str, list[int]]:
    if not D.raw_present():
        return {}
    cp = D.load_checkpoints()
    return {s: sorted(g["cutoff_step"].astype(int).tolist()) for s, g in cp.groupby("scenario_id")}


@router.get("/blackout/status")
def status():
    ev = _eval()
    if not ev:
        return {"available": False, "reason": "Pipeline outputs not found. Run: python -m app.competition.blackout.pipeline"}
    tm = json.loads((_out() / "transition_model.json").read_text())
    return {
        "available": True, "primary_version": _primary(), "version_labels": VERSION_LABEL, "comparison": _comparison(),
        "generated_at_utc": ev["generated_at_utc"], "pipeline_version": ev["pipeline_version"],
        "validation": ev["validation"], "training_population": ev["training_population"], "blind_note": ev["blind_note"],
        "transition_model": {"validation": tm["validation"], "selection": tm["selection"], "per_model_mean": tm["per_model_mean"]},
        "targets": {t: {"stage": v.get("stage"), "chosen": v["selection"]["chosen"],
                        "forward": v["summary"]["forward"], "spatial": v["summary"]["spatial"],
                        "final": {k: v["final"][k] for k in ("threshold", "forward_oof_calibrated_metrics", "forward_oof_by_checkpoint",
                                                             "forward_oof_calibration_deciles")}}
                    for t, v in ev["targets"].items()},
    }


@router.get("/blackout/scenarios")
def scenarios():
    if not D.raw_present():
        raise HTTPException(status_code=404, detail="Competition data not extracted")
    cat = D.load_scenarios().to_dict("records")
    cps = _checkpoints()
    out = []
    for s in cat:
        sid = s["scenario_id"]
        out.append({**s, "has_labels": s["split"] == "calibration",
                    "checkpoints": [{"cutoff_step": c, "cutoff_minute": c * D.STEP_MIN,
                                     "prediction_available": (_out() / "predictions" / sid / f"cutoff_{c:02d}.csv").exists()}
                                    for c in cps.get(sid, [])]})
    return {"scenarios": out, "grid": {"size": D.GRID, "cell_m": D.CELL_M, "step_minutes": D.STEP_MIN}}


@router.get("/blackout/analysis")
def analysis():
    """Experiment and audit reports (physics v2, assimilation, robustness by direction, what-if interventions)."""
    names = ("physics_v2", "assimilation_adaptive", "robustness", "intervention_whatif")
    rep = {n: _json(ANALYSIS_DIR / f"{n}.json") for n in names}
    if rep["physics_v2"]:
        rep["physics_v2"] = {k: rep["physics_v2"][k] for k in ("selection_on_cutoff_18", "diagnostic_mean_over_30_66", "sectors", "checkpoints")}
    return {"available": {n: rep[n] is not None for n in names}, **rep}


def _observed(scenario_id: str, cutoff: int) -> dict:
    """Thermal evidence available at the checkpoint (data.available): latest-6-step max reading and ever-hot cells."""
    th, _ = D.load_thermal()
    t = D.available(th, scenario_id, cutoff).dropna(subset=["thermal_frac"])
    n = t["cell_id"].str[1:].astype(int)
    recent = t[(cutoff - t["event_step"]) < 6]
    mx = np.zeros(D.GRID * D.GRID)
    if len(recent):
        g = recent.groupby(recent["cell_id"].str[1:].astype(int))["thermal_frac"].max()
        mx[g.index.to_numpy()] = g.to_numpy()
    ever = np.zeros(D.GRID * D.GRID, dtype=int)
    ever[n[t["thermal_frac"] >= 0.5].unique()] = 1
    return {"label": "Observed thermal packets with available_step <= cutoff (sensor readings, not predictions)",
            "max_reading_last6": np.round(mx, 3).tolist(), "hot_ever": ever.tolist(),
            "cells_observed_last6": int((mx > 0).sum() + 0), "cells_hot_ever": int(ever.sum())}


def _wind_field(scenario_id: str, cutoff: int) -> dict:
    from app.competition.blackout.features import weather_state
    st = weather_state(scenario_id, cutoff)["stations"]
    return {"label": "Latest available observation per station (direction fallback = scenario mean when a station has none)",
            "stations": [{"station_id": i, "x_m": float(r.x_m), "y_m": float(r.y_m), "u": round(float(r.u), 3), "v": round(float(r.v), 3),
                          "wind_ms": round(float(r.wind_ms), 2), "wind_from": round(float(r.wind_from), 1),
                          "age_steps": None if pd.isna(r.wind_ms_age) else int(r.wind_ms_age), "direction_fallback": bool(r.wind_from_fallback)}
                         for i, r in st.iterrows()]}


@router.get("/blackout/{scenario_id}/{cutoff_step}")
def checkpoint(scenario_id: str, cutoff_step: int, version: str | None = Query(None, description="v1 or v2; default = primary")):
    cps = _checkpoints()
    if scenario_id not in cps or cutoff_step not in cps[scenario_id]:
        raise HTTPException(status_code=404, detail="Unknown scenario or checkpoint")
    ver, root = _root(version)
    meta_p = _out() / "meta" / f"{scenario_id}_cutoff_{cutoff_step:02d}.json"
    meta = json.loads(meta_p.read_text()) if meta_p.exists() else None
    if meta and D.raw_present():  # sensor_sources.csv descriptions (added after the v1 meta files were written)
        reg = D.load_sensor_sources().set_index("source_id")
        for s_id, v in meta.get("by_source", {}).items():
            if s_id in reg.index:
                v.setdefault("sensor_type", str(reg.loc[s_id, "sensor_type"]))
                v.setdefault("description", str(reg.loc[s_id, "description"]))
    pred_p = root / "predictions" / scenario_id / f"cutoff_{cutoff_step:02d}.csv"
    body: dict = {"scenario_id": scenario_id, "cutoff_step": cutoff_step, "cutoff_minute": cutoff_step * D.STEP_MIN,
                  "grid_size": D.GRID, "meta": meta, "version": ver, "version_label": VERSION_LABEL[ver],
                  "observed": _observed(scenario_id, cutoff_step), "wind_field": _wind_field(scenario_id, cutoff_step)}
    if pred_p.exists():
        df = pd.read_csv(pred_p).sort_values(["row", "col"])
        body["prediction"] = {
            "type": df["prediction_type"].iloc[0], "burnable": df["burnable"].tolist(),
            "probability": {t: df[f"p_{t}"].round(4).tolist() for t in TARGETS},
            "binary": {t: df[t].astype(int).tolist() for t in TARGETS},
            "counts": {t: int(df[t].sum()) for t in TARGETS},
        }
        ign = D.cell_to_rc(D.load_scenarios().set_index("scenario_id").loc[scenario_id, "initial_ignition_cell"])
        c_aff = _centroid(df["p_affected_now"].to_numpy())
        c_new = _centroid(df["p_new_affected_6"].to_numpy())
        body["spread"] = {"label": "Probability-weighted centroids of the PREDICTION; bearings are grid bearings (0 = grid north/+row, 90 = grid east/+col)",
                          "ignition_rc": list(ign), "affected_centroid_rc": c_aff, "new6_centroid_rc": c_new,
                          "bearing_ignition_to_affected": _bearing(ign, c_aff), "bearing_affected_to_new6": _bearing(c_aff, c_new)}
    else:
        body["prediction"] = None
        body["prediction_unavailable_reason"] = (("CAL01 cutoff 18 has no earlier checkpoint to train on in forward-chaining "
                                                  "validation, so no honest out-of-fold prediction exists." if ver == "v1" else
                                                  "CAL01 cutoff 18 has no earlier checkpoint to fit the v2 calibration on, so no honest "
                                                  "out-of-sample calibrated prediction exists.") if scenario_id == "CAL01"
                                                 else "Prediction file not generated")
    if scenario_id == "CAL01":
        t = D.load_truth()
        t = t[t["cutoff_step"] == cutoff_step].copy()
        t["n"] = t["cell_id"].str[1:].astype(int)
        t = t.sort_values("n")
        body["ground_truth"] = {"label": "CAL01 calibration truth (provided labels)", **{k: t[k].astype(int).tolist() for k in TARGETS},
                                "counts": {k: int(t[k].sum()) for k in TARGETS}}
        if body.get("spread"):
            ign = tuple(body["spread"]["ignition_rc"])
            c_t = _centroid(t["affected_now"].to_numpy())
            body["spread"]["truth_affected_centroid_rc"] = c_t
            body["spread"]["truth_bearing_ignition_to_affected"] = _bearing(ign, c_t)
        ev = _eval() if ver == "v1" else _v2_eval()
        if ev and body["prediction"]:
            key = "forward_oof_by_checkpoint" if ver == "v1" else "forward_calibrated_by_checkpoint"
            body["checkpoint_metrics"] = {k: (v["final"][key] if ver == "v1" else v[key]).get(str(cutoff_step)) for k, v in ev["targets"].items()}
    else:
        body["ground_truth"] = None
    res_p = root / "resources" / f"{scenario_id}.json"
    if res_p.exists():
        r = json.loads(res_p.read_text())
        body["resources"] = {"method": r["method"], "disclaimer": r["disclaimer"], "plan": r["plans"].get(str(cutoff_step)),
                             "units": D.load_resources().to_dict("records")}
    return body


@router.get("/blackout/benchmark")
def resource_benchmark(version: str | None = Query(None, description="v1 or v2; default = primary")):
    """Allocation policies on identical inputs. Coverage/logistics only; containment is not measured."""
    ver, root = _root(version)
    p = root / "resources" / "benchmark.json"
    if not p.exists():
        raise HTTPException(status_code=404, detail="Benchmark not generated. Run the pipeline.")
    b = json.loads(p.read_text())
    recs = {}
    for scen, r in b["results"].items():
        near, glob = r["nearest"], r["global_marginal"]
        cov = (glob["predicted_risk_covered"] / near["predicted_risk_covered"] - 1) * 100 if near["predicted_risk_covered"] else None
        trav = glob["total_travel_km"] / near["total_travel_km"] if near["total_travel_km"] else None
        recs[scen] = {
            "coverage_gain_pct_global_vs_nearest": round(cov, 1) if cov is not None else None,
            "travel_ratio_global_vs_nearest": round(trav, 2) if trav else None,
            "guidance": ("Prioritise risk coverage: use global_marginal (most predicted risk, fewest high-risk cells uncovered). "
                         "Prioritise fast arrival: use nearest (shortest travel, earliest arrival). No policy dominates on all metrics; "
                         "containment effect is not measured."),
        }
        bal = r.get("hungarian_penalty_0.5")
        if bal and near["predicted_risk_covered"] and glob["predicted_risk_covered"] and glob["total_travel_km"]:
            recs[scen]["balanced_policy"] = {
                "policy": "hungarian_penalty_0.5",
                "coverage_vs_nearest_pct": round((bal["predicted_risk_covered"] / near["predicted_risk_covered"] - 1) * 100, 1),
                "coverage_share_of_global_pct": round(bal["predicted_risk_covered"] / glob["predicted_risk_covered"] * 100, 1),
                "travel_share_of_global_pct": round(bal["total_travel_km"] / glob["total_travel_km"] * 100, 1)}
    wi = _json(ANALYSIS_DIR / "intervention_whatif.json") if ver == "v2" else None
    what_if = None
    if wi:
        what_if = {"label": "WHAT-IF ONLY: model-internal comparison under an ASSUMED unit effectiveness. Not a measured or "
                            "validated burned-area or containment result.",
                   "protocol": wi["protocol"],
                   "by_scenario": {s_: {"expected_new6_no_intervention_total": v["expected_new6_no_intervention_total"],
                                        "expected_cells_spared": v["total_over_checkpoints"]} for s_, v in wi["scenarios"].items()}}
    return {**b, "version": ver, "recommendations": recs, "what_if": what_if}
