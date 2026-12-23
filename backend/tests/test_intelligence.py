"""Intelligence layer: ingestion (validation, units, missing, duplicates, temporal), source failures + retry, freshness,
satellite separation, model registry (controlled promotion), prediction tracking + reproducibility, BLACKOUT
integration, geospatial utilities, response contracts and offline behaviour."""
import json
import socket
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from tests.authutil import World, h


@pytest.fixture(scope="module")
def w():
    from app.main import app
    with TestClient(app) as c:
        yield World(c, "intel")


def _db():
    from app.core.database import SessionLocal
    return SessionLocal()


ENVELOPE_KEYS = {"kind", "product", "engine", "model_version", "quantity", "generated_at", "data_as_of", "freshness", "provenance",
                 "uncertainty", "limitations", "data"}


# ---------------------------------------------------------------- normalisation / validation --------------------------------------
def test_unit_normalisation_missing_and_ranges():
    from app.intelligence.ingestion import ValidationError, normalise
    assert normalise("temperature", 300.15, "K")[:2] == (27.0, "degC")
    assert normalise("temperature", 86, "F")[0] == 30.0
    assert normalise("wind_speed", 36, "km/h")[0] == 10.0
    assert normalise("relative_humidity", 0.45, "fraction")[0] == 45.0
    assert normalise("wind_direction", 360, "deg")[0] == 0.0
    for missing in (None, "", float("nan"), -999, -9999.0):
        assert normalise("temperature", missing, "C") == (None, "degC", "missing")  # never 0
    assert normalise("precipitation", 0, "mm") == (0.0, "mm", "valid")  # a real zero stays a valid zero
    for bad in [("relative_humidity", 140, "%"), ("wind_speed", -3, "m/s"), ("temperature", 20, "furlongs"),
                ("temperature", "warm", "C"), ("magic", 1, "C"), ("wind_direction", 400, "deg")]:
        with pytest.raises(ValidationError):
            normalise(*bad)


def test_sensor_ingestion_api_handles_missing_duplicates_conflicts_and_time(w):
    from app.intelligence.models import SensorObservation
    from app.platform.timeutil import utcnow
    now = utcnow()
    t = (now - timedelta(minutes=30)).isoformat() + "Z"
    future = (now + timedelta(hours=2)).isoformat() + "Z"
    recs = [
        {"station_id": "AWS-1", "variable": "temperature", "value": 301.15, "unit": "K", "observed_at": t, "latitude": 11.4, "longitude": 76.7, "quality": 0.9},
        {"station_id": "AWS-1", "variable": "relative_humidity", "value": None, "unit": "%", "observed_at": t, "latitude": 11.4, "longitude": 76.7},
        {"station_id": "AWS-1", "variable": "temperature", "value": 301.15, "unit": "K", "observed_at": t, "latitude": 11.4, "longitude": 76.7},  # duplicate
        {"station_id": "AWS-1", "variable": "temperature", "value": 25.0, "unit": "C", "observed_at": t, "latitude": 11.4, "longitude": 76.7},  # conflict
        {"station_id": "AWS-1", "variable": "wind_speed", "value": 5, "unit": "m/s", "observed_at": future, "latitude": 11.4, "longitude": 76.7},
        {"station_id": "AWS-1", "variable": "wind_speed", "value": 500, "unit": "m/s", "observed_at": t, "latitude": 11.4, "longitude": 76.7},
        {"station_id": "AWS-1", "variable": "wind_speed", "value": 3, "unit": "m/s", "observed_at": t, "latitude": 95, "longitude": 76.7},
    ]
    r = w.c.post("/api/intel/observations/sensors", headers=h(w.tok["org_admin"]), json={"source_id": "station_test", "records": recs})
    assert r.status_code == 202, r.text
    s = r.json()
    assert (s["received"], s["stored"], s["stored_missing"], s["duplicates"], s["conflicts"], s["rejected"]) == (7, 2, 1, 1, 1, 3)
    with _db() as db:
        rows = {o.variable: o for o in db.query(SensorObservation).filter_by(source_id="station_test").all()}
        assert rows["temperature"].value == 28.0 and rows["temperature"].unit == "degC" and rows["temperature"].raw_unit == "K"
        assert rows["relative_humidity"].value is None and rows["relative_humidity"].status == "missing"
        from app.models.weather import IngestionRun
        run = db.query(IngestionRun).filter_by(dataset="sensor", source="station_test").order_by(IngestionRun.id.desc()).first()
        assert run.ok == 0 and run.inserted == 2 and "rejected" in run.error
    acts = w.c.get("/api/audit", headers=h(w.tok["org_admin"]), params={"action": "data.ingest"}).json()
    assert acts and acts[0]["outcome"] == "failure"
    # permissions and contract
    assert w.c.post("/api/intel/observations/sensors", headers=h(w.tok["observer"]), json={"source_id": "station_x", "records": recs[:1]}).status_code == 403
    assert w.c.post("/api/intel/observations/sensors", headers=h(w.tok["org_admin"]), json={"source_id": "firms", "records": recs[:1]}).status_code == 422


def test_environment_labels_freshness_missing_and_source(w):
    from app.intelligence.ingestion import ingest_observations
    from app.platform.timeutil import utcnow
    with _db() as db:
        old = (utcnow() - timedelta(days=2)).isoformat()
        ingest_observations(db, "iot_field", [{"station_id": "IOT-9", "variable": "fuel_moisture", "value": 12, "unit": "%", "observed_at": old,
                                               "latitude": 11.41, "longitude": 76.71},
                                              {"station_id": "IOT-9", "variable": "wind_speed", "value": -9999, "unit": "m/s", "observed_at": old,
                                               "latitude": 11.41, "longitude": 76.71}])
        db.commit()
    e = w.c.get("/api/intel/environment", headers=h(w.tok["observer"]), params={"lat": 11.4, "lon": 76.7, "radius_km": 10}).json()
    assert ENVELOPE_KEYS <= set(e) and e["kind"] == "environment"
    st = next(s for s in e["data"]["stations"] if s["station_id"] == "IOT-9")
    assert st["variables"]["fuel_moisture"] == {**st["variables"]["fuel_moisture"], "value": 0.12, "unit": "fraction", "freshness": "stale"}
    assert st["variables"]["wind_speed"]["value"] is None and st["variables"]["wind_speed"]["status"] == "missing"
    assert e["data"]["terrain"]["nilgiris"]["available"] is False


def test_freshness_classification():
    from app.intelligence.sources import classify
    from app.platform.timeutil import utcnow
    now = utcnow()
    assert classify(None, 60)["freshness"] == "no_data"
    assert classify(now - timedelta(minutes=30), 60, now)["freshness"] == "live"
    assert classify(now - timedelta(minutes=90), 60, now)["freshness"] == "stale"


# ---------------------------------------------------------------- retry / source failures ------------------------------------------
def test_retry_backoff_success_soft_failure_and_exhaustion():
    from app.intelligence.ingestion import RetryExhausted, with_retry
    calls, sleeps = {"n": 0}, []

    def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise ConnectionError("down")
        return "ok"
    r, log = with_retry(flaky, attempts=3, base_delay=1, sleep=sleeps.append)
    assert r == "ok" and [a["ok"] for a in log] == [False, False, True] and len(sleeps) == 2 and sleeps[1] > sleeps[0]
    with pytest.raises(RetryExhausted) as e:
        with_retry(lambda: {"all_ok": False}, attempts=2, is_failure=lambda x: None if x["all_ok"] else "provider error", sleep=lambda s: None)
    assert len(e.value.attempts) == 2 and e.value.attempts[-1]["error"] == "provider error"


def test_provider_outage_is_logged_and_nothing_is_fabricated(w, monkeypatch):
    from app.intelligence import ingestion as I
    from app.models.weather import WeatherObservation
    from app.services import ingestion_service
    from app.services.weather_service import WeatherUnavailable
    monkeypatch.setattr(I.time, "sleep", lambda s: None)

    def down(*a, **k):
        raise WeatherUnavailable("Open-Meteo HTTP 503")
    monkeypatch.setattr(ingestion_service, "fetch_and_store_current_weather", down)
    with _db() as db:
        before = db.query(WeatherObservation).count()
    r = w.c.post("/api/intel/sources/open_meteo_current/run", headers=h(w.tok["org_admin"]))
    assert r.status_code == 200 and r.json()["ok"] is False and len(r.json()["attempts"]) == 3
    with _db() as db:
        assert db.query(WeatherObservation).count() == before  # no invented weather
    assert w.c.post("/api/intel/sources/blackout_competition/run", headers=h(w.tok["org_admin"])).status_code == 400
    assert w.c.post("/api/intel/sources/open_meteo_current/run", headers=h(w.tok["analyst"])).status_code == 403


def test_source_inventory_reports_honest_states(w):
    inv = {s["id"]: s for s in w.c.get("/api/intel/sources", headers=h(w.tok["observer"])).json()["data"]}
    assert inv["nilgiris_terrain"]["status"]["freshness"] == "not_configured"
    assert inv["blackout_competition"]["status"]["freshness"] == "static"
    assert inv["open_meteo_forecast"]["status"]["freshness"] == "on_demand"
    assert {"nasa_firms_nrt", "open_meteo_current", "environmental_stations", "iot_sensors", "open_meteo_archive"} <= set(inv)


# ---------------------------------------------------------------- satellite separation --------------------------------------------
def test_thermal_detections_are_unverified_until_linked_by_own_org(w):
    from app.models.fire_event import FireEvent
    from app.platform.timeutil import utcnow
    with _db() as db:
        fe = FireEvent(latitude=11.31, longitude=76.61, detection_time=utcnow() - timedelta(hours=2), source="VIIRS_NOAA20_NRT", satellite="N20",
                       instrument="VIIRS", satellite_source="VIIRS (N20)", confidence_raw="h", confidence_level="high", frp=9.1)
        db.add(fe)
        db.commit()
        fid = fe.id
    try:
        _thermal_checks(w, fid)
    finally:  # the test database is shared across modules: leave no extra detection behind
        with _db() as db:
            db.query(FireEvent).filter_by(id=fid).delete()
            db.commit()


def _thermal_checks(w, fid):
    get = lambda tok: next(d for d in w.c.get("/api/intel/observations/thermal", headers=h(tok), params={"hours": 24}).json()["data"] if d["id"] == fid)  # noqa: E731
    d = get(w.tok["analyst"])
    assert d["verification_status"] == "unverified_thermal_anomaly" and d["pixel_size_m"] == 375 and d["acquisition_time"].endswith("Z")
    inc = w.c.post("/api/incidents", headers=h(w.tok["analyst"]), json={"title": "Check FIRMS hit", "status": "reported"}).json()
    w.c.post(f"/api/incidents/{inc['id']}/evidence", headers=h(w.tok["analyst"]), json={"kind": "satellite_detection", "reference": f"fire_event:{fid}"})
    assert get(w.tok["analyst"])["verification_status"] == "linked_to_incident"
    assert get(w.tok_b["analyst"])["verification_status"] == "unverified_thermal_anomaly"  # other org sees no link
    assert w.c.get(f"/api/incidents/{inc['id']}", headers=h(w.tok["analyst"])).json()["incident"]["status"] == "reported"  # not confirmed
    env = w.c.get("/api/intel/observations/thermal", headers=h(w.tok["analyst"])).json()
    assert env["kind"] == "observation" and any("not a verified wildfire" in x for x in env["limitations"])
    assert w.c.get("/api/intel/observations/thermal", headers=h(w.tok["analyst"]), params={"bbox": "77,12,76,11"}).status_code == 400


# ---------------------------------------------------------------- model registry -------------------------------------------------
def test_registry_accepts_older_metadata_shapes(w):
    """Archived 1.0.0 metadata has no selection_protocol and a dict-valued split (found in the real model directory)."""
    from app.core.config import settings
    d = settings.resolved_ml_model_dir / "archive" / "0.9.0"
    d.mkdir(parents=True, exist_ok=True)
    (d / "wildfire_model.joblib").write_bytes(b"old-artifact")
    (d / "wildfire_model_metadata.json").write_text(json.dumps({"model_version": "0.9.0", "model_name": "old_rf", "split": {"train": "2013-2020"}}))
    rows = w.c.get("/api/intel/models", headers=h(w.tok_super), params={"engine": "nilgiris"}).json()["data"]
    old = next(r for r in rows if r["model_id"] == "old_rf")
    assert old["status"] == "retired" and "2013-2020" in old["validation_methodology"]


def _fake_candidate(version: str, gate_passed: bool = True):
    from app.core.config import settings
    d = settings.resolved_ml_model_dir / "candidates" / version
    d.mkdir(parents=True, exist_ok=True)
    (d / "wildfire_model.joblib").write_bytes(f"fake-artifact-{version}".encode())
    (d / "wildfire_model_metadata.json").write_text(json.dumps({
        "model_version": version, "model_name": f"cand_{version}", "model_family": "hist_gradient_boosting", "trained_at_utc": "2026-12-01T00:00:00Z",
        "test_metrics": {"pr_auc": 0.99}, "acceptance_gate": {"passed": gate_passed}, "selection_protocol": "rolling-origin", "dataset": {"rows": 1}}))


def test_registry_discovers_engines_and_never_auto_deploys(w):
    _fake_candidate("9.9.0")
    reg = w.c.get("/api/intel/models", headers=h(w.tok["observer"])).json()
    rows = {(r["engine"], r["model_id"]): r for r in reg["data"]}
    assert rows[("blackout", "blackout_v2_ensemble")]["status"] == "deployed" and rows[("blackout", "blackout_v2_ensemble")]["runtime_loaded"]
    cand = rows[("nilgiris", "cand_9.9.0")]
    assert cand["status"] == "candidate" and cand["evaluation_metrics"]["test"]["pr_auc"] == 0.99  # higher score: still only a candidate
    cid, t = cand["id"], h(w.tok_super)
    note = {"note": "Reviewed evaluation report and protocol"}
    assert w.c.post(f"/api/intel/models/{cid}/approve", headers=t, json=note).status_code == 409  # must validate first
    assert w.c.post(f"/api/intel/models/{cid}/validate", headers=h(w.tok["org_admin"]), json=note).status_code == 403
    assert w.c.post(f"/api/intel/models/{cid}/validate", headers=t, json=note).json()["status"] == "validated"
    assert w.c.post(f"/api/intel/models/{cid}/approve", headers=t, json=note).json()["status"] == "approved"
    assert w.c.post(f"/api/intel/models/{cid}/deploy", headers=t, json=note).status_code == 422  # no API can deploy
    w.c.post("/api/intel/models/sync", headers=t)
    after = w.c.get(f"/api/intel/models/{cid}", headers=t).json()["data"]
    assert after["status"] == "approved" and after["runtime_loaded"] is False  # engine does not load it -> not deployed
    v2 = rows[("blackout", "blackout_v2_ensemble")]["id"]
    assert w.c.post(f"/api/intel/models/{v2}/retire", headers=t, json=note).status_code == 409  # still served
    acts = [a["action"] for a in w.c.get("/api/audit", headers=t, params={"action": "model."}).json()]
    assert {"model.validate", "model.approve", "model.retire"} <= set(acts)


def test_failed_acceptance_gate_blocks_validation(w):
    _fake_candidate("9.9.1", gate_passed=False)
    rows = w.c.get("/api/intel/models", headers=h(w.tok_super), params={"engine": "nilgiris"}).json()["data"]
    cid = next(r["id"] for r in rows if r["model_id"] == "cand_9.9.1")
    r = w.c.post(f"/api/intel/models/{cid}/validate", headers=h(w.tok_super), json={"note": "Trying to validate a failed model"})
    assert r.status_code == 409 and "acceptance gate" in r.json()["detail"]


# ---------------------------------------------------------------- prediction tracking ----------------------------------------------
FAKE_GRID = {"available": True, "generated_at_utc": "2026-12-22T10:00:00Z", "threshold": 0.2, "quantity": "satellite_thermal_detection_probability",
             "weather_source": "test", "model": {"model_version": "2.0.0", "known_limitations": ["test limitation"]},
             "cells": [{"cell_id": "r0c0", "predictions": [{"date": "2026-12-22", "probability": 0.1}, {"date": "2026-12-23", "probability": 0.3}]},
                       {"cell_id": "r0c1", "predictions": [{"date": "2026-12-22", "probability": None, "note": "insufficient weather history"},
                                                           {"date": "2026-12-23", "probability": 0.05}]}]}


def test_nilgiris_forecast_is_tracked_reproducible_and_unchanged(w, monkeypatch):
    from app.ml import inference_service as S
    svc = S.get_ml_service()
    monkeypatch.setattr(svc, "predict_grid", lambda: json.loads(json.dumps(FAKE_GRID)))
    r = w.c.get("/api/intel/nilgiris/forecast", headers=h(w.tok["observer"])).json()
    assert ENVELOPE_KEYS <= set(r) and r["kind"] == "prediction" and r["quantity"] == "satellite_thermal_detection_probability"
    assert r["data"] == FAKE_GRID  # engine payload passed through unchanged
    assert r["uncertainty"]["model"] and r["uncertainty"]["inputs"]["missing_predictions"] == 1
    rec = w.c.get(f"/api/intel/predictions/{r['prediction_record_id']}", headers=h(w.tok["observer"])).json()["data"]
    assert rec["status"] == "partial" and rec["missing_inputs"][0]["cell_id"] == "r0c1" and len(rec["input_hash"]) == 64
    assert rec["summary"]["values"]["r0c0"] == [0.1, 0.3] and rec["summary"]["distribution"]["n"] == 3
    # same engine run (cache) -> same record; reproducible input hash
    r2 = w.c.get("/api/intel/nilgiris/forecast", headers=h(w.tok["observer"])).json()
    assert r2["prediction_record_id"] == r["prediction_record_id"]
    # failure is tracked, not hidden
    def boom():
        raise RuntimeError("weather payload malformed")
    monkeypatch.setattr(svc, "predict_grid", boom)
    assert w.c.get("/api/intel/nilgiris/forecast", headers=h(w.tok["observer"])).status_code == 503
    hist = w.c.get("/api/intel/nilgiris/history", headers=h(w.tok["observer"])).json()["data"]
    assert hist[0]["status"] == "failed" and "malformed" in hist[0]["error"]
    mon = w.c.get("/api/intel/monitoring", headers=h(w.tok["observer"])).json()["data"]
    assert mon["engines"]["nilgiris"]["status_counts"]["failed"] >= 1 and mon["engines"]["nilgiris"]["failure_rate"] > 0


def test_point_forecast_outside_region_and_geometry(w, monkeypatch):
    from app.ml import inference_service as S
    monkeypatch.setattr(S.get_ml_service(), "predict_grid", lambda: json.loads(json.dumps({**FAKE_GRID, "generated_at_utc": "2026-12-22T11:00:00Z"})))
    assert w.c.get("/api/intel/nilgiris/forecast/point", headers=h(w.tok["observer"]), params={"lat": 20, "lon": 80}).status_code == 404
    r = w.c.get("/api/intel/nilgiris/forecast/point", headers=h(w.tok["observer"]), params={"lat": 11.1, "lon": 76.1}).json()
    assert r["data"]["cell_geometry"]["cell_id"] == "r0c0" and "28 km" in r["data"]["cell_geometry"]["precision"]


# ---------------------------------------------------------------- BLACKOUT integration ---------------------------------------------
def test_blackout_overview_keeps_cal01_blind_distinction(w):
    from app.competition.blackout import data as D
    if not D.raw_present():
        pytest.skip("competition data not extracted")
    r = w.c.get("/api/intel/blackout/overview", headers=h(w.tok["observer"])).json()
    ev = r["data"]["evaluation"]
    assert ev["CAL01"]["labelled"] and ev["CAL01"]["v1_vs_v2"]
    for b in ("BLIND01", "BLIND02"):
        assert ev[b]["evaluation"] is None and ev[b]["labelled"] is False
    assert "BLIND" not in json.dumps(r["data"]["directional_performance_cal01"] or {})
    assert "ASSUMED" in r["data"]["what_if"]["label"] and r["freshness"]["freshness"] == "static"
    assert len(r["data"]["wind_analysis"]["BLIND01"]) == 5


# ---------------------------------------------------------------- geospatial ------------------------------------------------------
def test_geospatial_utilities():
    from app.core.config import settings
    from app.intelligence import geo
    from app.ml.features import cell_for_point
    c = geo.blackout_cell("C2015")
    assert (c["row"], c["col"]) == (31, 31) and "latitude" not in c and geo.blackout_cell_at(c["x_centre_m"], c["y_centre_m"]) == "C2015"
    for bad in ("X1", "C9999", "C"):
        with pytest.raises(ValueError):
            geo.blackout_cell(bad)
    with pytest.raises(ValueError):
        geo.blackout_cell_at(7000, 10)
    box = settings.bbox_tuple
    for lat, lon in [(12.0, 77.0), (11.0, 76.0), (11.5, 76.5), (11.999, 76.251)]:  # includes the north-east edge
        assert geo.nilgiris_cell(lat, lon, box)["cell_id"] == cell_for_point(lat, lon, box)
    assert geo.nilgiris_cell(13, 78, box) is None
    assert abs(geo.haversine_km(11.0, 76.0, 12.0, 76.0) - 111.2) < 0.5
    with pytest.raises(ValueError):
        geo.parse_bbox("1,2,3")


# ---------------------------------------------------------------- contracts / auth / offline -------------------------------------
INTEL_GETS = ["/api/intel/catalog", "/api/intel/sources", "/api/intel/environment", "/api/intel/observations/thermal",
              "/api/intel/observations/history", "/api/intel/models", "/api/intel/predictions", "/api/intel/monitoring", "/api/intel/geo/layers",
              "/api/intel/nilgiris/status", "/api/intel/geo/blackout-cell/C0001"]


@pytest.mark.parametrize("path", INTEL_GETS)
def test_intel_contract_and_auth(w, path):
    assert w.c.get(path).status_code == 401
    r = w.c.get(path, headers=h(w.tok["observer"]))
    assert r.status_code == 200, r.text
    assert ENVELOPE_KEYS <= set(r.json())


def test_blackout_and_registry_work_offline(w, monkeypatch):
    real = socket.socket.connect
    attempts = []

    def guarded(self, address):
        host = address[0] if isinstance(address, tuple) else address
        if host not in ("127.0.0.1", "::1", "localhost"):
            attempts.append(host)
            raise OSError("network disabled")
        return real(self, address)
    monkeypatch.setattr(socket.socket, "connect", guarded)
    for path in ("/api/intel/blackout/overview", "/api/intel/models", "/api/intel/environment/blackout-terrain", "/api/blackout/BLIND02/54"):
        assert w.c.get(path, headers=h(w.tok["observer"])).status_code == 200, path
    assert attempts == []


def test_concurrent_registry_sync_does_not_fail(w):
    """Found in the browser walkthrough: dashboard panels trigger registry sync in parallel."""
    from concurrent.futures import ThreadPoolExecutor
    paths = ["/api/intel/models", "/api/intel/nilgiris/status", "/api/intel/blackout/overview", "/api/intel/models"] * 2
    with ThreadPoolExecutor(max_workers=8) as ex:
        codes = list(ex.map(lambda pth: w.c.get(pth, headers=h(w.tok["observer"])).status_code, paths))
    assert all(c in (200, 404) for c in codes) and 500 not in codes
