from datetime import datetime

import requests

from app.services.firms_service import FIRMSClient, parse_firms_csv
from tests.conftest import MODIS_CSV, VIIRS_CSV

BBOX = (76.0, 11.0, 77.0, 12.0)


class FakeResp:
    def __init__(self, status, text):
        self.status_code, self.text = status, text


class FakeSession:
    def __init__(self, resp=None, exc=None):
        self.resp, self.exc, self.urls = resp, exc, []

    def get(self, url, timeout=None):
        self.urls.append(url)
        if self.exc:
            raise self.exc
        return self.resp


def test_parse_viirs_keeps_letter_confidence_and_real_timestamp():
    dets, skipped = parse_firms_csv(VIIRS_CSV, "VIIRS_NOAA20_NRT", BBOX)
    assert len(dets) == 3  # out-of-bbox row and missing-latitude row skipped
    assert skipped == 2
    d = dets[0]
    assert d.detection_time == datetime(2026, 12, 20, 8, 12)
    assert d.confidence_raw == "n" and d.confidence_level == "nominal" and d.confidence is None
    assert d.brightness_temperature == 331.5 and d.frp == 4.2 and d.daynight == "D"
    assert {x.confidence_level for x in dets} == {"nominal", "high", "low"}


def test_parse_modis_numeric_confidence_and_short_acq_time():
    dets, _ = parse_firms_csv(MODIS_CSV, "MODIS_NRT", BBOX)
    assert dets[0].detection_time == datetime(2026, 12, 21, 5, 30)  # "530" -> 05:30, not "now"
    assert dets[0].confidence == 85 and dets[0].confidence_level == "high"
    assert dets[1].confidence_level == "low"


def test_fetch_reports_plaintext_error_with_http_200():
    client = FIRMSClient(session=FakeSession(FakeResp(200, "Invalid MAP_KEY.")))
    r = client.fetch_area("MODIS_NRT", use_cache=False)
    assert not r.ok and "Invalid MAP_KEY" in r.error and r.detections == []


def test_errors_never_contain_the_map_key():
    client = FIRMSClient(session=FakeSession(FakeResp(500, "failure for TESTKEY0123456789")))
    r = client.fetch_area("MODIS_NRT", use_cache=False)
    assert not r.ok and "TESTKEY0123456789" not in r.error
    client = FIRMSClient(session=FakeSession(exc=requests.ConnectionError("https://x/api/area/csv/TESTKEY0123456789/...")))
    r = client.fetch_area("MODIS_NRT", use_cache=False)
    assert not r.ok and "TESTKEY0123456789" not in r.error


def test_timeout_and_invalid_inputs():
    r = FIRMSClient(session=FakeSession(exc=requests.Timeout())).fetch_area("MODIS_NRT", use_cache=False)
    assert not r.ok and "timed out" in r.error
    assert not FIRMSClient().fetch_area("NOT_A_SOURCE").ok
    assert not FIRMSClient().fetch_area("MODIS_NRT", day_range=9).ok


def test_cache_returns_same_result_without_new_request():
    sess = FakeSession(FakeResp(200, MODIS_CSV))
    client = FIRMSClient(session=sess)
    a = client.fetch_area("MODIS_NRT", bbox="76.0,11.0,77.0,12.0", day_range=2)
    b = client.fetch_area("MODIS_NRT", bbox="76.0,11.0,77.0,12.0", day_range=2)
    assert a.ok and b.ok and b.from_cache and len(sess.urls) == 1
