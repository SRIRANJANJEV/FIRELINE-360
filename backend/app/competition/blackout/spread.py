"""Next-step ignition (historical transitions) and expected-state spread simulation.

The transition model is trained on core_reference/historical_transitions.csv (120 independent scenarios),
validated with GroupKFold by scenario_id. It is then applied on the competition grid:
for target cell i and burning neighbour j, p_ij = P(ignite next step | fuel_i, moisture_i, slope j->i,
wind toward i at j, distance). Conventions were checked empirically: ignition rises with uphill slope
(target higher) and with wind blowing toward the target.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from app.competition.blackout.data import CELL_M, GRID

TRANSITION_FEATURES = ["fuel_density", "moisture", "moisture_missing", "slope_deg", "wind_toward_target_ms", "distance_m"]
NEIGHBOURS = [(dr, dc) for dr in (-1, 0, 1) for dc in (-1, 0, 1) if (dr, dc) != (0, 0)]
COMPLEXITY = {"baseline_rate": 0, "logistic_regression": 1, "hist_gradient_boosting": 2, "random_forest": 3}


def transition_candidates() -> dict:
    # No class weighting: probabilities are used directly in the spread simulation, so they must stay calibrated.
    return {
        "logistic_regression": lambda: Pipeline([("s", StandardScaler()), ("m", LogisticRegression(max_iter=2000))]),
        "random_forest": lambda: RandomForestClassifier(n_estimators=300, min_samples_leaf=20, n_jobs=-1, random_state=7),
        "hist_gradient_boosting": lambda: HistGradientBoostingClassifier(learning_rate=0.05, max_iter=300, max_leaf_nodes=15,
                                                                         min_samples_leaf=40, random_state=7),
    }


def select_one_se(fold_scores: dict[str, list[float]], complexity: dict[str, int]) -> dict:
    """Best mean score; among models within one paired SE of it, choose the least complex."""
    means = {n: float(np.mean(v)) for n, v in fold_scores.items()}
    best = max(means, key=means.get)
    b = np.asarray(fold_scores[best])
    eq = []
    for n, v in fold_scores.items():
        d = b - np.asarray(v)
        se = float(np.std(d, ddof=1) / np.sqrt(len(d))) if len(d) > 1 else 0.0
        if n == best or float(np.mean(d)) <= se:
            eq.append(n)
    chosen = min(eq, key=lambda n: (complexity[n], -means[n]))
    return {"best_by_mean": best, "equivalent_within_1se": sorted(eq), "chosen": chosen, "means": means}


def train_transition_model(h: pd.DataFrame, n_splits: int = 5) -> tuple[object, dict]:
    X, y, g = h[TRANSITION_FEATURES].to_numpy(), h["ignited_next_step"].to_numpy(), h["scenario_id"].to_numpy()
    folds = list(GroupKFold(n_splits=n_splits).split(X, y, g))
    scores: dict[str, list[float]] = {"baseline_rate": []}
    detail: dict[str, dict] = {"baseline_rate": {"pr_auc": [], "roc_auc": [], "brier": []}}
    for n in transition_candidates():
        scores[n] = []
        detail[n] = {"pr_auc": [], "roc_auc": [], "brier": []}
    for tr, te in folds:
        rate = np.full(len(te), y[tr].mean())
        for n, p in [("baseline_rate", rate)] + [(n, make().fit(X[tr], y[tr]).predict_proba(X[te])[:, 1]) for n, make in transition_candidates().items()]:
            ap = float(average_precision_score(y[te], p))
            scores[n].append(ap)
            detail[n]["pr_auc"].append(ap)
            detail[n]["roc_auc"].append(float(roc_auc_score(y[te], p)) if len(set(y[te])) > 1 and n != "baseline_rate" else 0.5)
            detail[n]["brier"].append(float(brier_score_loss(y[te], p)))
    sel = select_one_se(scores, COMPLEXITY)
    chosen = sel["chosen"]
    summary = {n: {k: float(np.mean(v)) for k, v in d.items()} for n, d in detail.items()}
    report = {
        "validation": f"GroupKFold({n_splits}) by historical scenario_id ({len(set(g))} scenarios, {len(y)} rows, positive rate {y.mean():.4f})",
        "per_model_mean": summary, "selection": sel, "features": TRANSITION_FEATURES,
    }
    if chosen == "baseline_rate":
        raise RuntimeError("Transition model does not beat the constant-rate baseline; spread features not justified")
    model = transition_candidates()[chosen]().fit(X, y)
    return model, report


def neighbour_ignition_matrix(model, terrain: pd.DataFrame, wind_u: np.ndarray, wind_v: np.ndarray) -> np.ndarray:
    """P[i, k] = P(cell i ignites next step | its k-th neighbour burns). Shape (GRID*GRID, 8). 0 off-grid."""
    elev = terrain["elevation_m"].to_numpy().reshape(GRID, GRID)
    fuel = terrain["fuel_density"].to_numpy().reshape(GRID, GRID)
    moist = terrain["fuel_moisture"].to_numpy().reshape(GRID, GRID)
    moist_miss = terrain["fuel_moisture_missing"].to_numpy().reshape(GRID, GRID)
    U, V = wind_u.reshape(GRID, GRID), wind_v.reshape(GRID, GRID)
    rows, cols = np.mgrid[0:GRID, 0:GRID]
    feats, valid = [], []
    for dr, dc in NEIGHBOURS:
        sr, sc = rows + dr, cols + dc  # source (burning) neighbour position
        ok = (sr >= 0) & (sr < GRID) & (sc >= 0) & (sc < GRID)
        srs, scs = np.clip(sr, 0, GRID - 1), np.clip(sc, 0, GRID - 1)
        dist = CELL_M * np.hypot(dr, dc)
        slope = np.degrees(np.arctan((elev - elev[srs, scs]) / dist))  # target minus source: uphill positive
        ux, uy = -dc / np.hypot(dr, dc), -dr / np.hypot(dr, dc)  # unit vector source -> target (x=col, y=row)
        toward = U[srs, scs] * ux + V[srs, scs] * uy
        f = np.stack([fuel, moist, moist_miss, np.clip(slope, -30, 30), np.clip(toward, -12, 12), np.full_like(fuel, dist)], axis=-1)
        feats.append(f.reshape(-1, len(TRANSITION_FEATURES)))
        valid.append(ok.ravel())
    X = np.concatenate(feats)
    p = model.predict_proba(X)[:, 1].reshape(len(NEIGHBOURS), -1).T
    return p * np.stack(valid, axis=1)


def _neighbour_values(field: np.ndarray) -> np.ndarray:
    g = field.reshape(GRID, GRID)
    padded = np.pad(g, 1)
    return np.stack([padded[1 + dr:1 + dr + GRID, 1 + dc:1 + dc + GRID].ravel() for dr, dc in NEIGHBOURS], axis=1)


def spread_step(burning: np.ndarray, P: np.ndarray, burnable: np.ndarray) -> np.ndarray:
    """P(cell ignites next step) given independent neighbour burning probabilities."""
    nb = _neighbour_values(burning)
    return (1.0 - np.prod(1.0 - P * nb, axis=1)) * burnable


def simulate(seed_burning: np.ndarray, seed_affected: np.ndarray, P: np.ndarray, burnable: np.ndarray, steps: int) -> dict[str, np.ndarray]:
    """Expected-state (mean-field) propagation. Cells stay burning (burn-out not modelled), so this is an
    upper-bound style spread pressure, used as a feature, not as a final prediction."""
    b = seed_burning.astype(float).copy()
    a = np.maximum(seed_affected.astype(float), b)
    out = {}
    for k in range(1, steps + 1):
        ign = spread_step(b, P, burnable)
        new = (1 - a) * ign
        a = a + new
        b = np.maximum(b, new)
        if k in (1, 3, 6):
            out[f"sim_new_{k}"] = a - np.maximum(seed_affected, seed_burning)
    return out


# ---------------- iterative propagation from the ignition point -------------------------------------------------------
def wind_field_by_step(scenario_id: str, cutoff: int, terrain: pd.DataFrame) -> dict[int, tuple[np.ndarray, np.ndarray]]:
    """For each step 0..cutoff: cell wind vectors from the latest station observation with event_step <= step,
    using ONLY packets with available_step <= cutoff. Stations with no observation yet use the reference medians
    (speed) and the scenario's earliest available direction."""
    from app.competition.blackout import data as D

    wp, _ = D.load_weather_packets()
    w = D.available(wp, scenario_id, cutoff).dropna(subset=["wind_ms", "wind_from"]).sort_values("event_step")
    ref = D.load_reference_weather().groupby("station_id").agg(x_m=("x_m", "first"), y_m=("y_m", "first"), wind_ms=("wind_ms", "median"))
    st = ref.index.to_numpy()
    sx, sy = ref["x_m"].to_numpy(), ref["y_m"].to_numpy()
    cx, cy = terrain["x_m"].to_numpy()[:, None] + 50, terrain["y_m"].to_numpy()[:, None] + 50
    W = 1.0 / (np.hypot(cx - sx[None, :], cy - sy[None, :]) + 1.0) ** 2
    W = W / W.sum(axis=1, keepdims=True)
    default_dir = float(w["wind_from"].iloc[0]) if len(w) else 0.0
    fields, cache = {}, {}
    for s in range(cutoff + 1):
        known = w[w["event_step"] <= s]
        last = known.groupby("station_id").tail(1).set_index("station_id")
        key = tuple(last["packet_id"]) if len(last) else ()
        if key not in cache:
            spd = pd.Series(ref["wind_ms"].to_numpy(), index=st)
            dirn = pd.Series(default_dir, index=st)
            spd.update(last["wind_ms"])
            dirn.update(last["wind_from"])
            u_s, v_s = D.wind_vectors(spd.to_numpy(), dirn.to_numpy())
            cache[key] = (W @ u_s, W @ v_s)
        fields[s] = cache[key]
    return fields


def propagate_from_ignition(scenario_id: str, cutoff: int, model, terrain: pd.DataFrame, burn_steps: int,
                            extra_steps: int = 6) -> dict[str, np.ndarray]:
    """Mean-field iterative spread on the 64x64 grid, one iteration per 10-min step, from the step-0 ignition cell.
    Steps 1..cutoff use the time-varying wind observed by the cutoff; steps after the cutoff persist the last wind
    (no future observations). A cell burns for `burn_steps` steps after ignition, then stops spreading."""
    from app.competition.blackout import data as D

    burnable = terrain["burnable"].to_numpy().astype(float)
    ign = D.load_scenarios().set_index("scenario_id").loc[scenario_id, "initial_ignition_cell"]
    a = np.zeros(D.GRID * D.GRID)
    a[int(ign[1:])] = 1.0
    new_hist = [a.copy()]
    fields = wind_field_by_step(scenario_id, cutoff, terrain)
    Pcache: dict[int, np.ndarray] = {}
    out = {}
    for s in range(1, cutoff + extra_steps + 1):
        u, v = fields[min(s - 1, cutoff)]  # spread during step s uses wind known at the start of the step
        key = id(u)
        if key not in Pcache:
            Pcache[key] = neighbour_ignition_matrix(model, terrain, u, v)
        burning = np.clip(np.sum(new_hist[-burn_steps:], axis=0), 0, 1)
        new = (1 - a) * spread_step(burning, Pcache[key], burnable)
        a = a + new
        new_hist.append(new)
        if s == cutoff:
            out["phys_affected"] = a.copy()
            out["phys_burning"] = np.clip(np.sum(new_hist[-burn_steps:], axis=0), 0, 1)
        if s == cutoff + 3:
            out["phys_new3"] = a - out["phys_affected"]
        if s == cutoff + 6:
            out["phys_new6"] = a - out["phys_affected"]
    out["n_wind_regimes"] = len(Pcache)
    return out


# ---------------- stochastic ensemble propagation (v2 experiment; additive, does not change the deployed path) ---------
def _nb_stack(x: np.ndarray) -> np.ndarray:
    """x: (R, GRID*GRID) -> (R, GRID*GRID, 8) neighbour values in NEIGHBOURS order (0 off-grid)."""
    R = x.shape[0]
    g = np.pad(x.reshape(R, GRID, GRID), ((0, 0), (1, 1), (1, 1)))
    return np.stack([g[:, 1 + dr:1 + dr + GRID, 1 + dc:1 + dc + GRID].reshape(R, -1) for dr, dc in NEIGHBOURS], axis=2)


def ensemble_ignition_times(scenario_id: str, cutoff: int, model, terrain: pd.DataFrame, burn_steps: int, runs: int = 200,
                            extra_steps: int = 6, seed: int = 0, wind_fields: dict | None = None,
                            treatments: list[tuple[np.ndarray, int]] | None = None, effectiveness: float = 0.0) -> np.ndarray:
    """Monte-Carlo cellular automaton with the same transition probabilities, wind history and burn duration as
    propagate_from_ignition. Each run keeps binary states, so burn-out is exact per run and fractional 'partly
    burning' cells (the mean-field approximation) cannot push fire ahead of the front. Uses only wind observed by the
    cutoff; after the cutoff the last wind persists. Returns ignition step per (run, cell); negative = never ignited.

    treatments (what-if only): list of (cell indices, first step); from that step the cells' ignition probability is
    multiplied by (1 - effectiveness). The effectiveness is an ASSUMPTION supplied by the caller; nothing in the data
    measures it. The random draws are identical with and without treatment (common random numbers)."""
    from app.competition.blackout import data as D

    rng = np.random.default_rng(seed)
    burnable = terrain["burnable"].to_numpy().astype(bool)
    ign = int(D.load_scenarios().set_index("scenario_id").loc[scenario_id, "initial_ignition_cell"][1:])
    t_ign = np.full((runs, GRID * GRID), -10_000, dtype=np.int32)
    t_ign[:, ign] = 0
    fields = wind_fields if wind_fields is not None else wind_field_by_step(scenario_id, cutoff, terrain)
    Pcache: dict[int, np.ndarray] = {}
    for s in range(1, cutoff + extra_steps + 1):
        u, v = fields[min(s - 1, cutoff)]
        if id(u) not in Pcache:
            Pcache[id(u)] = neighbour_ignition_matrix(model, terrain, u, v)
        age = (s - 1) - t_ign
        burning = ((age >= 0) & (age < burn_steps)).astype(np.float32)
        p = 1.0 - np.prod(1.0 - Pcache[id(u)][None, :, :] * _nb_stack(burning), axis=2)
        if treatments and effectiveness:
            damp = np.ones(GRID * GRID)
            for cells, first in treatments:
                if s >= first:
                    damp[cells] = 1.0 - effectiveness
            p = p * damp[None, :]
        new = (t_ign < 0) & burnable[None, :] & (rng.random(p.shape) < p)
        t_ign[new] = s
    return t_ign


def ensemble_summary(t_ign: np.ndarray, cutoff: int, burn_steps: int, weights: np.ndarray | None = None) -> dict[str, np.ndarray]:
    """Weighted fraction of runs in each target state (weights default to uniform)."""
    w = np.full(t_ign.shape[0], 1.0 / t_ign.shape[0]) if weights is None else weights / weights.sum()
    ignited = lambda s: (t_ign >= 0) & (t_ign <= s)
    a = ignited(cutoff)
    age = cutoff - t_ign
    return {"ens_affected": w @ a, "ens_burning": w @ ((age >= 0) & (age < burn_steps)),
            "ens_new3": w @ (ignited(cutoff + 3) & ~a), "ens_new6": w @ (ignited(cutoff + 6) & ~a)}


def thermal_log_likelihood(t_ign: np.ndarray, obs: pd.DataFrame, burn_steps: int) -> np.ndarray:
    """Per-run log-likelihood of available thermal observations (cell index `n`, `event_step`, `thermal_frac`,
    `quality_hint`). A run predicts 'burning' at (cell, event_step) or not; the reading f in [0,1] is treated as soft
    evidence: log f if burning else log(1-f), weighted by the packet's quality hint. Observations must already be
    filtered by data.available()."""
    if obs.empty:
        return np.zeros(t_ign.shape[0])
    n, e = obs["n"].to_numpy(), obs["event_step"].to_numpy()
    f = np.clip(obs["thermal_frac"].to_numpy(), 0.02, 0.98)
    q = obs["quality_hint"].to_numpy()
    age = e[None, :] - t_ign[:, n]
    b = (age >= 0) & (age < burn_steps)
    return (np.where(b, np.log(f), np.log(1 - f)) * q).sum(axis=1)


def propagate_ensemble(scenario_id: str, cutoff: int, model, terrain: pd.DataFrame, burn_steps: int, runs: int = 200,
                       extra_steps: int = 6, seed: int = 0, wind_fields: dict | None = None) -> dict[str, np.ndarray]:
    """Unweighted ensemble probabilities (see ensemble_ignition_times)."""
    t = ensemble_ignition_times(scenario_id, cutoff, model, terrain, burn_steps, runs, extra_steps, seed, wind_fields)
    return {**ensemble_summary(t, cutoff, burn_steps), "runs": runs}
