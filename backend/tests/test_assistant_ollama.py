"""Assistant behaviour against a simulated Ollama server (no real model or network)."""
import httpx
import pytest

from app.core.config import settings
from app.core.database import SessionLocal, init_db
from app.services.ai_assistant_service import AIAssistantService

CTX = {
    "weather": {"temperature": 24.3, "humidity": 53, "wind_speed": 5.2, "precipitation": 0.0, "timestamp_utc": "2026-12-22T10:15:00Z"},
    "heuristic_risk": {"risk_level": "Low"},
    "satellite_detections_7d": {"count": 0, "high_confidence": 0, "latest": []},
    "ml": {"available": False, "reason_unavailable": "test"},
}


class FakeResp:
    def __init__(self, status, data):
        self.status_code, self._data = status, data

    def json(self):
        return self._data


def make_client(get_resp=None, post_resp=None, post_exc=None, sent=None):
    class FakeAsyncClient:
        def __init__(self, *a, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url):
            if isinstance(get_resp, Exception):
                raise get_resp
            return get_resp

        async def post(self, url, json=None, headers=None):
            if sent is not None:
                sent.append(json)
            if post_exc:
                raise post_exc
            return post_resp

    return FakeAsyncClient


@pytest.fixture
def service(monkeypatch):
    init_db()
    db = SessionLocal()
    svc = AIAssistantService(db)
    monkeypatch.setattr(svc, "gather_context", lambda: CTX)
    monkeypatch.setattr(settings, "ollama_model_name", "qwen3:8b")
    yield svc
    db.close()


TAGS_OK = FakeResp(200, {"models": [{"name": "qwen3:8b"}]})


async def test_ollama_unreachable_gives_data_only_with_reason(service, monkeypatch):
    monkeypatch.setattr(httpx, "AsyncClient", make_client(get_resp=httpx.ConnectError("refused")))
    r = await service.answer("Any fires?")
    assert r["mode"] == "data_only" and "not reachable" in r["ollama_unavailable_reason"]
    assert "24.3" in r["response"] and "0 (0 high confidence)" in r["response"]


async def test_model_not_installed(service, monkeypatch):
    monkeypatch.setattr(httpx, "AsyncClient", make_client(get_resp=FakeResp(200, {"models": [{"name": "deepseek-r1:8b"}]})))
    r = await service.answer("Any fires?")
    assert r["mode"] == "data_only" and "ollama pull qwen3:8b" in r["ollama_unavailable_reason"]


async def test_timeout_falls_back(service, monkeypatch):
    monkeypatch.setattr(httpx, "AsyncClient", make_client(get_resp=TAGS_OK, post_exc=httpx.ReadTimeout("slow")))
    r = await service.answer("Any fires?")
    assert r["mode"] == "data_only" and "did not answer" in r["ollama_unavailable_reason"]


async def test_successful_answer_strips_thinking_and_limits_resources(service, monkeypatch):
    sent = []
    reply = FakeResp(200, {"message": {"content": "<think>internal</think>No detections were stored in the last 7 days."}})
    monkeypatch.setattr(httpx, "AsyncClient", make_client(get_resp=TAGS_OK, post_resp=reply, sent=sent))
    r = await service.answer("Any fires?")
    assert r["mode"] == "ollama" and r["model"] == "qwen3:8b"
    assert r["response"] == "No detections were stored in the last 7 days."
    payload = sent[0]
    assert payload["think"] is False and payload["stream"] is False
    assert payload["options"]["num_ctx"] == 4096 and payload["options"]["num_predict"] == 512
    assert '"count":0' in payload["messages"][1]["content"]  # grounding data is sent to the model
    assert "ONLY the JSON platform data" in payload["messages"][0]["content"]


def test_cloud_fallback_off_by_default_and_key_loaded_without_exposure():
    assert settings.ai_fallback_usable is False
    assert settings.firms_configured is True
    assert "TESTKEY0123456789" not in repr(settings.model_dump(exclude={"nasa_firms_map_key", "ai_fallback_api_key"}))


async def test_grounding_check_rejects_invented_numbers_and_removes_no_fire_claims(service, monkeypatch):
    reply = FakeResp(200, {"message": {"content": "No confirmed wildfires are burning near Ooty. Probability is 12.8%."}})
    monkeypatch.setattr(httpx, "AsyncClient", make_client(get_resp=TAGS_OK, post_resp=reply))
    r = await service.answer("Any fires near Ooty?")
    assert r["mode"] == "data_only"
    assert r["grounding_check"]["unsupported_numbers"] == ["12.8"]
    assert "rejected by grounding check" in r["ollama_unavailable_reason"]

    reply = FakeResp(200, {"message": {"content": "No wildfires are burning. Temperature is 24.3 °C and humidity 53%."}})
    monkeypatch.setattr(httpx, "AsyncClient", make_client(get_resp=TAGS_OK, post_resp=reply))
    r = await service.answer("Conditions?")
    assert r["mode"] == "ollama" and "burning" not in r["response"]
    assert r["grounding_check"]["removed_fire_status_claims"] and r["grounding_check"]["passed"]


def test_place_lookup_is_deterministic(service):
    service._grid_cells = {"r1c3": {"2026-12-22": 0.0085, "2026-12-23": 0.0156}}
    places = service.places_in_question("Fire risk near Coonoor and Ooty?")
    assert places["Coonoor"]["grid_cell"] == "r1c3"
    assert places["Coonoor"]["ml_detection_probability_by_utc_date"]["2026-12-23"] == 0.0156
    assert places["Ooty (Udhagamandalam)"]["grid_cell"] == "r1c2"
    assert "ml_detection_probability_by_utc_date" not in places["Ooty (Udhagamandalam)"]
