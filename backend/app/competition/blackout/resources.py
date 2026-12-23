"""Response-unit allocation (decision support only).

Greedy, constraint-respecting assignment of the six units in resources.csv to predicted at-risk cells.
Constraints used: start location, speed (m/min, straight-line travel), capacity (cells per deployment),
cooldown (min) after a deployment, one deployment per unit at a time, and arrival within the forecast horizon.

What it does NOT do: it has no model of suppression effectiveness, so it never claims containment or
reduced spread. `predicted_risk_covered` is the sum of predicted probabilities of the assigned cells.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from app.competition.blackout.data import CELL_M, GRID, STEP_MIN, cell_to_rc, rc_to_cell


def _xy(cell: str) -> tuple[float, float]:
    r, c = cell_to_rc(cell)
    return c * CELL_M + CELL_M / 2, r * CELL_M + CELL_M / 2


def plan_scenario(checkpoint_preds: dict[int, pd.DataFrame], units: pd.DataFrame, horizon_steps: int = 6, min_prob: float = 0.2) -> dict:
    """checkpoint_preds: cutoff -> DataFrame[cell_id, p_new_affected_3, p_new_affected_6, affected_now(pred), burnable]."""
    state = {u.unit_id: {"cell": u.start_cell, "available_min": 0.0} for u in units.itertuples()}
    plans = {}
    for cutoff in sorted(checkpoint_preds):
        df = checkpoint_preds[cutoff]
        now_min = cutoff * STEP_MIN
        cand = df[(df["burnable"] == 1) & (df["affected_now"] == 0)].copy()
        cand["score"] = np.maximum(cand["p_new_affected_3"], cand["p_new_affected_6"])
        cand = cand[cand["score"] >= min_prob].sort_values("score", ascending=False)
        xy = np.array([_xy(c) for c in cand["cell_id"]]) if len(cand) else np.zeros((0, 2))
        taken: set[str] = set()
        assignments = []
        # fastest units choose first (they can reach more targets in time)
        for u in units.sort_values("speed_m_per_min", ascending=False).itertuples():
            st = state[u.unit_id]
            if st["available_min"] > now_min:
                assignments.append({"unit_id": u.unit_id, "status": "cooldown", "available_at_min": st["available_min"]})
                continue
            ux, uy = _xy(st["cell"])
            travel = np.hypot(xy[:, 0] - ux, xy[:, 1] - uy) / u.speed_m_per_min if len(xy) else np.array([])
            free = np.array([c not in taken for c in cand["cell_id"]], dtype=bool) if len(cand) else np.array([], dtype=bool)
            # must arrive before the target's predicted window: 3-step cells within 3 steps, others within horizon
            limit = np.where(cand["p_new_affected_3"].to_numpy() >= min_prob, 3, horizon_steps) * STEP_MIN if len(cand) else np.array([])
            ok = free & (travel <= limit)
            if not ok.any():
                assignments.append({"unit_id": u.unit_id, "status": "no_reachable_target", "location": st["cell"]})
                continue
            idx = np.flatnonzero(ok)
            anchor = idx[0]  # highest-score reachable cell
            d_anchor = np.hypot(xy[idx, 0] - xy[anchor, 0], xy[idx, 1] - xy[anchor, 1])
            chosen = idx[np.argsort(d_anchor, kind="stable")[: int(u.capacity_cells)]]
            cells = cand["cell_id"].to_numpy()[chosen].tolist()
            taken.update(cells)
            arrive = float(travel[anchor])
            st["cell"] = cells[0]
            st["available_min"] = now_min + arrive + float(u.cooldown_min)
            assignments.append({
                "unit_id": u.unit_id, "status": "assigned", "target_cells": cells, "anchor_cell": cells[0],
                "travel_min": round(arrive, 1), "arrival_minute": round(now_min + arrive, 1),
                "available_again_minute": round(st["available_min"], 1),
                "predicted_risk_covered": round(float(cand["score"].to_numpy()[chosen].sum()), 3),
            })
        plans[int(cutoff)] = {"cutoff_minute": now_min, "candidate_cells": int(len(cand)), "min_probability": min_prob,
                              "assignments": assignments}
    return {
        "method": "Greedy: fastest available unit takes the highest-probability reachable at-risk cell, then the nearest reachable "
                  "at-risk cells up to capacity. Straight-line travel at unit speed; arrival must precede the forecast window; "
                  "cooldown starts on arrival; unit relocates to its anchor cell.",
        "disclaimer": "Decision support only. Suppression effectiveness is not modelled; no containment is implied or guaranteed.",
        "plans": plans,
    }


# ---------------- benchmark: identical inputs, different assignment policies ----------------------------------------
HIGH_RISK = 0.5


def _clusters(cand: pd.DataFrame, xy: np.ndarray, travel: np.ndarray, ok: np.ndarray, capacity: int, anchors: np.ndarray):
    for anchor in anchors:
        idx = np.flatnonzero(ok)
        d = np.hypot(xy[idx, 0] - xy[anchor, 0], xy[idx, 1] - xy[anchor, 1])
        yield anchor, idx[np.argsort(d, kind="stable")[:capacity]]


def run_policy(checkpoint_preds: dict[int, pd.DataFrame], units: pd.DataFrame, policy: str, horizon_steps: int = 6,
               min_prob: float = 0.2, travel_penalty_per_km: float = 0.0, record: bool = False) -> dict:
    """Policies (identical inputs, constraints and state carry-over between checkpoints):
    'nearest' (baseline: each unit takes the at-risk cells nearest to it, fastest unit first),
    'greedy_current' (fastest unit first takes the highest-risk reachable cell + nearest neighbours),
    'global_marginal' (repeatedly assign the (unit, cluster) pair with the largest predicted risk covered),
    'hungarian' (optimal simultaneous unit-to-cluster assignment by scipy linear_sum_assignment on predicted risk
    covered minus travel_penalty_per_km * travel km; overlapping clusters are repaired by re-solving for the losers).
    Every policy re-plans at each checkpoint from the units' current positions and cooldowns (reassignment)."""
    from scipy.optimize import linear_sum_assignment

    state = {u.unit_id: {"cell": u.start_cell, "available_min": 0.0} for u in units.itertuples()}
    spec = units.set_index("unit_id")
    totals = {"risk_covered": 0.0, "high_risk_cells": 0, "high_risk_covered": 0, "travel_m": 0.0, "assigned_cells": 0,
              "capacity_offered": 0, "deployments": 0, "arrival_min_sum": 0.0, "conflicts_resolved": 0, "log": []}
    for cutoff in sorted(checkpoint_preds):
        df = checkpoint_preds[cutoff]
        now = cutoff * STEP_MIN
        cand = df[(df["burnable"] == 1) & (df["affected_now"] == 0)].copy()
        cand["score"] = np.maximum(cand["p_new_affected_3"], cand["p_new_affected_6"])
        cand = cand[cand["score"] >= min_prob].sort_values("score", ascending=False).reset_index(drop=True)
        totals["high_risk_cells"] += int((cand["score"] >= HIGH_RISK).sum())
        xy = np.array([_xy(c) for c in cand["cell_id"]]) if len(cand) else np.zeros((0, 2))
        limit = np.where(cand["p_new_affected_3"].to_numpy() >= min_prob, 3, horizon_steps) * STEP_MIN
        free = np.ones(len(cand), dtype=bool)
        avail = [u for u in spec.index if state[u]["available_min"] <= now]
        totals["capacity_offered"] += int(spec.loc[avail, "capacity_cells"].sum()) if avail else 0
        todo = sorted(avail, key=lambda u: -spec.loc[u, "speed_m_per_min"])

        def option(u, anchors, penalty=0.0):
            ux, uy = _xy(state[u]["cell"])
            dist = np.hypot(xy[:, 0] - ux, xy[:, 1] - uy) if len(xy) else np.array([])
            travel = dist / spec.loc[u, "speed_m_per_min"] if len(xy) else dist
            ok = free & (travel <= limit) if len(xy) else free
            if not ok.any():
                return None
            best = None
            for anchor, cells in _clusters(cand, xy, travel, ok, int(spec.loc[u, "capacity_cells"]), anchors(ok, dist)):
                gain = float(cand["score"].to_numpy()[cells].sum())
                value = gain - penalty * float(dist[anchor]) / 1000
                if best is None or value > best[5]:
                    best = (gain, anchor, cells, float(dist[anchor]), float(travel[anchor]), value)
            return best

        commit = lambda u, o: _commit(u, o[2], o[1], o[3], o[4], cand, free, state, spec, now, totals)
        if policy == "global_marginal":
            while todo:
                opts = [(u, option(u, lambda ok, d: np.flatnonzero(ok)[:30])) for u in todo]
                opts = [(u, o) for u, o in opts if o]
                if not opts:
                    break
                u, o = max(opts, key=lambda x: x[1][0])
                commit(u, o)
                todo.remove(u)
        elif policy == "hungarian":
            def anchors(ok, d):
                idx = np.flatnonzero(ok)
                return list(dict.fromkeys([*idx[:40].tolist(), int(idx[np.argmin(d[ok])])]))
            while todo:
                # value matrix: unit x anchor (the anchor set is the union over units, so columns are shared)
                opts = {u: {} for u in todo}
                for u in todo:
                    ux, uy = _xy(state[u]["cell"])
                    dist = np.hypot(xy[:, 0] - ux, xy[:, 1] - uy) if len(xy) else np.array([])
                    travel = dist / spec.loc[u, "speed_m_per_min"] if len(xy) else dist
                    ok = free & (travel <= limit) if len(xy) else free
                    if not ok.any():
                        continue
                    for anchor, cells in _clusters(cand, xy, travel, ok, int(spec.loc[u, "capacity_cells"]), anchors(ok, dist)):
                        gain = float(cand["score"].to_numpy()[cells].sum())
                        opts[u][int(anchor)] = (gain, int(anchor), cells, float(dist[anchor]), float(travel[anchor]),
                                                gain - travel_penalty_per_km * float(dist[anchor]) / 1000)
                us = [u for u in todo if opts[u]]
                if not us:
                    break
                cols = sorted({a for u in us for a in opts[u]})
                V = np.full((len(us), len(cols)), -1e9)
                for i, u in enumerate(us):
                    for j, a in enumerate(cols):
                        if a in opts[u]:
                            V[i, j] = opts[u][a][5]
                ri, ci = linear_sum_assignment(-V)
                props = sorted([(V[i, j], us[i], opts[us[i]][cols[j]]) for i, j in zip(ri, ci) if V[i, j] > -1e8], key=lambda x: -x[0])
                accepted = 0
                for val, u, o in props:
                    if val <= 0 and travel_penalty_per_km > 0:
                        continue  # not worth the travel under this penalty
                    if not free[o[2]].all():
                        totals["conflicts_resolved"] += 1  # overlaps an accepted cluster -> re-solve next round
                        continue
                    commit(u, o)
                    todo.remove(u)
                    accepted += 1
                if not accepted:
                    break
        else:
            for u in todo:
                if policy == "nearest":
                    o = option(u, lambda ok, d: [np.flatnonzero(ok)[np.argmin(d[ok])]])
                else:  # greedy_current
                    o = option(u, lambda ok, d: [np.flatnonzero(ok)[0]])
                if o:
                    commit(u, o)
    t = totals
    out = {
        "policy": policy if not travel_penalty_per_km else f"{policy}_penalty_{travel_penalty_per_km:g}",
        "predicted_risk_covered": round(t["risk_covered"], 2),
        "high_risk_cells_total": t["high_risk_cells"],
        "high_risk_cells_uncovered": t["high_risk_cells"] - t["high_risk_covered"],
        "total_travel_km": round(t["travel_m"] / 1000, 2),
        "utilisation": round(t["assigned_cells"] / t["capacity_offered"], 3) if t["capacity_offered"] else None,
        "deployments": t["deployments"],
        "mean_arrival_min": round(t["arrival_min_sum"] / t["deployments"], 1) if t["deployments"] else None,
        "assignment_conflicts_in_final_plan": _final_conflicts(t["log"]),
        "conflicts_resolved_during_planning": t["conflicts_resolved"],
        "burned_area_and_containment": "NOT MEASURED - no data supports a model of unit effectiveness",
    }
    if record:
        out["log"] = t["log"]
    return out


def _final_conflicts(log: list) -> int:
    seen: dict = {}
    n = 0
    for e in log:
        for c in e["cells"]:
            k = (e["cutoff"], c)
            n += k in seen
            seen[k] = 1
    return n


def _commit(u, cells, anchor, dist_m, tmin, cand, free, state, spec, now, totals):
    free[cells] = False
    sc = cand["score"].to_numpy()[cells]
    totals["risk_covered"] += float(sc.sum())
    totals["high_risk_covered"] += int((sc >= HIGH_RISK).sum())
    totals["travel_m"] += dist_m
    totals["assigned_cells"] += len(cells)
    totals["deployments"] += 1
    totals["arrival_min_sum"] += tmin
    state[u]["cell"] = cand["cell_id"].iloc[anchor]
    state[u]["available_min"] = now + tmin + float(spec.loc[u, "cooldown_min"])
    totals["log"].append({"cutoff": int(now // STEP_MIN), "unit_id": u, "cells": cand["cell_id"].to_numpy()[cells].tolist(),
                          "arrival_min": round(now + tmin, 1)})


BASE_POLICIES = ("nearest", "greedy_current", "global_marginal")
TRAVEL_PENALTIES = (0.5, 1.0, 2.0)  # predicted-risk units given up per km travelled: a trade-off curve, not a tuned value


def benchmark(checkpoint_preds: dict[int, pd.DataFrame], units: pd.DataFrame, extended: bool = False) -> dict:
    out = {p: run_policy(checkpoint_preds, units, p) for p in BASE_POLICIES}
    if extended:
        out["hungarian"] = run_policy(checkpoint_preds, units, "hungarian")
        for lam in TRAVEL_PENALTIES:
            r = run_policy(checkpoint_preds, units, "hungarian", travel_penalty_per_km=lam)
            out[r["policy"]] = r
    return out
