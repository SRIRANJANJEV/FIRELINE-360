"""End-to-end API tests with mocked external services."""
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import firms_service
from app.services.firms_service import FIRMSClient, FirmsFetchResult, parse_firms_csv
from app.services.weather_service import OpenMeteoClient, WeatherUnavailable
from tests.conftest import MODIS_CSV, VIIRS_CSV


def _recent(csv_text: str) -> str:
    today = datetime.utcnow().date().isoformat()
    return csv_text.replace("2026-12-20", today).replace("2026-12-21", today)


@pytest.fixture
def client(monkeypatch):
    def fake_fetch(self, source, bbox=None, day_range=1, start_date=None, use_cache=True):
        text = _recent(VIIRS_CSV if source.startswith("VIIRS") else MODIS_CSV)
        dets, skipped = parse_firms_csv(text, source, (76.0, 11.0, 77.0, 12.0))
        return FirmsFetchResult(source=source, ok=True, detections=dets, rows_skipped=skipped)

    def fake_current(self, lat, lon):
        return {"latitude": lat, "longitude": lon, "timestamp": datetime.utcnow().replace(second=0, microsecond=0),
                "temperature": 31.0, "humidity": 25.0, "wind_speed": 12.0, "wind_direction": 90.0,
                "precipitation": 0.0, "weather_code": 1, "description": "Mainly clear", "source": "Open-Meteo", "units": {}}

    monkeypatch.setattr(FIRMSClient, "fetch_area", fake_fetch)
    monkeypatch.setattr(OpenMeteoClient, "current", fake_current)
    with TestClient(app) as c:
        yield c


def test_ingest_is_deduplicated_and_live_route_not_shadowed(client):
    first = client.post("/api/fires/ingest?day_range=1").json()
    assert first["configured"] and first["all_ok"]
    assert first["inserted"] == 5  # 3 VIIRS in bbox + 2 MODIS
    second = client.post("/api/fires/ingest?day_range=1").json()
    assert second["inserted"] == 0
    assert sum(s["duplicates"] for s in second["sources"]) == 5

    live = client.get("/api/fires/live")
    assert live.status_code == 200, live.text  # previously shadowed by /fires/{fire_id}
    body = live.json()
    assert len(body["detections"]) == 5
    assert body["provenance"]["validation_status"].startswith("Unverified")
    assert client.get("/api/fires/realtime").status_code == 200

    fires = client.get("/api/fires").json()
    assert {f["confidence_level"] for f in fires} == {"low", "nominal", "high"}
    assert client.get(f"/api/fires/{fires[0]['id']}").status_code == 200
    assert client.get("/api/fires/999999").status_code == 404


def test_fire_stats_and_reports(client):
    client.post("/api/fires/ingest")
    stats = client.get("/api/fires/stats?days=7").json()
    assert stats["total_detections"] >= 5 and len(stats["daily"]) == 7
    report = client.get("/api/reports/summary?days=7").json()
    assert report["satellite_detections"]["count"] >= 5
    assert "not an official emergency notice" in report["disclaimer"]
    csv_resp = client.get("/api/reports/fires.csv?days=7")
    assert csv_resp.status_code == 200 and csv_resp.text.startswith("id,detection_time")


def test_weather_current_persists_and_failure_returns_503(client, monkeypatch):
    r = client.get("/api/weather/current")
    assert r.status_code == 200 and r.json()["temperature"] == 31.0
    assert len(client.get("/api/weather").json()) >= 1

    def boom(self, lat, lon):
        raise WeatherUnavailable("Open-Meteo request timed out after 20s")

    monkeypatch.setattr(OpenMeteoClient, "current", boom)
    r = client.get("/api/weather/current")
    assert r.status_code == 503


def test_risk_overview_separates_heuristic_and_ml(client):
    body = client.get("/api/risk/overview").json()
    h = body["heuristic_assessment"]
    assert h["assessment_type"] == "heuristic" and h["available"] and h["risk_level"] in {"Moderate", "High"}
    assert body["ml_status"]["model_loaded"] is False
    assert body["ml_status"]["reason_unavailable"]


def test_predict_returns_heuristic_only_and_validates_input(client):
    r = client.post("/api/risk/predict", json={"temperature": 36, "humidity": 15, "wind_speed": 35, "precipitation": 0})
    assert r.status_code == 200
    body = r.json()
    assert body["heuristic_assessment"]["risk_level"] == "Very High"
    assert body["ml_prediction"] is None
    assert client.post("/api/risk/predict", json={"temperature": 30, "humidity": 150, "wind_speed": 1, "precipitation": 0}).status_code == 422


def test_ml_forecast_reports_unavailable_without_model(client):
    body = client.get("/api/risk/ml-forecast").json()
    assert body["available"] is False and body["cells"] == []


def test_dashboard_summary_uses_stored_data_only(client):
    client.post("/api/fires/ingest")
    client.get("/api/weather/current")
    s = client.get("/api/dashboard/summary").json()
    assert s["detections"]["total_stored"] >= 5
    assert s["latest_weather"]["temperature"] == 31.0
    assert s["heuristic_assessment"]["assessment_type"] == "heuristic"
    assert s["ingestion"]["firms"]["last_success_utc"] is not None


def test_assistant_falls_back_to_grounded_data_only_answer(client):
    r = client.post("/api/assistant/chat", json={"query": "Any fires near Ooty?"})
    assert r.status_code == 200
    body = r.json()
    assert body["mode"] == "data_only"  # Ollama unreachable, cloud fallback disabled
    assert "unverified" in body["response"]
    assert "not an official warning" in body["disclaimer"]
    assert body["grounding"]["weather"]["temperature"] == 31.0


def test_firms_not_configured(monkeypatch):
    monkeypatch.setattr(type(firms_service.settings), "firms_configured", property(lambda self: False))
    r = FIRMSClient().fetch_area("MODIS_NRT", use_cache=False)
    assert not r.ok and "not configured" in r.error
