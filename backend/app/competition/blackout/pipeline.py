"""End-to-end PS1 THE BLACKOUT pipeline.

Usage (from backend/):  python -m app.competition.blackout.pipeline

Outputs (backend/competition_outputs/blackout/):
  predictions/<SCENARIO>/cutoff_<NN>.csv   per-cell probabilities + binary predictions
  predictions/submission_<SCENARIO>.csv    calibration_truth-shaped binary predictions (all checkpoints)
  meta/<SCENARIO>_cutoff_<NN>.json         wind state/history + sensor availability as of the checkpoint
  resources/<SCENARIO>.json                unit allocation plans (decision support)
  evaluation.json, transition_model.json, manifest.json
CAL01 rows are OUT-OF-FOLD (spatial CV) predictions, never in-sample fits. BLIND rows come from the final
CAL01-trained models; no blind labels exist or are used.
"""
from __future__ import annotations

import hashlib
import json
import logging
import sys
import time
from datetime import datetime

import joblib
import numpy as np
import pandas as pd
import sklearn

from app.competition.blackout import data as D
from app.competition.blackout import staged as S
from app.competition.blackout.features import FRONT_COLUMNS, build_features, feature_columns, front_features
from app.competition.blackout.modeling import TARGETS, consistent_labels
from app.competition.blackout.resources import benchmark, plan_scenario
from app.competition.blackout.spread import train_transition_model

logger = logging.getLogger("blackout")
PIPELINE_VERSION = "1.0.0"


def _jsonable(o):
    if isinstance(o, dict):
        return {str(k): _jsonable(v) for k, v in o.items() if not isinstance(v, np.ndarray)}
    if isinstance(o, list):
        return [_jsonable(v) for v in o]
    if isinstance(o, (np.floating, np.integer)):
        return o.item()
    if isinstance(o, float) and np.isnan(o):
        return None
    return o


_H1, _H2 = D.forecast_horizons() if D.raw_present() else (3, 6)  # read from checkpoints.csv and validated
HORIZON = {"burning_now": 0, "affected_now": 0, "new_affected_3": _H1, "new_affected_6": _H2}


def reachable_mask(scenario_id: str, cutoff: int, horizon: int) -> np.ndarray:
    """Cells within Chebyshev distance cutoff+horizon of the scenario's step-0 ignition cell (neighbour spread is at most
    one cell per step). Verified to hold for every CAL01 truth label; it only binds at early checkpoints."""
    ir, ic = D.cell_to_rc(D.load_scenarios().set_index("scenario_id").loc[scenario_id, "initial_ignition_cell"])
    rr, cc = np.mgrid[0:D.GRID, 0:D.GRID]
    return (np.maximum(abs(rr - ir), abs(cc - ic)) <= cutoff + horizon).ravel()


def prediction_frame(f: pd.DataFrame, probs: dict[str, np.ndarray], thresholds: dict[str, float], kind: str) -> pd.DataFrame:
    burnable = f["burnable"].to_numpy()
    scen, cut = f["scenario_id"].iloc[0], int(f["cutoff_step"].iloc[0])
    probs = {t: np.where((burnable == 1) & reachable_mask(scen, cut, HORIZON[t]), p, 0.0) for t, p in probs.items()}
    binary = consistent_labels({t: (probs[t] >= thresholds[t]).astype(int) for t in TARGETS}, burnable)
    out = pd.DataFrame({"scenario_id": f["scenario_id"], "cutoff_step": f["cutoff_step"], "cell_id": f["cell_id"],
                        "row": f["cell_id"].str[1:].astype(int) // D.GRID, "col": f["cell_id"].str[1:].astype(int) % D.GRID,
                        "burnable": burnable})
    for t in TARGETS:
        out[f"p_{t}"] = np.round(probs[t], 5)
    for t in TARGETS:
        out[t] = binary[t]
    out["prediction_type"] = kind
    return out


def run() -> dict:
    t0 = time.time()
    D.ensure_dirs()
    out = D.OUTPUT_DIR
    import shutil
    if (out / "predictions").exists():  # generated files only; regenerated below, so stale outputs cannot survive
        shutil.rmtree(out / "predictions")
    for sub in ("predictions", "meta", "resources"):
        (out / sub).mkdir(parents=True, exist_ok=True)
    reports = {"thermal": D.load_thermal()[1], "weather_packets": D.load_weather_packets()[1],
               "terrain": D.load_terrain()[1], "transitions": D.load_transitions()[1]}

    # Model 5: next-step ignition from historical transitions (multi-scenario validation)
    tmodel, treport = train_transition_model(D.load_transitions()[0])
    joblib.dump(tmodel, D.ARTIFACT_DIR / "transition_model.joblib")
    (out / "transition_model.json").write_text(json.dumps(_jsonable(treport), indent=2))
    logger.info("transition model: %s", treport["selection"]["chosen"])

    # Features for all 15 checkpoints (packets filtered by available_step <= cutoff inside build_features)
    feats, Ps = {}, {}
    for cp in D.all_checkpoints():
        f, meta = build_features(cp.scenario_id, cp.cutoff_step, tmodel)
        Ps[(cp.scenario_id, cp.cutoff_step)] = meta.pop("_P")
        feats[(cp.scenario_id, cp.cutoff_step)] = f
        (out / "meta" / f"{cp.scenario_id}_cutoff_{cp.cutoff_step:02d}.json").write_text(json.dumps(_jsonable(meta), indent=1))
    cols = feature_columns(next(iter(feats.values())))
    burnable_grid = D.load_terrain()[0]["burnable"].to_numpy().astype(float)

    # CAL01 supervised training (burnable cells only; unburnable cells are structurally 0)
    truth = D.load_truth()
    cal = pd.concat([feats[("CAL01", c)] for c in sorted({c for s, c in feats if s == "CAL01"})], ignore_index=True)
    cal = cal.merge(truth.drop(columns=["burnable"]), on=["scenario_id", "cutoff_step", "cell_id"], how="left", validate="one_to_one")
    if cal[TARGETS].isna().any().any():
        raise ValueError("missing CAL01 truth rows")
    calb = cal[cal["burnable"] == 1].reset_index(drop=True)

    evaluation, models, fwd_oof = {}, {}, {}
    ev = S.evaluate(calb, cols, "affected_now", Ps, burnable_grid, None)
    models["affected_now"], fin = S.fit_final(calb, cols, "affected_now", ev, calibration_source="spatial")
    s1 = ev["chosen_cfg"]
    evaluation["affected_now"] = {"selection": ev["selection"], "summary": ev["summary"], "folds": ev["folds"], "final": fin, "stage": 1}
    fwd_oof["affected_now"] = ev["forward_oof"]
    # training rows for stage-2 final models: front features from OUT-OF-FOLD stage-1 predictions
    calb_front = S.add_front(calb, S.stage1_oof(calb, s1, cols, k=4), Ps, burnable_grid)
    for target in S.STAGE2:
        ev = S.evaluate(calb, cols, target, Ps, burnable_grid, s1)
        models[target], fin = S.fit_final(calb_front, cols, target, ev)
        evaluation[target] = {"selection": ev["selection"], "summary": ev["summary"], "folds": ev["folds"], "final": fin, "stage": 2}
        fwd_oof[target] = ev["forward_oof"]
    for t in TARGETS:
        logger.info("%s: chosen %s | forward PR-AUC %s", t, evaluation[t]["selection"]["chosen"],
                    {k: round(v["pr_auc"], 3) for k, v in evaluation[t]["summary"]["forward"].items()})
    joblib.dump({"models": models, "feature_columns": cols, "stage1": s1.name, "pipeline_version": PIPELINE_VERSION},
                D.ARTIFACT_DIR / "cal01_models.joblib")

    thresholds = {t: models[t].threshold for t in TARGETS}
    # CAL01: forward-chaining out-of-fold predictions (cutoff 18 has no earlier training data -> not predicted)
    pred_frames = {"CAL01": {}}
    for c in S.FORWARD_TEST:
        f = feats[("CAL01", c)]
        m = calb["cutoff_step"].to_numpy() == c
        idx = calb.loc[m, "cell_id"].str[1:].astype(int).to_numpy()
        probs = {}
        for t in TARGETS:
            p = np.zeros(len(f))
            p[idx] = S.apply_platt(np.clip(fwd_oof[t][m], 1e-6, 1 - 1e-6), models[t].a, models[t].b)
            probs[t] = p
        pred_frames["CAL01"][c] = prediction_frame(f, probs, thresholds, "cal01_forward_chaining_out_of_fold")

    # Blind inference: stage 1 -> front features -> stage 2 (final CAL01-trained models; no labels)
    for scen in ("BLIND01", "BLIND02"):
        pred_frames[scen] = {}
        for c in sorted(c for s, c in feats if s == scen):
            f = feats[(scen, c)].copy()
            p_aff = models["affected_now"].predict_proba(f) * burnable_grid
            ff = front_features(models["affected_now"].raw(f) * burnable_grid, Ps[(scen, c)], burnable_grid)  # raw, as in training
            for col in FRONT_COLUMNS:
                f[col] = ff[col].to_numpy()
            probs = {"affected_now": p_aff, **{t: models[t].predict_proba(f) for t in S.STAGE2}}
            pred_frames[scen][c] = prediction_frame(f, probs, thresholds, "blind_model_prediction")

    bench = {}
    for scen, frames in pred_frames.items():
        (out / "predictions" / scen).mkdir(parents=True, exist_ok=True)
        for c, df in frames.items():
            df.to_csv(out / "predictions" / scen / f"cutoff_{c:02d}.csv", index=False)
        sub = pd.concat(frames.values())[["scenario_id", "cutoff_step", "cell_id", *TARGETS, "burnable"]]
        sub.to_csv(out / "predictions" / f"submission_{scen}.csv", index=False)
        plan = plan_scenario({c: df for c, df in frames.items()}, D.load_resources())
        (out / "resources" / f"{scen}.json").write_text(json.dumps(_jsonable(plan), indent=1))
        bench[scen] = benchmark({c: df for c, df in frames.items()}, D.load_resources())

    (out / "resources" / "benchmark.json").write_text(json.dumps({
        "note": "Identical inputs (same predictions, unit start cells, speed/capacity/cooldown). Metrics are about predicted-risk "
                "coverage and logistics only. Burned area and time to containment are NOT measured: the supplied data contain no "
                "information on what a unit does to fire spread, so any simulated suppression effect would be invented.",
        "results": bench}, indent=1))
    summary = {
        "generated_at_utc": datetime.utcnow().isoformat() + "Z", "pipeline_version": PIPELINE_VERSION,
        "sklearn_version": sklearn.__version__, "runtime_seconds": round(time.time() - t0, 1),
        "data_cleaning": reports, "feature_count": len(cols), "feature_columns": cols,
        "training_population": f"CAL01, 5 checkpoints x {int((cal['burnable'] == 1).sum() / 5)} burnable cells = {len(calb)} rows",
        "validation": "PRIMARY: forward chaining within CAL01 (train on earlier checkpoints, test each of 30/42/54/66). "
                      "SECONDARY: spatial GroupKFold(4) over 16 blocks of 16x16 cells. Thresholds from inner spatial GroupKFold(3) "
                      "inside training data; final Platt calibration + threshold from forward-chaining OOF. Stage-1 (affected) "
                      "features for stage-2 are always out-of-fold. Single labelled scenario: no cross-scenario validation.",
        "pipeline_v1_finding": "v1 selected by spatial CV; temporal check showed burning/new_affected models failed forward in time "
                               "(e.g. new_affected_6 RF ROC 0.36), so v1 outputs were superseded before any were published.",
        "targets": evaluation,
        "blind_note": "BLIND01/BLIND02 have no labels; their predictions are not evaluated.",
        "plausibility_counts": {
            "note": "Predicted cell counts per checkpoint next to CAL01 TRUTH counts. A sanity check against broken outputs, not an accuracy measure.",
            "cal01_truth": {int(c): {t: int(g[t].sum()) for t in TARGETS} for c, g in truth.groupby("cutoff_step")},
            **{scen: {int(c): {t: int(df[t].sum()) for t in TARGETS} for c, df in frames.items()} for scen, frames in pred_frames.items()},
        },
    }
    (out / "evaluation.json").write_text(json.dumps(_jsonable(summary), indent=1))
    manifest = {p.relative_to(out).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in sorted(out.rglob("*")) if p.is_file() and p.name != "manifest.json"}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1))
    logger.info("done in %.1fs", time.time() - t0)
    return {"targets": {t: evaluation[t]["selection"]["chosen"] for t in TARGETS}, "transition": treport["selection"]["chosen"],
            "files": len(manifest)}


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    print(json.dumps(run(), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())


def predict_checkpoint(scenario_id: str, cutoff: int) -> pd.DataFrame:
    """Re-run inference for one checkpoint from the saved artifacts (used for reproducibility checks and the CLI)."""
    bundle = joblib.load(D.ARTIFACT_DIR / "cal01_models.joblib")
    tmodel = joblib.load(D.ARTIFACT_DIR / "transition_model.joblib")
    models = bundle["models"]
    f, meta = build_features(scenario_id, cutoff, tmodel)
    P = meta.pop("_P")
    burnable_grid = D.load_terrain()[0]["burnable"].to_numpy().astype(float)
    p_aff = models["affected_now"].predict_proba(f) * burnable_grid
    ff = front_features(models["affected_now"].raw(f) * burnable_grid, P, burnable_grid)  # raw, as in training
    for col in FRONT_COLUMNS:
        f[col] = ff[col].to_numpy()
    probs = {"affected_now": p_aff, **{t: models[t].predict_proba(f) for t in S.STAGE2}}
    return prediction_frame(f, probs, {t: models[t].threshold for t in TARGETS}, "blind_model_prediction")
