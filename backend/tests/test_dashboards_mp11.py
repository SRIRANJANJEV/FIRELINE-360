"""Master Prompt 11: ML Performance and System Health dashboards, server-side place search, no-fire claim filter.
External services are never contacted: every probe and the geocoder are replaced by fakes."""
import json

import pytest
from fastapi.testclient import TestClient

from tests.authutil import World, h


@pytest.fixture(scope="module")
def w():
    from app.main import app
    with TestClient(app, raise_server_exceptions=False) as c:
        yield World(c, "mp11")


@pytest.fixture()
def fake_probes(monkeypatch):
    from app.operations import system_health as S
    S._probe_cache.clear()
    state = {"firms": {"ok": True, "status_code": 200, "duration_ms": 120.0, "error": None, "quota": {"limit": 5000, "used": 3, "interval": "10 minutes"}},
             "open_meteo": {"ok": True, "status_code": 200, "duration_ms": 90.0, "error": None, "sample": {"time_utc": "x", "temperature_c": 20.0}},
             "ollama": {"ok": False, "status_code": None, "duration_ms": 5.0, "error": "Ollama not reachable at http://localhost:11434 (ConnectError)", "models": []}}
    monkeypatch.setattr(S, "probe_firms", lambda: dict(state["firms"]))
    monkeypatch.setattr(S, "probe_open_meteo", lambda: dict(state["open_meteo"]))
    monkeypatch.setattr(S, "probe_ollama", lambda: dict(state["ollama"]))
    yield state
    S._probe_cache.clear()


# ------------------------------------------------------------------------------------------------ ML performance
@pytest.fixture()
def served_model(monkeypatch):
    """The real served artifact, loaded read-only (the test config points the app at an empty temp model dir)."""
    from pathlib import Path
    from app.intelligence import ml_performance as P
    from app.ml.inference_service import MLInferenceService
    svc = MLInferenceService(model_dir=Path(__file__).resolve().parents[1] / "ml_models")
    monkeypatch.setattr(P, "get_ml_service", lambda: svc)
    return svc


def test_without_artifacts_every_metric_is_unavailable_not_zero(w):
    d = w.c.get("/api/intel/ml/performance", headers=h(w.tok["observer"])).json()["data"]
    for e in d["evaluations"]:
        if not e["available"]:
            assert e["reason"] and all(k not in e for k in ("pr_auc", "accuracy", "f1"))
    assert d["curves"] is None and d["curves_unavailable_reason"]


def test_ml_performance_labels_every_metric_and_never_invents(w, served_model):
    r = w.c.get("/api/intel/ml/performance", headers=h(w.tok["observer"]))
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    ev = {e["key"]: e for e in d["evaluations"]}
    assert set(ev) == {"training", "validation", "test", "climatology", "spatial", "field"}
    # training and field metrics are not available and carry a reason, never zeros
    for k in ("training", "field"):
        assert ev[k]["available"] is False and ev[k]["reason"] and "pr_auc" not in ev[k]
    assert "Insufficient evaluation data" in ev["field"]["reason"]
    # test metrics equal the stored metadata exactly
    meta = json.load(open("ml_models/wildfire_model_metadata.json"))
    assert ev["test"]["split"] == "temporal_holdout" and ev["test"]["pr_auc"] == meta["test_metrics"]["pr_auc"]
    cm = meta["test_metrics"]["confusion_matrix"]
    assert ev["test"]["accuracy"] == pytest.approx((cm["tn"] + cm["tp"]) / meta["test_metrics"]["n"])
    # spatial holdout reports ranking metrics only
    assert ev["spatial"]["split"] == "spatial_holdout" and ev["spatial"]["precision"] is None
    assert d["health"]["model_loaded"] and d["health"]["inference_check"]["ok"] and d["health"]["feature_schema_compatible"]


def test_ml_curves_belong_to_the_served_artifact(w, served_model):
    d = w.c.get("/api/intel/ml/performance", headers=h(w.tok["observer"])).json()["data"]
    c = d["curves"]
    assert c is not None, d["curves_unavailable_reason"]
    assert c["model_curves"]["pr_auc"] == pytest.approx(d["evaluations"][2]["pr_auc"])
    assert c["rows"] == d["evaluations"][2]["n"]
    assert sum(b["positives"] for b in c["score_distribution"]) == c["positives"]
    assert len(c["permutation_importance"]["features"]) == len(d["model"]["feature_columns"])


def test_ml_performance_requires_login(w):
    assert w.c.get("/api/intel/ml/performance").status_code == 401


# ------------------------------------------------------------------------------------------------ System health
def test_health_dashboard_statuses_come_from_checks(w, fake_probes):
    r = w.c.get("/api/system/health-dashboard", headers=h(w.tok["observer"]))
    assert r.status_code == 200, r.text
    d = r.json()
    comp = d["components"]
    assert set(comp) == {"application", "database", "authentication", "ml_inference", "blackout", "nasa_firms", "open_meteo", "ollama", "backups"}
    assert all(c["status"] in ("HEALTHY", "DEGRADED", "UNAVAILABLE", "UNKNOWN") for c in comp.values())
    assert comp["database"]["status"] == "HEALTHY" and comp["database"]["integrity"]["result"] == "ok"
    assert comp["ollama"]["status"] == "UNAVAILABLE"  # the probe failed: configuration alone never makes it healthy
    assert d["overall"] in ("DEGRADED", "UNAVAILABLE")
    assert {t["task"] for t in d["tasks"]} >= {"NASA FIRMS ingestion", "Open-Meteo ingestion", "Verified database backup"}


def test_health_dashboard_never_returns_the_firms_key(w, fake_probes, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "nasa_firms_map_key", "SECRETKEY1234567890abcdef")
    body = w.c.get("/api/system/health-dashboard?refresh=true", headers=h(w.tok["observer"])).text
    assert "SECRETKEY1234567890abcdef" not in body


def test_firms_probe_failure_is_unavailable_not_healthy(w, fake_probes, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "nasa_firms_map_key", "k" * 32)
    fake_probes["firms"] = {"ok": False, "status_code": 403, "duration_ms": 50.0, "error": "NASA FIRMS status check: key rejected (HTTP 403)"}
    d = w.c.get("/api/system/health-dashboard?refresh=true", headers=h(w.tok["observer"])).json()
    assert d["components"]["nasa_firms"]["status"] == "UNAVAILABLE"


def test_health_dashboard_requires_login(w):
    assert w.c.get("/api/system/health-dashboard").status_code == 401


# ------------------------------------------------------------------------------------------------ Place search
@pytest.mark.parametrize("q,name,inside", [("ooty", "Ooty (Udhagamandalam)", True), ("Coonoor", "Coonoor", True), ("kotagiri", "Kotagiri", True),
                                           ("salem", "Salem", False), ("chennai", "Chennai", False)])
def test_gazetteer_places_and_model_region(w, q, name, inside, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "geocoding_external_enabled", False)
    r = w.c.get("/api/intel/geo/search", params={"q": q}, headers=h(w.tok["observer"]))
    assert r.status_code == 200
    res = r.json()["data"]["results"]
    hit = next(x for x in res if x["name"] == name)
    assert isinstance(hit["lat"], float) and hit["in_model_region"] is inside and hit["source"] == "gazetteer"


def test_coordinates_and_external_numbers(monkeypatch):
    from app.intelligence import geocode
    r = geocode.search("11.41, 76.70", external=False)
    assert r["results"][0]["source"] == "coordinates" and r["results"][0]["in_model_region"]

    class Resp:  # Nominatim returns lat/lon as strings; the API must return numbers
        status_code = 200
        def json(self):
            return [{"name": "Madurai", "display_name": "Madurai, Tamil Nadu, India", "lat": "9.9252", "lon": "78.1198"}]
    geocode._cache.clear()
    monkeypatch.setattr(geocode.httpx, "get", lambda *a, **k: Resp())
    monkeypatch.setattr(geocode, "_last_call", 0.0)
    r = geocode.search("madurai", external=True)
    m = r["results"][0]
    assert m["source"] == "openstreetmap" and m["lat"] == 9.9252 and isinstance(m["lon"], float) and m["in_model_region"] is False


def test_external_geocoder_failure_is_reported(monkeypatch):
    from app.intelligence import geocode

    def boom(*a, **k):
        raise geocode.httpx.ConnectError("down")
    geocode._cache.clear()
    monkeypatch.setattr(geocode.httpx, "get", boom)
    r = geocode.search("somewhere-unknown", external=True)
    assert r["results"] == [] and "unreachable" in r["external"]["error"]


# ------------------------------------------------------------------------------------------------ Assistant safety
def test_no_confirmed_wildfire_claims_are_removed_but_detection_statements_kept():
    from app.services.ai_safety import sanitize_answer
    out, removed = sanitize_answer("No fire detections were stored in the last 7 days. There are no confirmed wildfires based on NASA FIRMS data.")
    assert "no confirmed wildfires" not in out and "No fire detections" in out
    assert removed["removed_fire_status_claims"]
