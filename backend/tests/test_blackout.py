"""PS1 THE BLACKOUT: data integrity, cleaning, temporal leakage, output schemas, blind inference, reproducibility."""
import hashlib
import json

import numpy as np
import pandas as pd
import pytest

from app.competition.blackout import data as D

pytestmark = pytest.mark.skipif(not D.raw_present(), reason="competition data not extracted")
OUT = D.OUTPUT_DIR
TARGETS = ["burning_now", "affected_now", "new_affected_3", "new_affected_6"]


# ---------------- data integrity ----------------
def test_raw_files_unmodified_against_manifest():
    man = json.loads((D.RAW_DIR.parent / "raw_manifest.json").read_text())
    assert len(man["files"]) == 10
    for name, info in man["files"].items():
        assert hashlib.sha256((D.RAW_DIR / name).read_bytes()).hexdigest() == info["sha256"], name


def test_grid_mapping_and_terrain_cleaning():
    t, rep = D.load_terrain()
    assert len(t) == 4096 and t["cell_id"].is_unique and rep["exact_duplicates_dropped"] == 90
    assert ((t["row"] * D.GRID + t["col"]) == t["cell_id"].str[1:].astype(int)).all()
    assert t["elevation_m"].between(1400, 2400).all()  # ft values converted (raw ft values were > 5000)
    assert t["fuel_density"].between(0, 1).all() and t["fuel_moisture"].notna().all()
    assert t["burnable"].sum() == 3890 and (t.loc[t["land_cover"] == "rock", "burnable"] == 0).all()


def test_truth_only_for_calibration_scenario():
    assert set(D.load_truth()["scenario_id"]) == {"CAL01"}
    assert set(D.load_scenarios().query("split == 'blind'")["scenario_id"]) == {"BLIND01", "BLIND02"}


# ---------------- unit conversion / sentinels / missing ----------------
def test_thermal_unit_normalisation_and_sentinels():
    out = D.normalize_thermal(pd.Series([50.0, 0.5, -999.0, np.nan, 150.0, -0.2, 7.0]),
                              pd.Series(["pct", "fraction", "pct", "fraction", "pct", "fraction", "kelvin"]))
    assert out["thermal_frac"].tolist()[:2] == [0.5, 0.5]
    assert np.isnan(out["thermal_frac"][2]) and np.isnan(out["thermal_frac"][3]) and np.isnan(out["thermal_frac"][6])
    assert out["thermal_frac"][4] == 1.0 and out["artifact_high"][4] == 1
    assert out["thermal_frac"][5] == 0.0 and out["artifact_low"][5] == 1


def test_wind_units_and_invalid_codes():
    ms = D.normalize_wind_speed(pd.Series([36.0, 10.0, -999.0, 95.0, 342.0, -3.0]), pd.Series(["km/h", "m/s", "m/s", "m/s", "km/h", "m/s"]))
    assert ms[0] == pytest.approx(10.0) and ms[1] == 10.0 and ms[2:].isna().all()
    d = D.clean_wind_dir(pd.Series([400.0, 721.0, -45.0, -999.0, 360.0, 90.0]))
    assert d[:4].isna().all() and d[4] == 0.0 and d[5] == 90.0
    u, v = D.wind_vectors(np.array([10.0]), np.array([270.0]))  # wind FROM west blows TOWARD east (+x)
    assert u[0] == pytest.approx(10.0) and abs(v[0]) < 1e-9


def test_weather_packets_cleaned():
    w, rep = D.load_weather_packets()
    assert rep["exact_duplicates_dropped"] == 171 and w["packet_id"].is_unique
    assert w["wind_ms"].dropna().between(0, 40).all() and w["wind_from"].dropna().between(0, 360).all()
    assert w["humidity"].dropna().between(0, 100).all()


# ---------------- duplicates ----------------
def test_dedupe_drops_exact_and_rejects_conflicts():
    df = pd.DataFrame({"packet_id": ["a", "a", "b"], "v": [1, 1, 2]})
    out, rep = D.dedupe_exact(df, key="packet_id")
    assert len(out) == 2 and rep["exact_duplicates_dropped"] == 1
    with pytest.raises(ValueError):
        D.dedupe_exact(pd.DataFrame({"packet_id": ["a", "a"], "v": [1, 2]}), key="packet_id")
    th, rep = D.load_thermal()
    assert rep["exact_duplicates_dropped"] == 1354 and th["packet_id"].is_unique


# ---------------- checkpoint availability / leakage ----------------
def test_available_filters_by_available_step():
    th, _ = D.load_thermal()
    sel = D.available(th, "BLIND01", 30)
    assert (sel["available_step"] <= 30).all() and (sel["scenario_id"] == "BLIND01").all()
    assert len(sel) == int(((th["scenario_id"] == "BLIND01") & (th["available_step"] <= 30)).sum())


@pytest.fixture(scope="module")
def tmodel():
    import joblib
    p = D.ARTIFACT_DIR / "transition_model.joblib"
    if p.exists():
        return joblib.load(p)
    from app.competition.blackout.spread import train_transition_model
    return train_transition_model(D.load_transitions()[0])[0]


def test_features_ignore_future_packets(tmodel, monkeypatch):
    """Corrupt every packet not yet available at the cutoff: features must not change at all."""
    from app.competition.blackout import features as F
    base, _ = F.build_features("CAL01", 42, tmodel)
    th, rep = D.load_thermal()
    wp, wrep = D.load_weather_packets()
    th2, wp2 = th.copy(), wp.copy()
    fut = th2["available_step"] > 42
    th2.loc[fut, "thermal_frac"] = 1.0
    th2.loc[fut, "quality_hint"] = 1.0
    wfut = wp2["available_step"] > 42
    wp2.loc[wfut, ["wind_ms", "wind_from", "temp", "humidity"]] = [39.0, 0.0, 40.0, 1.0]
    monkeypatch.setattr(D, "load_thermal", lambda: (th2, rep))
    monkeypatch.setattr(D, "load_weather_packets", lambda: (wp2, wrep))
    after, _ = F.build_features("CAL01", 42, tmodel)
    pd.testing.assert_frame_equal(base, after)
    assert fut.sum() > 0 and wfut.sum() > 0


def test_features_do_change_when_available_packets_change(tmodel, monkeypatch):
    from app.competition.blackout import features as F
    base, _ = F.build_features("CAL01", 42, tmodel)
    th, rep = D.load_thermal()
    th2 = th.copy()
    now = (th2["scenario_id"] == "CAL01") & (th2["available_step"] <= 42) & (th2["event_step"] >= 40)
    th2.loc[now, "thermal_frac"] = 1.0
    monkeypatch.setattr(D, "load_thermal", lambda: (th2, rep))
    after, _ = F.build_features("CAL01", 42, tmodel)
    assert not base["th_max_3"].equals(after["th_max_3"])  # sanity: the leakage test above is not vacuous


# ---------------- outputs: schemas, structure, blind inference ----------------
needs_outputs = pytest.mark.skipif(not (OUT / "evaluation.json").exists(), reason="pipeline not run")


@needs_outputs
@pytest.mark.parametrize("scenario", ["BLIND01", "BLIND02"])
def test_blind_prediction_files_schema_and_rules(scenario):
    terrain = D.load_terrain()[0].set_index("cell_id")
    for c in (18, 30, 42, 54, 66):
        df = pd.read_csv(OUT / "predictions" / scenario / f"cutoff_{c:02d}.csv")
        assert len(df) == 4096 and df["cell_id"].is_unique and set(df["cutoff_step"]) == {c}
        assert set(df["prediction_type"]) == {"blind_model_prediction"}
        for t in TARGETS:
            assert df[f"p_{t}"].between(0, 1).all() and set(df[t].unique()) <= {0, 1}
        assert (df["burning_now"] <= df["affected_now"]).all()
        assert (df["new_affected_3"] <= df["new_affected_6"]).all()
        assert ((df["new_affected_6"] == 1) & (df["affected_now"] == 1)).sum() == 0
        unb = df["burnable"] == 0
        assert (df.loc[unb, TARGETS] == 0).all().all()
        assert (df["burnable"].to_numpy() == terrain.loc[df["cell_id"], "burnable"].to_numpy()).all()
    sub = pd.read_csv(OUT / "predictions" / f"submission_{scenario}.csv")
    assert list(sub.columns) == ["scenario_id", "cutoff_step", "cell_id", *TARGETS, "burnable"] and len(sub) == 5 * 4096


@needs_outputs
def test_cal01_outputs_are_out_of_fold_and_separate_from_truth():
    files = sorted((OUT / "predictions" / "CAL01").glob("cutoff_*.csv"))
    assert [f.name for f in files] == ["cutoff_30.csv", "cutoff_42.csv", "cutoff_54.csv", "cutoff_66.csv"]
    df = pd.read_csv(files[0])
    assert set(df["prediction_type"]) == {"cal01_forward_chaining_out_of_fold"}
    assert not any(c in df.columns for c in ("truth", "label"))


@needs_outputs
def test_blind_inference_is_reproducible_from_saved_artifacts():
    from app.competition.blackout.pipeline import predict_checkpoint
    for scen, c in (("BLIND01", 42), ("BLIND02", 66)):
        again = predict_checkpoint(scen, c)
        saved = pd.read_csv(OUT / "predictions" / scen / f"cutoff_{c:02d}.csv")
        for t in TARGETS:
            np.testing.assert_allclose(again[f"p_{t}"].to_numpy(), saved[f"p_{t}"].to_numpy(), atol=1e-5)
            assert (again[t].to_numpy() == saved[t].to_numpy()).all()


def test_transition_model_training_is_deterministic():
    from app.competition.blackout.spread import train_transition_model
    h = D.load_transitions()[0]
    m1, r1 = train_transition_model(h)
    m2, r2 = train_transition_model(h)
    X = h[["fuel_density", "moisture", "moisture_missing", "slope_deg", "wind_toward_target_ms", "distance_m"]].to_numpy()[:500]
    np.testing.assert_array_equal(m1.predict_proba(X), m2.predict_proba(X))
    assert r1["selection"] == r2["selection"]


@needs_outputs
def test_evaluation_trained_only_on_cal01_and_reports_baselines():
    ev = json.loads((OUT / "evaluation.json").read_text())
    assert ev["training_population"].startswith("CAL01")
    for t in TARGETS:
        assert "baseline" in ev["targets"][t]["summary"]["forward"]
        assert ev["targets"][t]["final"]["forward_oof_calibrated_metrics"]["n"] > 0


@needs_outputs
@pytest.mark.parametrize("scenario", ["CAL01", "BLIND01", "BLIND02"])
def test_resource_plans_respect_constraints(scenario):
    plan = json.loads((OUT / "resources" / f"{scenario}.json").read_text())
    units = D.load_resources().set_index("unit_id")
    busy_until = {u: 0.0 for u in units.index}
    for c, p in sorted(plan["plans"].items(), key=lambda kv: int(kv[0])):
        taken = set()
        for a in p["assignments"]:
            u = a["unit_id"]
            if a["status"] != "assigned":
                continue
            assert busy_until[u] <= p["cutoff_minute"]  # cooldown respected
            assert len(a["target_cells"]) <= units.loc[u, "capacity_cells"]
            assert a["travel_min"] <= 6 * D.STEP_MIN
            assert not (set(a["target_cells"]) & taken)
            taken |= set(a["target_cells"])
            busy_until[u] = a["available_again_minute"]
    assert "not modelled" in plan["disclaimer"]


def test_api_serves_predictions_and_truth_separately():
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c:
        assert c.get("/api/blackout/status").status_code == 200
        if not (OUT / "evaluation.json").exists():
            return
        r = c.get("/api/blackout/BLIND01/42?version=v1").json()
        assert r["ground_truth"] is None and len(r["prediction"]["probability"]["affected_now"]) == 4096
        r = c.get("/api/blackout/CAL01/42?version=v1").json()
        assert r["ground_truth"]["label"].startswith("CAL01") and r["prediction"]["type"] == "cal01_forward_chaining_out_of_fold"
        r = c.get("/api/blackout/CAL01/18?version=v1").json()
        assert r["prediction"] is None and "no honest out-of-fold" in r["prediction_unavailable_reason"]
        assert c.get("/api/blackout/BLIND03/18").status_code == 404


def test_front_features_use_raw_stage1_scores_in_training_and_inference():
    """Regression: training used raw stage-1 scores while inference once used calibrated ones (all cells flagged)."""
    import inspect
    from app.competition.blackout import pipeline, staged
    src = inspect.getsource(pipeline)
    assert src.count('front_features(models["affected_now"].raw(f)') == 2  # blind loop + predict_checkpoint
    assert 'front_features(p_aff,' not in src
    assert "predict_proba" in inspect.getsource(staged.fit_predict) and "apply_platt" not in inspect.getsource(staged.stage1_oof)


def _cheb_from_ignition(cells: pd.Series) -> np.ndarray:
    n = cells.str[1:].astype(int).to_numpy()
    ir, ic = D.cell_to_rc("C2015")
    return np.maximum(abs(n // D.GRID - ir), abs(n % D.GRID - ic))


def test_neighbour_spread_bound_holds_in_cal01_truth():
    """Data check behind the guard below: with step-0 ignition at C2015 and neighbour-to-neighbour spread,
    affected cells at cutoff c lie within Chebyshev distance c (new cells within c + horizon)."""
    t = D.load_truth()
    d = _cheb_from_ignition(t["cell_id"])
    c = t["cutoff_step"].to_numpy()
    assert (d[t["affected_now"] == 1] <= c[t["affected_now"] == 1]).all()
    assert (d[t["new_affected_6"] == 1] <= c[t["new_affected_6"] == 1] + 6).all()


@needs_outputs
@pytest.mark.parametrize("scenario", ["CAL01", "BLIND01", "BLIND02"])
def test_predictions_respect_neighbour_spread_bound(scenario):
    """Physical feasibility (not accuracy): no cell predicted affected beyond the reachable radius."""
    for f in sorted((OUT / "predictions" / scenario).glob("cutoff_*.csv")):
        df = pd.read_csv(f)
        c = int(df["cutoff_step"].iloc[0])
        d = _cheb_from_ignition(df["cell_id"])
        assert (d[df["affected_now"] == 1] <= c).all(), (scenario, c)
        assert (d[df["new_affected_3"] == 1] <= c + 3).all() and (d[df["new_affected_6"] == 1] <= c + 6).all()
        assert df["burning_now"].sum() <= df["affected_now"].sum()


# ---------------- feasibility mask: exact constraint and boundary cases ----------------
def test_mask_assumption_comes_from_transition_data_and_catalog():
    h = D.load_transitions()[0]
    assert set(h["distance_m"].round(2)) == {100.0, 141.42}  # only 8-neighbour hops per step -> 1 Chebyshev cell/step
    cat = D.load_scenarios()
    assert set(cat["initial_step"]) == {0} and set(cat["initial_ignition_cell"]) == {"C2015"}  # same for blind scenarios


@pytest.mark.parametrize("cutoff,horizon", [(18, 0), (18, 3), (30, 6), (0, 0)])
def test_reachable_mask_boundaries(cutoff, horizon):
    from app.competition.blackout.pipeline import reachable_mask
    m = reachable_mask("BLIND01", cutoff, horizon).reshape(D.GRID, D.GRID)
    r0, c0 = D.cell_to_rc("C2015")
    k = cutoff + horizon
    assert m[r0, c0]
    if c0 + k < D.GRID:
        assert m[r0, c0 + k] and m[r0 + min(k, D.GRID - 1 - r0), c0 + k]  # edge of the square (incl. diagonal) allowed
    if c0 + k + 1 < D.GRID:
        assert not m[r0, c0 + k + 1]  # one cell beyond is masked
    side = 2 * k + 1
    if r0 - k >= 0 and r0 + k < D.GRID and c0 - k >= 0 and c0 + k < D.GRID:
        assert m.sum() == side * side  # (2k+1)^2 cells when the square fits inside the grid
    assert reachable_mask("CAL01", cutoff, horizon).sum() == m.sum()  # same constraint for every scenario


def test_reachable_mask_is_wind_independent_and_saturates():
    from app.competition.blackout.pipeline import reachable_mask
    assert reachable_mask("BLIND02", 66, 0).all()  # radius 66 covers the whole 64x64 grid from C2015
    assert reachable_mask("BLIND02", 18, 0).sum() == 37 * 37


# ---------------- resource benchmark ----------------
def _toy_preds():
    rows = []
    for cell in range(D.GRID * D.GRID):
        r, c = divmod(cell, D.GRID)
        p = 0.6 if (abs(r - 31) <= 2 and abs(c - 25) <= 2) else 0.0
        rows.append({"cell_id": f"C{cell:04d}", "burnable": 1, "affected_now": 0, "p_new_affected_3": p, "p_new_affected_6": p})
    return {18: pd.DataFrame(rows)}


def test_benchmark_policies_use_identical_inputs_and_respect_constraints():
    from app.competition.blackout.resources import benchmark
    units = D.load_resources()
    res = benchmark(_toy_preds(), units)
    assert set(res) == {"nearest", "greedy_current", "global_marginal"}
    for r in res.values():
        assert r["high_risk_cells_total"] == 25  # same candidate pool for every policy
        assert 0 <= r["utilisation"] <= 1 and r["predicted_risk_covered"] <= 25 * 0.6 + 1e-9
        assert "NOT MEASURED" in r["burned_area_and_containment"]


def test_greedy_benchmark_policy_matches_deployed_plan():
    from app.competition.blackout.resources import plan_scenario, run_policy
    preds, units = _toy_preds(), D.load_resources()
    plan = plan_scenario(preds, units)
    dep = [a for p in plan["plans"].values() for a in p["assignments"] if a["status"] == "assigned"]
    r = run_policy(preds, units, "greedy_current")
    assert r["deployments"] == len(dep)
    assert abs(r["predicted_risk_covered"] - sum(a["predicted_risk_covered"] for a in dep)) < 0.01


# ---------------- physics: iterative propagation ----------------
def _flat_terrain():
    t = D.load_terrain()[0].copy()
    t["elevation_m"], t["fuel_density"], t["fuel_moisture"], t["fuel_moisture_missing"], t["burnable"] = 2000.0, 0.6, 0.2, 0, 1
    return t


def test_wind_direction_drives_directional_spread(tmodel):
    from app.competition.blackout.spread import neighbour_ignition_matrix, simulate
    t = _flat_terrain()
    u, v = D.wind_vectors(np.full(4096, 10.0), np.full(4096, 270.0))  # wind FROM west
    P = neighbour_ignition_matrix(tmodel, t, u, v)
    seed = np.zeros(4096); seed[31 * 64 + 31] = 1
    a = simulate(seed, seed, P, np.ones(4096), steps=6)["sim_new_6"].reshape(64, 64)
    assert a[31, 34] > 2 * a[31, 28]  # downwind (east, +col) spreads much more than upwind


def test_slope_and_fuel_effects_follow_transition_data(tmodel):
    from app.competition.blackout.spread import neighbour_ignition_matrix
    t = _flat_terrain(); u, v = np.zeros(4096), np.zeros(4096)
    base = neighbour_ignition_matrix(tmodel, t, u, v)[31 * 64 + 31].mean()
    up = t.copy(); up.loc[31 * 64 + 31, "elevation_m"] = 2030.0  # target uphill of all neighbours
    dry = t.copy(); dry.loc[31 * 64 + 31, ["fuel_density", "fuel_moisture"]] = [0.95, 0.08]
    assert neighbour_ignition_matrix(tmodel, up, u, v)[31 * 64 + 31].mean() > base
    assert neighbour_ignition_matrix(tmodel, dry, u, v)[31 * 64 + 31].mean() > base


def test_propagation_is_iterative_monotone_and_burns_out(tmodel, monkeypatch):
    from app.competition.blackout import spread as S
    calls = {"n": 0}
    orig = S.spread_step
    def counting(*a, **k):
        calls["n"] += 1
        return orig(*a, **k)
    monkeypatch.setattr(S, "spread_step", counting)
    ter = D.load_terrain()[0]
    o12 = S.propagate_from_ignition("BLIND01", 12, tmodel, ter, burn_steps=12)
    assert calls["n"] == 12 + 6  # one 10-min iteration per step to the cutoff, then 6 forecast steps
    o18 = S.propagate_from_ignition("BLIND01", 18, tmodel, ter, burn_steps=3)
    assert (o18["phys_new6"] >= -1e-12).all() and o18["phys_affected"].sum() > o12["phys_affected"].sum()
    assert o18["phys_burning"].sum() < o18["phys_affected"].sum()  # cells burn out after burn_steps


def test_propagation_ignores_future_weather(tmodel, monkeypatch):
    from app.competition.blackout import spread as S
    ter = D.load_terrain()[0]
    base = S.propagate_from_ignition("CAL01", 18, tmodel, ter, burn_steps=12)
    wp, rep = D.load_weather_packets()
    wp2 = wp.copy(); fut = wp2["available_step"] > 18
    wp2.loc[fut, ["wind_ms", "wind_from"]] = [39.0, 0.0]
    monkeypatch.setattr(D, "load_weather_packets", lambda: (wp2, rep))
    after = S.propagate_from_ignition("CAL01", 18, tmodel, ter, burn_steps=12)
    for k in ("phys_affected", "phys_burning", "phys_new3", "phys_new6"):
        np.testing.assert_array_equal(base[k], after[k])


@needs_outputs
def test_benchmark_endpoint_reports_tradeoff_without_containment_claims():
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c:
        b = c.get("/api/blackout/benchmark?version=v1").json()
    assert set(b["results"]) == {"CAL01", "BLIND01", "BLIND02"}
    for scen, r in b["results"].items():
        assert set(r) == {"nearest", "greedy_current", "global_marginal"}
        assert all("NOT MEASURED" in p["burned_area_and_containment"] for p in r.values())
        assert b["recommendations"][scen]["travel_ratio_global_vs_nearest"] > 1  # trade-off is reported, not hidden
    assert "not measured" in b["recommendations"]["BLIND01"]["guidance"]
