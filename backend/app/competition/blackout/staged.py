"""Two-stage CAL01 modelling with forward-chaining (primary) and spatial-block (secondary) validation.

Stage 1: affected_now (the most transferable target) -> predicted affected map.
Stage 2: burning_now, new_affected_3, new_affected_6 use base features + 'fire front' features computed from the
stage-1 map with the historical-transition spread model and the checkpoint's wind field.

Leakage control for stacking: stage-1 values used as training features are always OUT-OF-FOLD; stage-1 values used
for evaluation rows come from a stage-1 model that never saw those rows (and, in forward chaining, never saw
that checkpoint or any later one).

Pre-registered selection: primary metric = mean forward-chaining PR-AUC over test checkpoints 30/42/54/66;
one-SE rule over (model x feature set) plus baselines; ties go to simpler models and to the transferable set.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.model_selection import GroupKFold

from app.competition.blackout import data as D
from app.competition.blackout.features import FRONT_COLUMNS, front_features, transferable_columns
from app.competition.blackout.modeling import (BASELINE_FEATURE, apply_platt, candidates, max_f1_threshold, metrics, platt,
                                               spatial_block)
from app.competition.blackout.spread import select_one_se

FORWARD_TEST = [30, 42, 54, 66]
STAGE2 = ["burning_now", "new_affected_3", "new_affected_6"]
PHYSICS_FRONT = {"burning_now": "fa_edge", "new_affected_3": "fa_sim3", "new_affected_6": "fa_sim6"}
MODEL_RANK = {"logistic_regression": 1, "hist_gradient_boosting": 2, "random_forest": 3}


class Cfg:
    def __init__(self, kind: str, feature_set: str | None = None, feature: str | None = None):
        self.kind, self.feature_set, self.feature = kind, feature_set, feature

    @property
    def name(self) -> str:
        return self.kind if self.feature else f"{self.kind}|{self.feature_set}"

    @property
    def complexity(self) -> float:
        if self.kind == "baseline":
            return 0.0
        if self.kind == "physics_front":
            return 0.5
        return MODEL_RANK[self.kind] + (0.0 if self.feature_set == "transferable" else 0.1)


def configs(target: str) -> list[Cfg]:
    out = [Cfg("baseline", feature=BASELINE_FEATURE[target])]
    if target in STAGE2:
        out.append(Cfg("physics_front", feature=PHYSICS_FRONT[target]))
    for m in MODEL_RANK:
        for fs in ("transferable", "full"):
            out.append(Cfg(m, fs))
    return out


def columns(cfg: Cfg, base_cols: list[str], target: str) -> list[str]:
    cols = transferable_columns(base_cols) if cfg.feature_set == "transferable" else list(base_cols)
    return cols + (FRONT_COLUMNS if target in STAGE2 else [])


def fit_predict(cfg: Cfg, tr: pd.DataFrame, te: pd.DataFrame, target: str, base_cols: list[str]):
    if cfg.feature:
        return np.nan_to_num(te[cfg.feature].to_numpy(dtype=float)), None
    cols = columns(cfg, base_cols, target)
    est = candidates()[cfg.kind]().fit(tr[cols].to_numpy(dtype=float), tr[target].to_numpy())
    return est.predict_proba(te[cols].to_numpy(dtype=float))[:, 1], est


def inner_threshold(cfg, df, target, base_cols) -> float:
    y, oof = df[target].to_numpy(), np.zeros(len(df))
    for a, b in GroupKFold(n_splits=3).split(df, y, spatial_block(df["cell_id"])):
        oof[b], _ = fit_predict(cfg, df.iloc[a], df.iloc[b], target, base_cols)
    return max_f1_threshold(y, oof)


# ---------------- stage-1 helpers ------------------------------------------------------------------------------------
def stage1_oof(df: pd.DataFrame, s1: Cfg, base_cols: list[str], k: int = 3) -> np.ndarray:
    out = np.zeros(len(df))
    for a, b in GroupKFold(n_splits=k).split(df, df["affected_now"], spatial_block(df["cell_id"])):
        out[b], _ = fit_predict(s1, df.iloc[a], df.iloc[b], "affected_now", base_cols)
    return out


def add_front(df: pd.DataFrame, p_aff: np.ndarray, Ps: dict, burnable_grid: np.ndarray) -> pd.DataFrame:
    """Attach front features to rows of df, computing them per checkpoint grid from p_aff (aligned to df rows)."""
    df = df.copy()
    parts = []
    for (scen, c), g in df.groupby(["scenario_id", "cutoff_step"], sort=False):
        A = np.zeros(D.GRID * D.GRID)
        idx = g["cell_id"].str[1:].astype(int).to_numpy()
        A[idx] = p_aff[g.index.to_numpy() if False else df.index.get_indexer(g.index)]
        ff = front_features(A, Ps[(scen, int(c))], burnable_grid)
        sub = ff.iloc[idx].set_index(g.index)
        parts.append(sub)
    front = pd.concat(parts).loc[df.index]
    for col in FRONT_COLUMNS:
        df[col] = front[col].to_numpy()
    return df


# ---------------- evaluation -----------------------------------------------------------------------------------------
def evaluate(calb: pd.DataFrame, base_cols: list[str], target: str, Ps: dict, burnable_grid: np.ndarray, s1: Cfg | None) -> dict:
    cfgs = configs(target)
    res = {"forward": {c.name: [] for c in cfgs}, "spatial": {c.name: [] for c in cfgs}}
    fwd_oof = {c.name: np.full(len(calb), np.nan) for c in cfgs}
    sp_oof = {c.name: np.full(len(calb), np.nan) for c in cfgs}

    def prepare(tr: pd.DataFrame, te: pd.DataFrame):
        if target not in STAGE2:
            return tr, te
        p_tr = stage1_oof(tr, s1, base_cols)
        p_te, _ = fit_predict(s1, tr, te, "affected_now", base_cols)
        both = pd.concat([tr, te])
        p_both = np.concatenate([p_tr, p_te])
        both = add_front(both, p_both, Ps, burnable_grid)
        return both.loc[tr.index], both.loc[te.index]

    for c in FORWARD_TEST:
        tr, te = calb[calb["cutoff_step"] < c], calb[calb["cutoff_step"] == c]
        tr, te = prepare(tr, te)
        for cfg in cfgs:
            p, _ = fit_predict(cfg, tr, te, target, base_cols)
            fwd_oof[cfg.name][calb.index.get_indexer(te.index)] = p
            res["forward"][cfg.name].append({"test_cutoff": c, **metrics(te[target].to_numpy(), p, inner_threshold(cfg, tr, target, base_cols))})
    blocks = spatial_block(calb["cell_id"])
    for a, b in GroupKFold(n_splits=4).split(calb, calb[target], blocks):
        tr, te = prepare(calb.iloc[a], calb.iloc[b])
        for cfg in cfgs:
            p, _ = fit_predict(cfg, tr, te, target, base_cols)
            sp_oof[cfg.name][b] = p
            res["spatial"][cfg.name].append(metrics(te[target].to_numpy(), p, inner_threshold(cfg, tr, target, base_cols)))
    fold_pr = {n: [m["pr_auc"] for m in v] for n, v in res["forward"].items()}
    sel = select_one_se(fold_pr, {c.name: c.complexity for c in cfgs})
    summary = {}
    for scheme in ("forward", "spatial"):
        summary[scheme] = {n: {k: float(np.mean([m[k] for m in v if m[k] is not None])) for k in ("pr_auc", "roc_auc", "precision", "recall", "f1", "base_rate")}
                           for n, v in res[scheme].items()}
    chosen = next(c for c in cfgs if c.name == sel["chosen"])
    return {"selection": sel, "chosen_cfg": chosen, "summary": summary, "folds": res, "forward_oof": fwd_oof[chosen.name],
            "spatial_oof": sp_oof[chosen.name]}


class FinalModel:
    def __init__(self, target, cfg: Cfg, est, cols, a, b, threshold):
        self.target, self.cfg, self.est, self.cols, self.a, self.b, self.threshold = target, cfg, est, cols, a, b, threshold

    def raw(self, df: pd.DataFrame) -> np.ndarray:
        if self.cfg.feature:
            return np.clip(np.nan_to_num(df[self.cfg.feature].to_numpy(dtype=float)), 1e-6, 1 - 1e-6)
        return self.est.predict_proba(df[self.cols].to_numpy(dtype=float))[:, 1]

    def predict_proba(self, df: pd.DataFrame) -> np.ndarray:
        return apply_platt(self.raw(df), self.a, self.b)


def fit_final(calb: pd.DataFrame, base_cols: list[str], target: str, ev: dict, calibration_source: str = "forward") -> tuple[FinalModel, dict]:
    """calibration_source: 'forward' (cutoffs 30-66 only) or 'spatial' (all 5 checkpoints, incl. 18)."""
    cfg = ev["chosen_cfg"]
    src = ev["forward_oof"] if calibration_source == "forward" else ev["spatial_oof"]
    mask = ~np.isnan(src)
    y_f = calb[target].to_numpy()[mask]
    raw = np.clip(src[mask], 1e-6, 1 - 1e-6)
    a, b = platt(raw, y_f)
    cal = apply_platt(raw, a, b)
    thr = max_f1_threshold(y_f, cal)
    if cfg.feature:
        est, cols = None, [cfg.feature]
    else:
        cols = columns(cfg, base_cols, target)
        est = candidates()[cfg.kind]().fit(calb[cols].to_numpy(dtype=float), calb[target].to_numpy())
    dec = pd.qcut(cal, 10, duplicates="drop")
    calib = pd.DataFrame({"p": cal, "y": y_f}).groupby(dec, observed=True).agg(mean_predicted=("p", "mean"), observed=("y", "mean"))
    by_cp = {}
    cps = calb["cutoff_step"].to_numpy()[mask]
    for c in sorted(set(cps.tolist())):
        m = cps == c
        by_cp[int(c)] = metrics(y_f[m], cal[m], thr)
    # Always also report forward-chaining (primary) metrics with the final calibration/threshold
    fm = ~np.isnan(ev["forward_oof"])
    fwd_cal = apply_platt(np.clip(ev["forward_oof"][fm], 1e-6, 1 - 1e-6), a, b)
    y_fw, c_fw = calb[target].to_numpy()[fm], calb["cutoff_step"].to_numpy()[fm]
    return FinalModel(target, cfg, est, cols, a, b, thr), {
        "chosen": cfg.name, "platt": {"a": a, "b": b}, "threshold": thr, "calibration_source": calibration_source,
        "calibration_source_metrics": metrics(y_f, cal, thr), "calibration_source_by_checkpoint": by_cp,
        "forward_oof_calibrated_metrics": metrics(y_fw, fwd_cal, thr),
        "forward_oof_by_checkpoint": {int(c): metrics(y_fw[c_fw == c], fwd_cal[c_fw == c], thr) for c in FORWARD_TEST},
        "forward_oof_calibration_deciles": calib.reset_index(drop=True).to_dict("records"),
    }
