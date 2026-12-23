"""PS1 THE BLACKOUT v2: dataset lineage, ensemble physics, assimilation leakage, interventions, policies, reproducibility, API."""
import hashlib
import json

import numpy as np
import pandas as pd
import pytest

from app.competition.blackout import data as D

pytestmark = pytest.mark.skipif(not D.raw_present(), reason="competition data not extracted")
TARGETS = ["burning_now", "affected_now", "new_affected_3", "new_affected_6"]


@pytest.fixture(scope="module")
def tmodel():
    import joblib
    p = D.ARTIFACT_DIR / "transition_model.joblib"
    if p.exists():
        return joblib.load(p)
    from app.competition.blackout.spread import train_transition_model
    return train_transition_model(D.load_transitions()[0])[0]


def _v2():
    from app.competition.blackout.pipeline_v2 import V2_OUT
    return V2_OUT


needs_v2 = pytest.mark.skipif(not (_v2() / "evaluation.json").exists(), reason="v2 pipeline not run")


# ---------------- dataset utilisation ----------------
def test_sensor_registry_matches_thermal_sources_and_feature_order():
    from app.competition.blackout.features import SOURCES, sensor_registry
    reg = sensor_registry()
    assert list(reg.index) == SOURCES and set(D.load_thermal()[0]["source_id"]) <= set(SOURCES)
    assert reg.loc["SAT_A", "sensor_type"] == "remote infrared"


def test_forecast_horizons_read_from_checkpoints_csv():
    from app.competition.blackout.pipeline import HORIZON
    assert D.forecast_horizons() == (3, 6)
    assert HORIZON["new_affected_3"] == 3 and HORIZON["new_affected_6"] == 6


# ---------------- ensemble physics ----------------
def _flat_terrain():
    t = D.load_terrain()[0].copy()
    t["elevation_m"], t["fuel_density"], t["fuel_moisture"], t["fuel_moisture_missing"], t["burnable"] = 2000.0, 0.6, 0.2, 0, 1
    return t


@pytest.mark.parametrize("wind_from,axis,sign", [(270.0, "col", 1), (90.0, "col", -1), (180.0, "row", 1), (0.0, "row", -1)])
def test_ensemble_spreads_downwind_for_each_wind_direction(tmodel, wind_from, axis, sign):
    from app.competition.blackout.spread import ensemble_ignition_times, ensemble_summary
    t = _flat_terrain()
    u, v = D.wind_vectors(np.full(4096, 10.0), np.full(4096, wind_from))
    fields = {s: (u, v) for s in range(13)}
    ti = ensemble_ignition_times("BLIND01", 12, tmodel, t, burn_steps=6, runs=100, seed=3, wind_fields=fields)
    a = ensemble_summary(ti, 12, 6)["ens_affected"].reshape(64, 64)
    ir, ic = D.cell_to_rc("C2015")
    rr, cc = np.mgrid[0:64, 0:64]
    shift = ((cc if axis == "col" else rr) - (ic if axis == "col" else ir)) * a
    assert sign * shift.sum() / a.sum() > 1.0  # centroid moves at least one cell downwind


def test_ensemble_is_deterministic_bounded_and_burns_out(tmodel):
    from app.competition.blackout.spread import ensemble_ignition_times, ensemble_summary
    ter = D.load_terrain()[0]
    t1 = ensemble_ignition_times("CAL01", 18, tmodel, ter, burn_steps=6, runs=50, seed=5)
    t2 = ensemble_ignition_times("CAL01", 18, tmodel, ter, burn_steps=6, runs=50, seed=5)
    np.testing.assert_array_equal(t1, t2)
    s = ensemble_summary(t1, 18, 6)
    assert all(0 <= s[k].min() and s[k].max() <= 1 for k in s)
    assert (s["ens_burning"] <= s["ens_affected"] + 1e-12).all() and s["ens_burning"].sum() < s["ens_affected"].sum()
    assert (s["ens_new3"] <= s["ens_new6"] + 1e-12).all()
    ir, ic = D.cell_to_rc("C2015")  # never faster than one cell per step (8-neighbour spread)
    n = np.flatnonzero((t1 >= 0).any(axis=0))
    cheb = np.maximum(abs(n // 64 - ir), abs(n % 64 - ic))
    assert (cheb <= t1[:, n].clip(min=0).max(axis=0)).all()
    assert (ter["burnable"].to_numpy()[n] == 1).all()


def test_ensemble_probs_ignore_future_packets(tmodel, monkeypatch):
    """Corrupt every thermal and weather packet not yet available at the cutoff: v2 output must not change."""
    from app.competition.blackout.pipeline_v2 import CONFIG, ensemble_probs
    monkeypatch.setitem(CONFIG, "runs", 60)
    ter = D.load_terrain()[0]
    base, _ = ensemble_probs("BLIND02", 18, tmodel, ter)
    th, rep = D.load_thermal(); wp, wrep = D.load_weather_packets()
    th2, wp2 = th.copy(), wp.copy()
    th2.loc[th2["available_step"] > 18, "thermal_frac"] = 1.0
    wp2.loc[wp2["available_step"] > 18, ["wind_ms", "wind_from"]] = [39.0, 0.0]
    monkeypatch.setattr(D, "load_thermal", lambda: (th2, rep))
    monkeypatch.setattr(D, "load_weather_packets", lambda: (wp2, wrep))
    after, _ = ensemble_probs("BLIND02", 18, tmodel, ter)
    for t in TARGETS:
        np.testing.assert_array_equal(base[t], after[t])


def test_assimilation_uses_available_thermal_evidence(tmodel, monkeypatch):
    from app.competition.blackout.pipeline_v2 import CONFIG, ensemble_probs
    monkeypatch.setitem(CONFIG, "runs", 60)
    ter = D.load_terrain()[0]
    base, d = ensemble_probs("BLIND02", 18, tmodel, ter)
    assert d["thermal_obs_used"] > 0 and 0 < d["tau"]
    th, rep = D.load_thermal()
    th2 = th.copy(); th2.loc[th2["available_step"] <= 18, "thermal_frac"] = 0.0
    monkeypatch.setattr(D, "load_thermal", lambda: (th2, rep))
    after, _ = ensemble_probs("BLIND02", 18, tmodel, ter)
    assert not np.array_equal(base["affected_now"], after["affected_now"])


def test_thermal_likelihood_prefers_runs_consistent_with_observations():
    from app.competition.blackout.spread import thermal_log_likelihood
    t_ign = np.full((2, 4096), -10_000, dtype=np.int32)
    t_ign[0, 100] = 3  # run 0: cell 100 burning at step 5; run 1: never ignites
    obs = pd.DataFrame({"n": [100], "event_step": [5], "thermal_frac": [0.9], "quality_hint": [1.0]})
    ll = thermal_log_likelihood(t_ign, obs, burn_steps=6)
    assert ll[0] > ll[1]


# ---------------- what-if intervention hook ----------------
def test_treatment_hook_is_neutral_at_zero_and_blocks_at_full_effectiveness(tmodel):
    from app.competition.blackout.spread import ensemble_ignition_times
    ter = D.load_terrain()[0]
    cells = np.arange(1800, 1830)
    base = ensemble_ignition_times("CAL01", 18, tmodel, ter, 6, runs=40, seed=9)
    zero = ensemble_ignition_times("CAL01", 18, tmodel, ter, 6, runs=40, seed=9, treatments=[(cells, 19)], effectiveness=0.0)
    full = ensemble_ignition_times("CAL01", 18, tmodel, ter, 6, runs=40, seed=9, treatments=[(cells, 19)], effectiveness=1.0)
    np.testing.assert_array_equal(base, zero)
    pre = (base >= 0) & (base <= 18)
    np.testing.assert_array_equal(base[pre], full[pre])  # common random numbers: identical before treatment
    assert not ((full[:, cells] >= 19)).any()  # treated cells cannot ignite from the treatment step
    assert ((full >= 0).sum() <= (base >= 0).sum())


# ---------------- resource policies ----------------
def _toy_preds():
    rows = []
    for cell in range(D.GRID * D.GRID):
        r, c = divmod(cell, D.GRID)
        p = 0.6 if (abs(r - 31) <= 2 and abs(c - 25) <= 2) else (0.3 if (abs(r - 10) <= 2 and abs(c - 50) <= 2) else 0.0)
        rows.append({"cell_id": f"C{cell:04d}", "burnable": 1, "affected_now": 0, "p_new_affected_3": p, "p_new_affected_6": p})
    df = pd.DataFrame(rows)
    return {18: df, 30: df.copy()}


def test_extended_benchmark_policies_respect_constraints_and_have_no_conflicts():
    from app.competition.blackout.resources import benchmark
    units = D.load_resources()
    res = benchmark(_toy_preds(), units, extended=True)
    assert {"nearest", "greedy_current", "global_marginal", "hungarian", "hungarian_penalty_0.5"} <= set(res)
    totals = {r["high_risk_cells_total"] for r in res.values()}
    assert len(totals) == 1  # identical candidate pool for every policy
    for r in res.values():
        assert r["assignment_conflicts_in_final_plan"] == 0 and "NOT MEASURED" in r["burned_area_and_containment"]
        assert r["utilisation"] is None or 0 <= r["utilisation"] <= 1


def test_travel_penalty_trades_coverage_for_travel():
    from app.competition.blackout.resources import run_policy
    units = D.load_resources()
    r0 = run_policy(_toy_preds(), units, "hungarian")
    r2 = run_policy(_toy_preds(), units, "hungarian", travel_penalty_per_km=2.0)
    assert r2["total_travel_km"] <= r0["total_travel_km"] and r2["predicted_risk_covered"] <= r0["predicted_risk_covered"] + 1e-9


def test_hungarian_logs_respect_capacity_cooldown_and_horizon():
    from app.competition.blackout.resources import run_policy
    units = D.load_resources().set_index("unit_id")
    r = run_policy(_toy_preds(), D.load_resources(), "hungarian", record=True)
    busy = {}
    for e in sorted(r["log"], key=lambda e: e["cutoff"]):
        assert len(e["cells"]) <= units.loc[e["unit_id"], "capacity_cells"]
        assert e["arrival_min"] - e["cutoff"] * D.STEP_MIN <= 6 * D.STEP_MIN
        if e["unit_id"] in busy:
            assert busy[e["unit_id"]] <= e["cutoff"] * D.STEP_MIN
        busy[e["unit_id"]] = e["arrival_min"] + units.loc[e["unit_id"], "cooldown_min"]


# ---------------- v2 outputs: integrity and reproducibility ----------------
@needs_v2
def test_v2_manifest_hashes_verify():
    man = json.loads((_v2() / "manifest.json").read_text())
    assert len(man) > 30
    for rel, h in man.items():
        assert hashlib.sha256((_v2() / rel).read_bytes()).hexdigest() == h, rel


@needs_v2
@pytest.mark.parametrize("scenario", ["BLIND01", "BLIND02"])
def test_v2_blind_files_schema_and_rules(scenario):
    for c in (18, 30, 42, 54, 66):
        df = pd.read_csv(_v2() / "predictions" / scenario / f"cutoff_{c:02d}.csv")
        assert len(df) == 4096 and set(df["prediction_type"]) == {"v2_physics_ensemble_blind_prediction"}
        assert (df["burning_now"] <= df["affected_now"]).all() and (df["new_affected_3"] <= df["new_affected_6"]).all()
        assert ((df["new_affected_6"] == 1) & (df["affected_now"] == 1)).sum() == 0
        assert (df.loc[df["burnable"] == 0, TARGETS] == 0).all().all()


@needs_v2
def test_v2_blind_inference_reproducible_from_saved_config(tmodel):
    from app.competition.blackout.modeling import apply_platt
    from app.competition.blackout.pipeline import HORIZON, reachable_mask
    from app.competition.blackout.pipeline_v2 import ensemble_probs
    cal = json.loads((_v2() / "calibration.json").read_text())["calibration"]
    ter = D.load_terrain()[0]
    probs, _ = ensemble_probs("BLIND02", 30, tmodel, ter)
    raw = np.load(_v2() / "raw" / "BLIND02_cutoff_30.npz")
    saved = pd.read_csv(_v2() / "predictions" / "BLIND02" / "cutoff_30.csv")
    for t in TARGETS:
        np.testing.assert_array_equal(probs[t], raw[t])
        keep = (saved["burnable"].to_numpy() == 1) & reachable_mask("BLIND02", 30, HORIZON[t])
        p = apply_platt(probs[t], cal[t]["a"], cal[t]["b"]) * keep
        np.testing.assert_allclose(p, saved[f"p_{t}"].to_numpy(), atol=1e-5)


@needs_v2
def test_v2_evaluation_has_no_blind_metrics_and_reports_decision():
    ev = json.loads((_v2() / "evaluation.json").read_text())
    assert set(ev["decision"]) >= {"rule", "v1_mean", "v2_mean", "adopt_v2", "caveat"}
    for t in TARGETS:
        assert set(ev["targets"][t]["per_checkpoint_pr_auc"]) == {"18", "30", "42", "54", "66"}  # CAL01 only
        assert ev["targets"][t]["seed_stability_max_abs_diff"] < 0.05
    cal = sorted((_v2() / "predictions" / "CAL01").glob("cutoff_*.csv"))
    assert [f.name for f in cal] == ["cutoff_30.csv", "cutoff_42.csv", "cutoff_54.csv", "cutoff_66.csv"]


@needs_v2
def test_v1_outputs_preserved_next_to_v2():
    man = json.loads((D.OUTPUT_DIR / "manifest.json").read_text())
    for rel, h in man.items():
        assert hashlib.sha256((D.OUTPUT_DIR / rel).read_bytes()).hexdigest() == h, rel


# ---------------- API ----------------
@needs_v2
def test_api_versions_observations_wind_and_what_if_labels():
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c:
        s = c.get("/api/blackout/status").json()
        assert s["primary_version"] in ("v1", "v2") and s["comparison"]["decision"]["rule"]
        for v in ("v1", "v2"):
            r = c.get(f"/api/blackout/BLIND01/42?version={v}").json()
            assert r["version"] == v and r["ground_truth"] is None
            assert len(r["observed"]["max_reading_last6"]) == 4096 and "not predictions" in r["observed"]["label"]
            assert len(r["wind_field"]["stations"]) > 0 and r["spread"]["ignition_rc"] == [31, 31]
        assert c.get("/api/blackout/BLIND01/42?version=v9").status_code == 400
        r = c.get("/api/blackout/CAL01/18?version=v2").json()
        assert r["prediction"] is None and "calibration" in r["prediction_unavailable_reason"]
        b = c.get("/api/blackout/benchmark?version=v2").json()
        assert "hungarian" in b["results"]["BLIND01"]
        for res in b["results"].values():
            assert all("NOT MEASURED" in p["burned_area_and_containment"] for p in res.values())
        if b["what_if"]:
            assert "ASSUMED" in b["what_if"]["label"] and "Not a measured" in b["what_if"]["label"]
        assert c.get("/api/blackout/analysis").status_code == 200


# ---------------- offline operation ----------------
@needs_v2
def test_competition_inference_and_api_run_with_network_blocked(tmodel, monkeypatch):
    """Block every non-loopback socket connection (the Windows event loop needs loopback for its self-pipe);
    v2 inference, resource allocation and the API must still work."""
    import socket

    from fastapi.testclient import TestClient

    real_connect = socket.socket.connect
    attempts = []

    def guarded(self, address):
        host = address[0] if isinstance(address, tuple) else address
        if host not in ("127.0.0.1", "::1", "localhost"):
            attempts.append(host)
            raise OSError("network disabled for this test")
        return real_connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", guarded)
    from app.competition.blackout.pipeline_v2 import CONFIG, ensemble_probs
    from app.competition.blackout.resources import benchmark
    monkeypatch.setitem(CONFIG, "runs", 40)
    probs, _ = ensemble_probs("BLIND01", 30, tmodel, D.load_terrain()[0])
    assert probs["affected_now"].sum() > 0
    fr = {30: pd.read_csv(_v2() / "predictions" / "BLIND01" / "cutoff_30.csv")}
    assert benchmark(fr, D.load_resources(), extended=True)["hungarian"]["deployments"] > 0
    from app.main import app
    with TestClient(app) as c:
        assert c.get("/api/blackout/BLIND01/30").status_code == 200
        assert c.get("/api/blackout/benchmark").status_code == 200
    assert attempts == []  # nothing even tried to reach the network
