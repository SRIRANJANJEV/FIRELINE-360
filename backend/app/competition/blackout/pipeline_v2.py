"""PS1 THE BLACKOUT — v2: stochastic-ensemble physics with thermal data assimilation.

Usage (from backend/):  python -m app.competition.blackout.pipeline_v2

v1 (backend/competition_outputs/blackout/, trained ML two-stage models) is left untouched. v2 writes to
backend/competition_outputs/blackout_v2/ and trains NO new model:
- the transition model is the saved v1 artifact (historical transitions only, 120 scenarios);
- per checkpoint, 400 Monte-Carlo runs of the cellular automaton from the step-0 ignition cell, with the time-varying
  wind observed by the cutoff (wind persisted after the cutoff) and burn duration D=6 (selected on CAL01 cutoff 18);
- runs are weighted by the quality-weighted likelihood of the thermal packets available at the cutoff, with the
  tempering chosen per checkpoint (label-free) so the effective sample size is 25 % of the runs (target selected on
  CAL01 cutoff 18 only);
- CAL01 labels are used only for Platt calibration and the max-F1 threshold. Forward evaluation fits them on CAL01
  checkpoints earlier than the test checkpoint; the blind calibration uses all five CAL01 checkpoints.
Experiments that led to this design: app/competition/blackout/experiments/{physics_v2,assimilation}.py and
competition_outputs/blackout_analysis/*.json.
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

from app.competition.blackout import data as D
from app.competition.blackout.experiments.assimilation import tau_for_ess, thermal_obs, weights
from app.competition.blackout.modeling import TARGETS, apply_platt, max_f1_threshold, metrics, platt
from app.competition.blackout.pipeline import prediction_frame
from app.competition.blackout.spread import ensemble_ignition_times, ensemble_summary, thermal_log_likelihood, wind_field_by_step
from app.core.config import BACKEND_DIR

logger = logging.getLogger("blackout.v2")
PIPELINE_VERSION = "2.0.0"
V2_OUT = BACKEND_DIR / "competition_outputs" / "blackout_v2"
V1_OUT = D.OUTPUT_DIR
CONFIG = {"burn_steps": 6, "runs": 400, "ess_fraction": 0.25, "seed_base": 1000, "stability_seed_base": 2000}
KEY = {"affected_now": "ens_affected", "burning_now": "ens_burning", "new_affected_3": "ens_new3", "new_affected_6": "ens_new6"}
FORWARD_TEST = [30, 42, 54, 66]


def ensemble_probs(scenario_id: str, cutoff: int, tmodel, terrain: pd.DataFrame, seed_base: int | None = None) -> tuple[dict, dict]:
    """Assimilated ensemble probabilities for one checkpoint. Uses only packets with available_step <= cutoff."""
    seed = (CONFIG["seed_base"] if seed_base is None else seed_base) + cutoff
    fields = wind_field_by_step(scenario_id, cutoff, terrain)
    t_ign = ensemble_ignition_times(scenario_id, cutoff, tmodel, terrain, CONFIG["burn_steps"], runs=CONFIG["runs"], seed=seed,
                                    wind_fields=fields)
    obs = thermal_obs(scenario_id, cutoff)
    ll = thermal_log_likelihood(t_ign, obs, CONFIG["burn_steps"])
    tau = tau_for_ess(ll, CONFIG["ess_fraction"]) if len(obs) else 0.0
    w = weights(ll, tau)
    s = ensemble_summary(t_ign, cutoff, CONFIG["burn_steps"], w)
    # per-run weighted mean ignition step of affected cells -> spread-direction diagnostics for the UI
    return {t: s[KEY[t]] for t in TARGETS}, {"seed": seed, "tau": tau, "effective_runs": float(1 / np.sum(w ** 2)),
                                             "thermal_obs_used": int(len(obs)), "wind_regimes": len({id(v[0]) for v in fields.values()})}


def _v1_forward_pr(ev: dict) -> dict:
    out = {}
    for t, v in ev["targets"].items():
        chosen = v["selection"]["chosen"]
        out[t] = {int(m["test_cutoff"]): m["pr_auc"] for m in v["folds"]["forward"][chosen]}
    return out


def _calibrate(raw: np.ndarray, y: np.ndarray) -> tuple[float, float, float]:
    a, b = platt(raw, y)
    return a, b, max_f1_threshold(y, apply_platt(raw, a, b))


def run() -> dict:
    t0 = time.time()
    for sub in ("predictions", "resources", "raw"):
        (V2_OUT / sub).mkdir(parents=True, exist_ok=True)
    terrain, _ = D.load_terrain()
    burnable = terrain["burnable"].to_numpy().astype(int)
    bmask = burnable == 1
    tmodel = joblib.load(D.ARTIFACT_DIR / "transition_model.joblib")
    truth = D.load_truth()

    raw, diag, stab = {}, {}, {}
    for cp in D.all_checkpoints():
        p, d = ensemble_probs(cp.scenario_id, cp.cutoff_step, tmodel, terrain)
        raw[(cp.scenario_id, cp.cutoff_step)], diag[f"{cp.scenario_id}_{cp.cutoff_step}"] = p, d
        np.savez_compressed(V2_OUT / "raw" / f"{cp.scenario_id}_cutoff_{cp.cutoff_step:02d}.npz", **p)
        if cp.scenario_id == "CAL01":
            stab[cp.cutoff_step], _ = ensemble_probs("CAL01", cp.cutoff_step, tmodel, terrain, CONFIG["stability_seed_base"])
        logger.info("%s %s tau=%.4f ess=%.0f", cp.scenario_id, cp.cutoff_step, d["tau"], d["effective_runs"])

    def y_of(c, t):
        tr = truth[truth["cutoff_step"] == c].assign(n=lambda x: x["cell_id"].str[1:].astype(int)).sort_values("n")
        return tr[t].to_numpy()

    ev1 = json.loads((V1_OUT / "evaluation.json").read_text())
    v1_pr = _v1_forward_pr(ev1)
    evaluation, fwd_cal = {}, {t: {} for t in TARGETS}
    for t in TARGETS:
        per_cp, stab_cp = {}, {}
        for c in (18, *FORWARD_TEST):
            y, p = y_of(c, t)[bmask], raw[("CAL01", c)][t][bmask]
            per_cp[c] = {"pr_auc": metrics(y, p, 0.5)["pr_auc"], "roc_auc": metrics(y, p, 0.5)["roc_auc"], "base_rate": float(y.mean())}
            stab_cp[c] = metrics(y, stab[c][t][bmask], 0.5)["pr_auc"]
        fwd = {}
        for c in FORWARD_TEST:  # calibration + threshold from earlier CAL01 checkpoints only
            prev = [k for k in (18, *FORWARD_TEST) if k < c]
            a, b, thr = _calibrate(np.concatenate([raw[("CAL01", k)][t][bmask] for k in prev]), np.concatenate([y_of(k, t)[bmask] for k in prev]))
            cal = apply_platt(raw[("CAL01", c)][t][bmask], a, b)
            fwd[c] = metrics(y_of(c, t)[bmask], cal, thr)
            full = np.zeros(len(burnable)); full[bmask] = cal
            fwd_cal[t][c] = (full, thr)
        pooled_y = np.concatenate([y_of(c, t)[bmask] for c in FORWARD_TEST])
        pooled_p = np.concatenate([fwd_cal[t][c][0][bmask] for c in FORWARD_TEST])
        deciles = pd.DataFrame({"p": pooled_p, "y": pooled_y}).groupby(pd.qcut(pooled_p, 10, duplicates="drop"), observed=True).agg(
            mean_predicted=("p", "mean"), observed=("y", "mean")).reset_index(drop=True).to_dict("records")
        evaluation[t] = {
            "per_checkpoint_pr_auc": {c: v["pr_auc"] for c, v in per_cp.items()},
            "per_checkpoint_roc_auc": {c: v["roc_auc"] for c, v in per_cp.items()},
            "base_rate": {c: v["base_rate"] for c, v in per_cp.items()},
            "forward_mean_pr_auc": float(np.mean([per_cp[c]["pr_auc"] for c in FORWARD_TEST])),
            "seed_stability_pr_auc": {c: stab_cp[c] for c in stab_cp},
            "seed_stability_max_abs_diff": float(max(abs(stab_cp[c] - per_cp[c]["pr_auc"]) for c in stab_cp)),
            "forward_calibrated_by_checkpoint": fwd,
            "forward_pooled_at_forward_thresholds": {k: float(np.mean([fwd[c][k] for c in FORWARD_TEST])) for k in ("precision", "recall", "f1", "brier")},
            "forward_calibration_deciles": deciles,
            "v1_forward_pr_auc": v1_pr[t], "v1_forward_mean_pr_auc": float(np.mean(list(v1_pr[t].values()))),
        }
    v1_mean = float(np.mean([evaluation[t]["v1_forward_mean_pr_auc"] for t in TARGETS]))
    v2_mean = float(np.mean([evaluation[t]["forward_mean_pr_auc"] for t in TARGETS]))
    d_aff = evaluation["affected_now"]["forward_mean_pr_auc"] - evaluation["affected_now"]["v1_forward_mean_pr_auc"]
    adopt = (v2_mean - v1_mean >= 0.02) and (d_aff >= -0.01)
    decision = {"rule": "Pre-registered: adopt v2 as the primary submission if the mean forward PR-AUC over the four targets "
                        "(CAL01 cutoffs 30/42/54/66) exceeds v1 by >= 0.02 and affected_now does not drop by more than 0.01.",
                "v1_mean": v1_mean, "v2_mean": v2_mean, "affected_now_delta": d_aff, "adopt_v2": bool(adopt),
                "caveat": "Both versions were selected/compared on the same CAL01 forward checkpoints; there is no untouched "
                          "labelled holdout. v2 hyper-parameters (D, ESS target) were selected on cutoff 18 only."}

    # Final calibration for blind scenarios: all five CAL01 checkpoints
    final_cal = {}
    for t in TARGETS:
        cs = (18, *FORWARD_TEST)
        a, b, thr = _calibrate(np.concatenate([raw[("CAL01", c)][t][bmask] for c in cs]), np.concatenate([y_of(c, t)[bmask] for c in cs]))
        final_cal[t] = {"a": a, "b": b, "threshold": thr}
    (V2_OUT / "calibration.json").write_text(json.dumps({"config": CONFIG, "calibration": final_cal}, indent=1))

    frames = {"CAL01": {}, "BLIND01": {}, "BLIND02": {}}
    fbase = pd.DataFrame({"cell_id": D.ALL_CELLS, "burnable": burnable})
    for (scen, c), p in raw.items():
        f = fbase.assign(scenario_id=scen, cutoff_step=c)
        if scen == "CAL01" and c in FORWARD_TEST:
            probs = {t: fwd_cal[t][c][0] for t in TARGETS}
            thr = {t: fwd_cal[t][c][1] for t in TARGETS}
            kind = "v2_physics_ensemble_cal01_forward_calibrated"
        elif scen == "CAL01":
            continue  # cutoff 18 has no earlier checkpoint for calibration (same convention as v1)
        else:
            probs = {t: apply_platt(p[t], final_cal[t]["a"], final_cal[t]["b"]) for t in TARGETS}
            thr = {t: final_cal[t]["threshold"] for t in TARGETS}
            kind = "v2_physics_ensemble_blind_prediction"
        frames[scen][c] = prediction_frame(f, probs, thr, kind)
    for scen, fr in frames.items():
        (V2_OUT / "predictions" / scen).mkdir(parents=True, exist_ok=True)
        for c, df in fr.items():
            df.to_csv(V2_OUT / "predictions" / scen / f"cutoff_{c:02d}.csv", index=False)
        pd.concat(fr.values())[["scenario_id", "cutoff_step", "cell_id", *TARGETS, "burnable"]].to_csv(
            V2_OUT / "predictions" / f"submission_{scen}.csv", index=False)
    write_resources()
    summary = {"generated_at_utc": datetime.utcnow().isoformat() + "Z", "pipeline_version": PIPELINE_VERSION,
               "runtime_seconds": round(time.time() - t0, 1), "config": CONFIG, "method": __doc__, "decision": decision,
               "targets": evaluation, "assimilation_diagnostics": diag,
               "plausibility_counts": {s: {int(c): {t: int(df[t].sum()) for t in TARGETS} for c, df in fr.items()} for s, fr in frames.items()}}
    (V2_OUT / "evaluation.json").write_text(json.dumps(_js(summary), indent=1))
    write_manifest()
    return {"decision": decision, "means": {t: (evaluation[t]["v1_forward_mean_pr_auc"], evaluation[t]["forward_mean_pr_auc"]) for t in TARGETS}}


def write_resources() -> None:
    from app.competition.blackout.resources import benchmark, plan_scenario
    units = D.load_resources()
    bench = {}
    for scen in ("CAL01", "BLIND01", "BLIND02"):
        fr = {int(p.stem.split("_")[1]): pd.read_csv(p) for p in sorted((V2_OUT / "predictions" / scen).glob("cutoff_*.csv"))}
        (V2_OUT / "resources" / f"{scen}.json").write_text(json.dumps(_js(plan_scenario(fr, units)), indent=1))
        bench[scen] = benchmark(fr, units, extended=True)
    (V2_OUT / "resources" / "benchmark.json").write_text(json.dumps(_js({
        "note": "Identical inputs for every policy (same v2 predictions, unit start cells, speed/capacity/cooldown). Metrics are "
                "predicted-risk coverage and logistics only. Burned area and time to containment are NOT measured.",
        "travel_penalty_note": "hungarian_penalty_<k>: optimal assignment maximising predicted risk covered minus k per km "
                               "travelled. k values are fixed points on a trade-off curve, not tuned on any outcome.",
        "results": bench}), indent=1))


def write_manifest() -> None:
    man = {p.relative_to(V2_OUT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
           for p in sorted(V2_OUT.rglob("*")) if p.is_file() and p.name != "manifest.json"}
    (V2_OUT / "manifest.json").write_text(json.dumps(man, indent=1))


def _js(o):
    if isinstance(o, dict):
        return {str(k): _js(v) for k, v in o.items() if not isinstance(v, np.ndarray)}
    if isinstance(o, (list, tuple)):
        return [_js(v) for v in o]
    if isinstance(o, (np.floating, np.integer)):
        return o.item()
    if isinstance(o, float) and np.isnan(o):
        return None
    return o


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    print(json.dumps(run(), indent=2, default=float))
    return 0


if __name__ == "__main__":
    sys.exit(main())
