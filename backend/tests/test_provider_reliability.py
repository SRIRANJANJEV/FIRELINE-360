"""Provider reliability: permanent vs transient failures, Retry-After handling, rate limits (no network: fake responses)."""
from email.utils import format_datetime
from datetime import datetime, timedelta, timezone

import pytest

from app.intelligence.ingestion import RetryExhausted, http_retryable, parse_retry_after, with_retry


class FakeResp:
    def __init__(self, status, text="", headers=None, json_body=None):
        self.status_code, self.text, self.headers, self._json = status, text, headers or {}, json_body

    def json(self):
        if self._json is None:
            raise ValueError("no json")
        return self._json


class FakeSession:
    def __init__(self, responses):
        self.responses, self.calls = list(responses), 0

    def get(self, *a, **k):
        self.calls += 1
        return self.responses.pop(0)


def test_http_classification():
    assert all(http_retryable(s) for s in (408, 429, 500, 502, 503, 504, None))
    assert not any(http_retryable(s) for s in (400, 401, 403, 404))


def test_parse_retry_after_seconds_and_http_date():
    assert parse_retry_after("17") == 17.0
    future = datetime.now(timezone.utc) + timedelta(seconds=30)
    assert 25 <= parse_retry_after(format_datetime(future, usegmt=True)) <= 31
    assert parse_retry_after("not a date") is None and parse_retry_after(None) is None


def test_with_retry_stops_on_permanent_and_honours_retry_after():
    sleeps = []

    class E(Exception):
        def __init__(self, retryable, ra=None):
            super().__init__("x")
            self.retryable, self.retry_after = retryable, ra

    calls = {"n": 0}

    def permanent():
        calls["n"] += 1
        raise E(False)
    with pytest.raises(RetryExhausted) as ex:
        with_retry(permanent, attempts=3, sleep=sleeps.append, classify=lambda e: (e.retryable, e.retry_after))
    assert calls["n"] == 1 and ex.value.attempts[0]["permanent"] is True and sleeps == []

    seq = [E(True, 30.0), None]

    def flaky():
        e = seq.pop(0)
        if e:
            raise e
        return "ok"
    result, log = with_retry(flaky, attempts=3, base_delay=1.0, sleep=sleeps.append, classify=lambda e: (e.retryable, e.retry_after))
    assert result == "ok" and sleeps == [30.0] and log[0]["retry_after_s"] == 30.0

    seq2 = [E(True, 9999.0), None]

    def capped():
        e = seq2.pop(0)
        if e:
            raise e
        return "ok"
    sleeps.clear()
    with_retry(capped, attempts=2, sleep=sleeps.append, classify=lambda e: (e.retryable, e.retry_after))
    assert sleeps == [60.0]  # Retry-After capped


def test_weather_client_classifies_rate_limit_and_bad_request():
    from app.services.weather_service import OpenMeteoClient, WeatherUnavailable
    c = OpenMeteoClient(session=FakeSession([FakeResp(429, headers={"Retry-After": "12"}, json_body={"reason": "Too many requests"})]))
    with pytest.raises(WeatherUnavailable) as e:
        c._get("https://example.invalid/forecast", {"a": 1}, cache_ttl=0)
    assert e.value.retryable and e.value.retry_after == 12.0 and e.value.status == 429
    c2 = OpenMeteoClient(session=FakeSession([FakeResp(400, json_body={"reason": "Parameter error"})]))
    with pytest.raises(WeatherUnavailable) as e2:
        c2._get("https://example.invalid/forecast", {"a": 2}, cache_ttl=0)
    assert e2.value.retryable is False and "Parameter error" in str(e2.value)
    c3 = OpenMeteoClient(session=FakeSession([FakeResp(200, text="<html>", json_body=None)]))
    with pytest.raises(WeatherUnavailable):
        c3._get("https://example.invalid/forecast", {"a": 3}, cache_ttl=0)


def test_firms_client_classifies_responses():
    from app.services.firms_service import FIRMSClient
    key_err = FIRMSClient(session=FakeSession([FakeResp(200, text="Invalid MAP_KEY.")])).fetch_area("VIIRS_NOAA20_NRT", use_cache=False)
    assert not key_err.ok and key_err.retryable is False and "TESTKEY" not in (key_err.error or "")
    limit = FIRMSClient(session=FakeSession([FakeResp(200, text="Exceeding allowed transaction limit.")])).fetch_area("VIIRS_NOAA20_NRT", use_cache=False)
    assert not limit.ok and limit.retryable and limit.retry_after == 60.0
    rl = FIRMSClient(session=FakeSession([FakeResp(429, text="slow down", headers={"Retry-After": "5"})])).fetch_area("VIIRS_NOAA20_NRT", use_cache=False)
    assert rl.status == 429 and rl.retryable and rl.retry_after == 5.0
    forbidden = FIRMSClient(session=FakeSession([FakeResp(403, text="forbidden")])).fetch_area("VIIRS_NOAA20_NRT", use_cache=False)
    assert forbidden.retryable is False
    unsupported = FIRMSClient(session=FakeSession([])).fetch_area("NOT_A_SOURCE")
    assert unsupported.retryable is False


def test_run_source_does_not_retry_permanent_firms_failure(monkeypatch):
    """An invalid key must not be hammered: one attempt, marked permanent, nothing stored as data."""
    from app.core.database import SessionLocal
    from app.intelligence import ingestion
    from app.services import ingestion_service

    calls = {"n": 0}

    def fake_ingest(db, day_range=1, sources=None, client=None):
        calls["n"] += 1
        return {"configured": True, "all_ok": False, "inserted": 0,
                "sources": [{"source": "VIIRS_NOAA20_NRT", "ok": False, "error": "FIRMS error response: Invalid MAP_KEY.", "retryable": False, "retry_after_s": None}]}
    monkeypatch.setattr(ingestion_service, "ingest_firms", fake_ingest)
    with SessionLocal() as db:
        out = ingestion.run_source(db, "nasa_firms_nrt", sleep=lambda s: None)
    assert out["ok"] is False and calls["n"] == 1 and out["attempts"][0]["permanent"] is True
