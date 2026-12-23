"""Operations: resource registry + assignments + recommendations, alerts (dedupe, verification labels, visibility,
receipts, preferences), reports (all types and formats, no fabrication), field sync (conflicts, idempotency), env series."""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from tests.authutil import World, h


@pytest.fixture(scope="module")
def w():
    from app.main import app
    with TestClient(app) as c:
        yield World(c, "ops")


def _db():
    from app.core.database import SessionLocal
    return SessionLocal()


def _incident(w, title="Ops incident", lat=11.40, lon=76.70, confirm=True):
    c, t = w.c, w.tok
    inc = c.post("/api/incidents", headers=h(t["analyst"]), json={"title": title, "status": "reported", "latitude": lat, "longitude": lon}).json()
    if confirm:
        c.post(f"/api/incidents/{inc['id']}/status", headers=h(t["analyst"]), json={"status": "under_investigation"})
        c.post(f"/api/incidents/{inc['id']}/status", headers=h(t["org_admin"]), json={"status": "confirmed", "note": "Ground visual confirmation"})
    return inc


# ---------------------------------------------------------------- resources ------------------------------------------------------
def test_resource_directory_permissions_and_isolation(w):
    c, t = w.c, w.tok
    body = {"name": "Engine 7", "kind": "engine", "capacity_value": 4000, "capacity_unit": "litres", "speed_kmh": 40, "latitude": 11.42, "longitude": 76.71}
    assert c.post("/api/resources", headers=h(t["analyst"]), json=body).status_code == 403
    r = c.post("/api/resources", headers=h(t["org_admin"]), json=body)
    assert r.status_code == 201 and r.json()["location_updated_at"].endswith("Z")
    assert c.post("/api/resources", headers=h(t["org_admin"]), json=body).status_code == 409
    assert c.post("/api/resources", headers=h(t["org_admin"]), json={**body, "name": "Half", "longitude": None}).status_code == 422
    rid = r.json()["id"]
    assert any(x["id"] == rid for x in c.get("/api/resources", headers=h(t["observer"])).json())
    assert c.get(f"/api/resources/{rid}", headers=h(w.tok_b["org_admin"])).status_code == 404
    assert all(x["organisation_id"] == w.org_b for x in c.get("/api/resources", headers=h(w.tok_b["observer"])).json())
    assert c.post(f"/api/resources/{rid}", headers=h(t["field_operator"]), json={"status": "out_of_service"}).status_code == 403


def test_recommendations_are_suggestions_and_assignments_are_human(w):
    c, t = w.c, w.tok
    near = c.post("/api/resources", headers=h(t["org_admin"]), json={"name": "Crew Near", "kind": "crew", "speed_kmh": 30, "latitude": 11.41, "longitude": 76.70}).json()
    far = c.post("/api/resources", headers=h(t["org_admin"]), json={"name": "Crew Far", "kind": "crew", "latitude": 11.9, "longitude": 76.95}).json()
    nowhere = c.post("/api/resources", headers=h(t["org_admin"]), json={"name": "Crew Unknown", "kind": "crew"}).json()
    inc = _incident(w)
    rec = c.get(f"/api/incidents/{inc['id']}/resource-recommendations", headers=h(t["analyst"]), params={"limit": 20}).json()
    assert rec["kind"] == "recommendation" and rec["decision_required"] is True
    ids = [x["resource_id"] for x in rec["candidates"]]
    assert ids.index(near["id"]) < ids.index(far["id"]) < ids.index(nowhere["id"])
    cn = next(x for x in rec["candidates"] if x["resource_id"] == near["id"])
    assert cn["distance_km"] < 2 and cn["travel_minutes_estimate"] is not None
    assert next(x for x in rec["candidates"] if x["resource_id"] == far["id"])["travel_minutes_estimate"] is None  # no speed: no estimate
    assert c.get(f"/api/incidents/{inc['id']}/assignments", headers=h(t["analyst"])).json() == []  # recommending assigned nothing
    # human assignment, lifecycle, conflicts
    assert c.post(f"/api/incidents/{inc['id']}/assignments", headers=h(t["analyst"]), json={"resource_id": near["id"]}).status_code == 403
    a = c.post(f"/api/incidents/{inc['id']}/assignments", headers=h(t["org_admin"]), json={"resource_id": near["id"], "recommendation": cn})
    assert a.status_code == 201 and a.json()["decision"] == "human" and a.json()["recommendation"]["resource_id"] == near["id"]
    aid = a.json()["id"]
    assert c.post(f"/api/incidents/{inc['id']}/assignments", headers=h(t["org_admin"]), json={"resource_id": near["id"]}).status_code == 409
    assert c.get(f"/api/resources/{near['id']}", headers=h(t["observer"])).json()["status"] == "assigned"
    assert c.post(f"/api/assignments/{aid}/status", headers=h(t["org_admin"]), json={"status": "on_scene"}).json()["status"] == "on_scene"
    assert c.post(f"/api/assignments/{aid}/status", headers=h(t["org_admin"]), json={"status": "en_route"}).status_code == 409
    assert c.post(f"/api/resources/{near['id']}", headers=h(t["org_admin"]), json={"status": "available"}).status_code == 409
    assert c.post(f"/api/assignments/{aid}/status", headers=h(t["org_admin"]), json={"status": "released"}).json()["closed_at"]
    det = c.get(f"/api/resources/{near['id']}", headers=h(t["observer"])).json()
    assert det["status"] == "available" and det["assignment_history"][0]["incident_public_id"] == inc["public_id"]
    kinds = [e["kind"] for e in c.get(f"/api/incidents/{inc['id']}", headers=h(t["analyst"])).json()["events"]]
    assert kinds.count("resource") == 3
    draft = c.post("/api/incidents", headers=h(t["analyst"]), json={"title": "Draft only"}).json()
    assert c.post(f"/api/incidents/{draft['id']}/assignments", headers=h(t["org_admin"]), json={"resource_id": far["id"]}).status_code == 409


def test_field_operator_updates_only_their_incident_resources(w):
    c, t = w.c, w.tok
    res = c.post("/api/resources", headers=h(t["org_admin"]), json={"name": "Engine FO", "kind": "engine"}).json()
    inc = _incident(w, "Operator incident")
    c.post(f"/api/incidents/{inc['id']}/assign", headers=h(t["org_admin"]), json={"responsible_user_id": w.users["field_operator"]})
    assert c.post(f"/api/incidents/{inc['id']}/assignments", headers=h(t["field_operator"]), json={"resource_id": res["id"]}).status_code == 201
    r = c.post(f"/api/resources/{res['id']}", headers=h(t["field_operator"]), json={"latitude": 11.5, "longitude": 76.8, "location_source": "field_report"})
    assert r.status_code == 200 and r.json()["location_source"] == "field_report"
    assert c.post(f"/api/resources/{res['id']}", headers=h(t["field_operator"]), json={"name": "rename"}).status_code == 403


# ---------------------------------------------------------------- alerts ---------------------------------------------------------
def test_satellite_alerts_are_deduplicated_and_never_confirmed(w):
    from app.models.fire_event import FireEvent
    from app.platform.timeutil import utcnow
    c = w.c
    with _db() as db:
        ids = []
        for k in range(3):  # three detections in the same ~5 km cluster
            fe = FireEvent(latitude=11.701 + k * 0.001, longitude=76.301, detection_time=utcnow() - timedelta(hours=1 + k), source="VIIRS_NOAA21_NRT",
                           satellite="N21", instrument="VIIRS", satellite_source="VIIRS (N21)", confidence_level="high", confidence_raw="h")
            db.add(fe)
            db.flush()
            ids.append(fe.id)
        db.commit()
    try:
        c.post("/api/alerts/refresh", headers=h(w.tok["observer"]))
        c.post("/api/alerts/refresh", headers=h(w.tok["observer"]))  # repeated refresh: no duplicates
        al = [a for a in c.get("/api/alerts", headers=h(w.tok["observer"]), params={"type": "thermal_detection"}).json()["alerts"]
              if any(f"fire_event:{i}" in (a["related_ref"] or []) for i in ids)]
        assert len(al) == 1 and al[0]["occurrences"] == 3
        assert al[0]["severity"] == "advisory" and al[0]["verification"] == "unverified_observation" and "not a confirmed fire" in al[0]["message"]
        assert any(a["id"] == al[0]["id"] for a in c.get("/api/alerts", headers=h(w.tok_b["observer"])).json()["alerts"])  # platform-wide
    finally:
        with _db() as db:
            db.query(FireEvent).filter(FireEvent.id.in_(ids)).delete(synchronize_session=False)
            db.commit()


def test_incident_alerts_visibility_receipts_and_preferences(w):
    c, t = w.c, w.tok
    inc = _incident(w, "Alerted incident")
    al = c.get("/api/alerts", headers=h(t["observer"]), params={"type": "incident_status"}).json()["alerts"]
    mine = [a for a in al if a["incident_id"] == inc["id"]]
    conf = next(a for a in mine if "confirmed" in a["title"])
    assert conf["verification"] == "human_confirmed" and conf["severity"] == "warning"
    assert not any(a["incident_id"] == inc["id"] for a in c.get("/api/alerts", headers=h(w.tok_b["observer"])).json()["alerts"])
    assert c.post(f"/api/alerts/{conf['id']}/read", headers=h(w.tok_b["observer"])).status_code == 404
    assert c.post(f"/api/alerts/{conf['id']}/acknowledge", headers=h(t["observer"]), json={"note": "seen"}).json()["acknowledged_at"]
    assert c.post(f"/api/alerts/{conf['id']}/read", headers=h(t["analyst"])).json()["acknowledged_at"] is None  # receipts are per user
    # assignment alert only for the assignee
    c.post(f"/api/incidents/{inc['id']}/assign", headers=h(t["org_admin"]), json={"responsible_user_id": w.users["field_operator"]})
    a_fo = c.get("/api/alerts", headers=h(t["field_operator"]), params={"type": "incident_assignment"}).json()["alerts"]
    assert any(a["incident_id"] == inc["id"] for a in a_fo)
    assert not any(a["incident_id"] == inc["id"] for a in c.get("/api/alerts", headers=h(t["observer"]), params={"type": "incident_assignment"}).json()["alerts"])
    # preferences
    assert c.post("/api/alerts/preferences", headers=h(t["observer"]), json={"min_severity": "critical", "muted_types": ["incident_status"]}).status_code == 200
    assert c.get("/api/alerts", headers=h(t["observer"]), params={"type": "incident_status"}).json()["alerts"] == []
    assert c.get("/api/alerts/preferences", headers=h(t["observer"])).json()["min_severity"] == "critical"
    c.post("/api/alerts/preferences", headers=h(t["observer"]), json={"min_severity": "info", "muted_types": []})
    assert c.post("/api/alerts/read-all", headers=h(t["observer"])).json()["marked_read"] >= 0
    assert c.get("/api/alerts").status_code == 401


# ---------------------------------------------------------------- field sync -----------------------------------------------------
def test_offline_conflicts_and_idempotent_notes(w):
    c, t = w.c, w.tok
    inc = _incident(w, "Field sync")
    c.post(f"/api/incidents/{inc['id']}/assign", headers=h(t["org_admin"]), json={"responsible_user_id": w.users["field_operator"]})
    fo = h(t["field_operator"])
    note = {"note": "Smoke visible from road", "kind": "field_observation", "client_ref": "dev1-0001"}
    n1 = c.post(f"/api/incidents/{inc['id']}/notes", headers=fo, json=note).json()
    n2 = c.post(f"/api/incidents/{inc['id']}/notes", headers=fo, json=note).json()  # retried after reconnect
    assert n1["id"] == n2["id"] and n1["client_ref"] == "dev1-0001"
    assert c.post(f"/api/incidents/{inc['id']}/notes", headers=fo, json={**note, "client_ref": "bad ref!"}).status_code == 422
    # someone else moved it while the device was offline
    c.post(f"/api/incidents/{inc['id']}/status", headers=h(t["org_admin"]), json={"status": "active_response"})
    r = c.post(f"/api/incidents/{inc['id']}/status", headers=fo, json={"status": "active_response", "expected_status": "confirmed"})
    assert r.status_code == 409 and r.json()["detail"]["conflict"] is True and "active_response" in r.json()["detail"]["message"]
    assert c.post(f"/api/incidents/{inc['id']}/status", headers=fo, json={"status": "monitoring", "expected_status": "active_response"}).status_code == 200


# ---------------------------------------------------------------- reports --------------------------------------------------------
def test_reports_all_types_formats_and_no_fabrication(w):
    c, t = w.c, w.tok
    cat = {x["type"]: x for x in c.get("/api/reports/catalog", headers=h(t["observer"])).json()}
    assert set(cat) == {"incident", "environment", "risk", "simulation", "resources", "historical"}
    inc = _incident(w, "Report incident")
    r = c.get("/api/reports/generate/incident", headers=h(t["analyst"]), params={"incident_id": inc["id"]}).json()
    assert r["generated_at"].endswith("Z") and r["sources"] and r["limitations"] and r["sections"][0]["heading"] == "Incident"
    assert any(row[0] == "ID" and row[1] == inc["public_id"] for row in r["sections"][0]["table"]["rows"])
    assert c.get("/api/reports/generate/incident", headers=h(w.tok_b["analyst"]), params={"incident_id": inc["id"]}).status_code == 404
    csv_r = c.get("/api/reports/generate/incident", headers=h(t["analyst"]), params={"incident_id": inc["id"], "format": "csv"})
    assert csv_r.headers["content-type"].startswith("text/csv") and "# limitation" in csv_r.text and "attachment" in csv_r.headers["content-disposition"]
    html_r = c.get("/api/reports/generate/incident", headers=h(t["analyst"]), params={"incident_id": inc["id"], "format": "html"})
    assert "<h1>" in html_r.text and "Limitations" in html_r.text
    c.post(f"/api/incidents/{inc['id']}/notes", headers=h(t["analyst"]), json={"note": "<script>alert(1)</script>"})
    assert "<script>alert(1)" not in c.get("/api/reports/generate/incident", headers=h(t["analyst"]), params={"incident_id": inc["id"], "format": "html"}).text
    # risk with no recorded forecast -> 404, not invented
    from app.platform.models import PredictionRecord
    with _db() as db:
        has_runs = db.query(PredictionRecord).filter(PredictionRecord.engine == "nilgiris", PredictionRecord.status.in_(["ok", "partial"])).count()
    rr = c.get("/api/reports/generate/risk", headers=h(t["analyst"]))
    assert rr.status_code == (200 if has_runs else 404)
    assert c.get("/api/reports/generate/resources", headers=h(w.tok_b["observer"])).status_code in (403, 404)
    assert c.get("/api/reports/generate/resources", headers=h(t["observer"])).status_code in (200, 404)
    sim = c.get("/api/reports/generate/simulation", headers=h(t["analyst"]), params={"scenario": "BLIND02"})
    if sim.status_code == 200:
        assert any("Not evaluated" in (s.get("text") or "") for s in sim.json()["sections"])
    assert c.get("/api/reports/generate/bogus", headers=h(t["analyst"])).status_code == 404
    assert c.get("/api/reports/generate/incident", headers=h(t["analyst"])).status_code == 422
    acts = [a["action"] for a in c.get("/api/audit", headers=h(t["org_admin"]), params={"action": "report."}).json()]
    assert "report.generate" in acts


def test_environment_series_keeps_gaps(w):
    from app.intelligence.ingestion import ingest_observations
    from app.platform.timeutil import utcnow
    with _db() as db:
        base = utcnow() - timedelta(hours=3)
        ingest_observations(db, "station_series", [
            {"station_id": "S1", "variable": "temperature", "value": v, "unit": "C", "observed_at": (base + timedelta(hours=k)).isoformat(),
             "latitude": 11.4, "longitude": 76.7} for k, v in enumerate([20.5, None, 22.0])], organisation_id=w.org)
        db.commit()
    r = w.c.get("/api/intel/environment/series", headers=h(w.tok["observer"]), params={"variable": "temperature", "source": "sensor", "station_id": "S1"}).json()
    assert [p["value"] for p in r["data"]["points"]] == [20.5, None, 22.0] and r["data"]["points"][1]["status"] == "missing"
    assert w.c.get("/api/intel/environment/series", headers=h(w.tok["observer"]), params={"variable": "fuel", "source": "weather"}).status_code == 400


def test_weather_wind_is_converted_from_stored_kmh(w):
    from app.models.weather import WeatherObservation
    from app.platform.timeutil import utcnow
    with _db() as db:
        o = WeatherObservation(latitude=11.401, longitude=76.701, timestamp=utcnow() - timedelta(minutes=5), temperature=24.0, humidity=50.0,
                               wind_speed=36.0, wind_direction=270.0, precipitation=0.0)
        db.add(o)
        db.commit()
        oid = o.id
    try:
        e = w.c.get("/api/intel/environment", headers=h(w.tok["observer"]), params={"lat": 11.401, "lon": 76.701, "radius_km": 1}).json()
        assert e["data"]["weather"]["variables"]["wind_speed"] == {"value": 10.0, "unit": "m/s", "status": "valid"}  # 36 km/h
        s = w.c.get("/api/intel/environment/series", headers=h(w.tok["observer"]), params={"variable": "wind_speed", "days": 1}).json()
        assert s["data"]["unit"] == "m/s" and 10.0 in [p["value"] for p in s["data"]["points"]]
    finally:
        with _db() as db:
            db.query(WeatherObservation).filter_by(id=oid).delete()
            db.commit()
