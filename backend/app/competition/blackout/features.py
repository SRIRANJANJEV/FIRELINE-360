"""Per-checkpoint feature table (one row per cell) built ONLY from packets with available_step <= cutoff.

Leakage rules:
- Thermal/weather packets are filtered through data.available() before anything else.
- Windows are defined on event_step relative to the cutoff, among already-available packets.
- No label (calibration_truth) is read here; spread seeds come from thermal evidence, not truth.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import ndimage

from app.competition.blackout import data as D
from app.competition.blackout.spread import neighbour_ignition_matrix, simulate

# Thermal sources, in the order of sensor_sources.csv. The order fixes feature-column order for the saved models,
# so the registry is validated against it instead of silently reordering columns.
SOURCES = ["DRONE_A", "DRONE_B", "SAT_A", "GROUND_A"]


def sensor_registry() -> pd.DataFrame:
    """sensor_sources.csv, validated against the sources that actually appear in thermal_packets.csv."""
    reg = D.load_sensor_sources()
    if reg["source_id"].tolist() != SOURCES:
        raise ValueError(f"sensor_sources.csv {reg['source_id'].tolist()} != expected {SOURCES}")
    seen = set(D.load_thermal()[0]["source_id"].unique())
    if not seen <= set(SOURCES):
        raise ValueError(f"thermal packets reference unregistered sources: {sorted(seen - set(SOURCES))}")
    return reg.set_index("source_id")
# Burn duration (steps) for the ignition-based propagation. Fitted ONLY on CAL01 cutoff-18 labels (never a forward
# test fold) by maximising mean PR-AUC of propagated affected/burning maps over {3, 6, 9, 12, 18}: 12 won.
PHYS_BURN_STEPS = 12
PHYS_COLUMNS = ["phys_affected", "phys_burning", "phys_new3", "phys_new6"]
HOT = 0.5
WINDOWS = (3, 6, 12)
LAND_COVERS = ["forest", "grass", "shrub", "rock"]


def _grid(series: pd.Series, fill: float = 0.0) -> np.ndarray:
    """Map a cell_id-indexed Series onto a (GRID*GRID,) array in canonical cell order."""
    return series.reindex(D.ALL_CELLS).fillna(fill).to_numpy(dtype=float)


def _circ_mean(deg: np.ndarray, w: np.ndarray | None = None) -> float:
    if len(deg) == 0:
        return float("nan")
    r = np.radians(deg)
    w = np.ones_like(r) if w is None else w
    return float(np.degrees(np.arctan2((np.sin(r) * w).sum(), (np.cos(r) * w).sum())) % 360)


def _signed_diff(a: float, b: float) -> float:
    """Signed smallest angle from b to a, in degrees (-180, 180]."""
    if np.isnan(a) or np.isnan(b):
        return float("nan")
    return float((a - b + 180) % 360 - 180)


def weather_state(scenario_id: str, cutoff: int) -> dict:
    """Latest available weather per station (each variable separately), plus scenario wind summary."""
    wp, _ = D.load_weather_packets()
    w = D.available(wp, scenario_id, cutoff)
    ref = D.load_reference_weather().groupby("station_id").agg(x_m=("x_m", "first"), y_m=("y_m", "first"), wind_ms=("wind_ms", "median"),
                                                                temp=("temp_c", "median"), humidity=("humidity_pct", "median"))
    stations = ref.index.tolist()
    latest = {}
    for var in ("wind_ms", "wind_from", "temp", "humidity"):
        v = w.dropna(subset=[var]).sort_values("event_step").groupby("station_id").tail(1).set_index("station_id")
        latest[var] = v[var]
        latest[var + "_age"] = cutoff - v["event_step"]
    st = pd.DataFrame(index=stations)
    st["x_m"], st["y_m"] = ref["x_m"], ref["y_m"]
    for var in ("wind_ms", "wind_from", "temp", "humidity"):
        st[var] = latest[var].reindex(stations)
        st[var + "_age"] = latest[var + "_age"].reindex(stations)
    st["wind_from_fallback"] = st["wind_from"].isna().astype(int)
    # Fallbacks: scenario-level latest circular mean for direction; reference medians for others.
    valid_dir = w.dropna(subset=["wind_from"])
    last_step = valid_dir["event_step"].max() if len(valid_dir) else None
    scen_dir_now = _circ_mean(valid_dir[valid_dir["event_step"] >= (last_step - 3)]["wind_from"].to_numpy()) if last_step is not None else float("nan")
    st["wind_from"] = st["wind_from"].fillna(scen_dir_now)
    for var, refcol in (("wind_ms", "wind_ms"), ("temp", "temp"), ("humidity", "humidity")):
        st[var] = st[var].fillna(ref[refcol])
    u, v = D.wind_vectors(st["wind_ms"].to_numpy(), st["wind_from"].fillna(0).to_numpy())
    st["u"], st["v"] = u, v
    # Scenario wind history (from available packets only)
    hist = []
    for step, g in valid_dir.groupby("event_step"):
        sp = w[(w["event_step"] == step)]["wind_ms"].dropna()
        hist.append({"event_step": int(step), "wind_from_deg": _circ_mean(g["wind_from"].to_numpy()),
                     "wind_ms_median": float(sp.median()) if len(sp) else None, "n_packets": int(len(g))})
    prev = [h for h in hist if last_step is not None and h["event_step"] <= last_step - 12]
    dir_prev = prev[-1]["wind_from_deg"] if prev else float("nan")
    sp_now = float(w[w["event_step"] >= (last_step - 3)]["wind_ms"].median()) if last_step is not None else float("nan")
    sp_prev = prev[-1]["wind_ms_median"] if prev else None
    summary = {
        "latest_event_step": int(last_step) if last_step is not None else None,
        "wind_from_now": scen_dir_now, "wind_from_12_steps_earlier": dir_prev,
        "wind_shift_12": _signed_diff(scen_dir_now, dir_prev),
        "wind_ms_now": sp_now, "wind_ms_change_12": (sp_now - sp_prev) if sp_prev is not None else float("nan"),
        "stations_reporting": int(w["station_id"].nunique()), "packets_available": int(len(w)),
        "mean_latency_steps": float((w["available_step"] - w["event_step"]).mean()) if len(w) else float("nan"),
    }
    return {"stations": st, "history": hist, "summary": summary}


def _idw(st: pd.DataFrame, col: str, terrain: pd.DataFrame, power: float = 2.0) -> np.ndarray:
    x, y = terrain["x_m"].to_numpy()[:, None] + 50, terrain["y_m"].to_numpy()[:, None] + 50
    d = np.hypot(x - st["x_m"].to_numpy()[None, :], y - st["y_m"].to_numpy()[None, :]) + 1.0
    w = 1.0 / d ** power
    vals = st[col].to_numpy()[None, :]
    return (w * vals).sum(axis=1) / w.sum(axis=1)


def build_features(scenario_id: str, cutoff: int, transition_model) -> tuple[pd.DataFrame, dict]:
    terrain, _ = D.load_terrain()
    tp, _ = D.load_thermal()
    t = D.available(tp, scenario_id, cutoff)
    tv = t.dropna(subset=["thermal_frac"]).copy()
    tv["qf"] = tv["thermal_frac"] * tv["quality_hint"]
    tv["age"] = cutoff - tv["event_step"]
    f = pd.DataFrame({"cell_id": D.ALL_CELLS})
    f["scenario_id"], f["cutoff_step"] = scenario_id, cutoff

    # ---- thermal windows (by event age, among available packets)
    for L in WINDOWS:
        win = tv[tv["age"] < L]
        g = win.groupby("cell_id")
        f[f"th_max_{L}"] = _grid(g["thermal_frac"].max(), np.nan)
        f[f"th_qmean_{L}"] = _grid(g["qf"].sum() / g["quality_hint"].sum().clip(lower=1e-6), np.nan)
        f[f"th_n_{L}"] = _grid(g.size())
        f[f"th_hot_{L}"] = _grid(win[win["thermal_frac"] >= HOT].groupby("cell_id").size())
    g_all = tv.groupby("cell_id")
    f["th_max_all"] = _grid(g_all["thermal_frac"].max(), np.nan)
    f["th_hot_all"] = _grid(tv[tv["thermal_frac"] >= HOT].groupby("cell_id").size())
    last_hot = tv[tv["thermal_frac"] >= HOT].groupby("cell_id")["event_step"].max()
    f["steps_since_hot"] = _grid(cutoff - last_hot, 99.0).clip(max=99)
    first_hot = tv[tv["thermal_frac"] >= HOT].groupby("cell_id")["event_step"].min()
    f["first_hot_age"] = _grid(cutoff - first_hot, -1.0)
    f["steps_since_obs"] = _grid(cutoff - g_all["event_step"].max(), 99.0).clip(max=99)
    recent12 = tv[tv["age"] < 12]
    for s in SOURCES:
        f[f"src_{s}_max12"] = _grid(recent12[recent12["source_id"] == s].groupby("cell_id")["thermal_frac"].max(), np.nan)
    f["n_sources12"] = _grid(recent12.groupby("cell_id")["source_id"].nunique())
    f["src_disagree12"] = _grid(recent12.groupby("cell_id")["thermal_frac"].agg(lambda v: v.max() - v.min()))
    art = t[t["age"] < 12] if "age" in t else t.assign(age=cutoff - t["event_step"]).query("age < 12")
    f["artifacts12"] = _grid(art.groupby("cell_id")[["artifact_high", "artifact_low"]].sum().sum(axis=1))
    f["missing12"] = _grid(art[art["thermal_frac"].isna()].groupby("cell_id").size())
    f["latency_mean_cell"] = _grid(t.groupby("cell_id")["latency"].mean(), np.nan)
    f["quality_mean12"] = _grid(recent12.groupby("cell_id")["quality_hint"].mean(), np.nan)

    # ---- spatial neighbourhood (on evidence grids; unobserved = 0 with explicit coverage grids)
    ev6 = np.nan_to_num(f["th_qmean_6"].to_numpy()).reshape(D.GRID, D.GRID)
    obs6 = (f["th_n_6"].to_numpy() > 0).reshape(D.GRID, D.GRID).astype(float)
    hot_all = (f["th_hot_all"].to_numpy() > 0).reshape(D.GRID, D.GRID)
    hot12 = (f["th_hot_12"].to_numpy() > 0).reshape(D.GRID, D.GRID)
    for k in (3, 7):
        ker = np.ones((k, k))
        cnt = ndimage.convolve(obs6, ker, mode="constant")
        f[f"nb{k}_ev6"] = (ndimage.convolve(ev6, ker, mode="constant") / np.maximum(cnt, 1)).ravel()
        f[f"nb{k}_cov6"] = (cnt / (k * k)).ravel()
        f[f"nb{k}_hot_all"] = ndimage.convolve(hot_all.astype(float), ker, mode="constant").ravel()
        f[f"nb{k}_hot12"] = ndimage.convolve(hot12.astype(float), ker, mode="constant").ravel()
    f["dist_hot_all"] = ndimage.distance_transform_edt(~hot_all).ravel() if hot_all.any() else 99.0
    f["dist_hot12"] = ndimage.distance_transform_edt(~hot12).ravel() if hot12.any() else 99.0
    ign_r, ign_c = D.cell_to_rc(D.load_scenarios().set_index("scenario_id").loc[scenario_id, "initial_ignition_cell"])
    rr, cc = np.mgrid[0:D.GRID, 0:D.GRID]
    f["dist_ignition"] = np.hypot(rr - ign_r, cc - ign_c).ravel()
    f["elapsed_steps"] = cutoff

    # ---- weather (as of cutoff)
    ws = weather_state(scenario_id, cutoff)
    st = ws["stations"]
    for col in ("u", "v", "wind_ms", "temp", "humidity"):
        f[f"wx_{col}"] = _idw(st, col, terrain)
    f["wx_age_mean"] = float(st["wind_ms_age"].mean()) if st["wind_ms_age"].notna().any() else 99.0
    s = ws["summary"]
    f["wind_from_now_sin"], f["wind_from_now_cos"] = np.sin(np.radians(s["wind_from_now"])), np.cos(np.radians(s["wind_from_now"]))
    f["wind_shift_12"] = s["wind_shift_12"] if not np.isnan(s["wind_shift_12"]) else 0.0
    f["wind_ms_change_12"] = s["wind_ms_change_12"] if not np.isnan(s["wind_ms_change_12"]) else 0.0
    # downwind position of cell relative to the hot-evidence centroid
    if hot12.any():
        cr, ccn = np.argwhere(hot12).mean(axis=0)
    elif hot_all.any():
        cr, ccn = np.argwhere(hot_all).mean(axis=0)
    else:
        cr, ccn = ign_r, ign_c
    dx, dy = cc.ravel() - ccn, rr.ravel() - cr
    norm = np.hypot(dx, dy) + 1e-6
    f["downwind_alignment"] = (dx * f["wx_u"] + dy * f["wx_v"]) / (norm * (np.hypot(f["wx_u"], f["wx_v"]) + 1e-6))
    f["dist_hot_centroid"] = norm

    # ---- terrain / fuel
    for col in ("elevation_m", "slope_deg", "aspect_sin", "aspect_cos", "fuel_density", "fuel_moisture",
                "fuel_density_missing", "fuel_moisture_missing", "burnable"):
        f[col] = terrain[col].to_numpy()
    for lc in LAND_COVERS:
        f[f"lc_{lc}"] = (terrain["land_cover"] == lc).astype(int).to_numpy()

    # ---- physics spread features (transition model + current wind field; seeds from thermal evidence)
    P = neighbour_ignition_matrix(transition_model, terrain, f["wx_u"].to_numpy(), f["wx_v"].to_numpy())
    burnable = f["burnable"].to_numpy().astype(float)
    seed_b = np.clip(np.nan_to_num(f["th_qmean_6"].to_numpy()), 0, 1) * burnable
    seed_a = np.clip(np.maximum(seed_b, (f["th_hot_all"].to_numpy() > 0).astype(float)), 0, 1) * burnable
    sim = simulate(seed_b, seed_a, P, burnable, steps=6)
    for k, v in sim.items():
        f[k] = v
    f["p_ignite_max_neighbour"] = P.max(axis=1)
    f["p_ignite_mean_neighbour"] = P.mean(axis=1)

    # ---- iterative propagation from the step-0 ignition with the time-varying wind observed by the cutoff
    from app.competition.blackout.spread import propagate_from_ignition
    phys = propagate_from_ignition(scenario_id, cutoff, transition_model, terrain, burn_steps=PHYS_BURN_STEPS)
    for col in PHYS_COLUMNS:
        f[col] = phys[col]

    reg = sensor_registry()
    meta = {"_P": P, "weather": {**ws["summary"], "history": ws["history"]},
            "thermal_available_packets": int(len(t)), "thermal_valid_packets": int(len(tv)),
            "thermal_cells_observed_last6": int((f["th_n_6"] > 0).sum()),
            "by_source": {s: {"available": int((t["source_id"] == s).sum()),
                              "valid": int((tv["source_id"] == s).sum()),
                              "mean_quality": float(tv[tv["source_id"] == s]["quality_hint"].mean()) if (tv["source_id"] == s).any() else None,
                              "mean_latency": float(t[t["source_id"] == s]["latency"].mean()) if (t["source_id"] == s).any() else None,
                              "last_event_step": int(t[t["source_id"] == s]["event_step"].max()) if (t["source_id"] == s).any() else None,
                              "sensor_type": str(reg.loc[s, "sensor_type"]), "description": str(reg.loc[s, "description"])}
                          for s in SOURCES}}
    return f, meta


def feature_columns(f: pd.DataFrame) -> list[str]:
    return [c for c in f.columns if c not in ("cell_id", "scenario_id", "cutoff_step")]


# Features that encode WHEN/WHERE in this particular scenario or the absolute wind direction. They allow a model to
# memorise one scenario's fire geometry and are excluded from the "transferable" feature set.
NON_TRANSFERABLE = ["elapsed_steps", "dist_ignition", "wind_from_now_sin", "wind_from_now_cos", "wx_u", "wx_v",
                    # scenario-level values constant within a checkpoint: with 5 checkpoints they act as checkpoint IDs
                    "wx_age_mean", "wind_shift_12", "wind_ms_change_12"]


def transferable_columns(cols: list[str]) -> list[str]:
    return [c for c in cols if c not in NON_TRANSFERABLE]


def front_features(p_affected: np.ndarray, P: np.ndarray, burnable: np.ndarray) -> pd.DataFrame:
    """Stage-2 'fire front' features from a predicted affected-probability map (no labels used directly)."""
    from app.competition.blackout.spread import _neighbour_values, simulate, spread_step

    A = np.clip(p_affected, 0, 1) * burnable
    nb = _neighbour_values(A)
    out = pd.DataFrame({"fa_self": A, "fa_nb_max": nb.max(axis=1), "fa_nb_mean": nb.mean(axis=1)})
    out["fa_edge"] = out["fa_nb_max"] * (1 - A)
    out["fa_spread1"] = spread_step(A, P, burnable) * (1 - A)
    sim = simulate(A, A, P, burnable, steps=6)
    out["fa_sim3"], out["fa_sim6"] = sim["sim_new_3"], sim["sim_new_6"]
    grid = (A >= 0.5).reshape(D.GRID, D.GRID)
    out["fa_dist_front"] = ndimage.distance_transform_edt(~grid).ravel() if grid.any() else 99.0
    return out


FRONT_COLUMNS = ["fa_self", "fa_nb_max", "fa_nb_mean", "fa_edge", "fa_spread1", "fa_sim3", "fa_sim6", "fa_dist_front"]
