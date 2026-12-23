"""Platform layer: migrations, engine registry, request IDs, incident lifecycle with RBAC, audit chain."""
import sqlite3

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from tests.authutil import PW, World, h


@pytest.fixture(scope="module")
def w():
    from app.main import app
    with TestClient(app) as c:
        yield World(c, "plat")


def test_migrations_upgrade_v3_database_preserving_data(tmp_path):
    """A schema-v3 database (Prompt 1) with legacy rows, a v3 incident status, a v3 role and audit rows upgrades cleanly."""
    from app.platform.migrations import LATEST, applied_versions, run_migrations
    from app.platform.services import verify_audit_chain
    db = tmp_path / "v3.db"
    con = sqlite3.connect(db)
    con.executescript("""
        CREATE TABLE fire_events (id INTEGER PRIMARY KEY, latitude REAL);
        INSERT INTO fire_events (latitude) VALUES (11.1), (11.2);
        CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, name VARCHAR(120) NOT NULL, applied_at DATETIME NOT NULL);
        INSERT INTO schema_migrations VALUES (1,'a','2026-12-22 10:00:00'),(2,'b','2026-12-22 10:00:00'),(3,'c','2026-12-22 10:00:00');
        CREATE TABLE organisations (id INTEGER PRIMARY KEY, slug VARCHAR(60) UNIQUE NOT NULL, name VARCHAR(200) NOT NULL,
            kind VARCHAR(40) NOT NULL, created_at DATETIME NOT NULL);
        INSERT INTO organisations VALUES (1,'local','Local','other','2026-12-22 10:00:00');
        CREATE TABLE users (id INTEGER PRIMARY KEY, organisation_id INTEGER NOT NULL, email VARCHAR(254) NOT NULL, display_name VARCHAR(200) NOT NULL,
            role VARCHAR(30) NOT NULL, is_active INTEGER NOT NULL, created_at DATETIME NOT NULL);
        INSERT INTO users VALUES (1,1,'Old@Example.org','Old','viewer',1,'2026-12-22 10:00:00');
        CREATE TABLE incidents (id INTEGER PRIMARY KEY, organisation_id INTEGER NOT NULL, title VARCHAR(200) NOT NULL, status VARCHAR(20) NOT NULL,
            severity VARCHAR(20) NOT NULL, latitude FLOAT, longitude FLOAT, description TEXT, source VARCHAR(60) NOT NULL, source_ref VARCHAR(120),
            created_by VARCHAR(120) NOT NULL, created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL);
        INSERT INTO incidents VALUES (1,1,'Old incident','verifying','low',NULL,NULL,NULL,'manual',NULL,'local-dev','2026-12-22 10:00:00','2026-12-22 10:00:00');
        CREATE TABLE incident_events (id INTEGER PRIMARY KEY, incident_id INTEGER NOT NULL, kind VARCHAR(30) NOT NULL, from_status VARCHAR(20),
            to_status VARCHAR(20), note TEXT, actor VARCHAR(120) NOT NULL, created_at DATETIME NOT NULL);
        CREATE TABLE audit_log (id INTEGER PRIMARY KEY, at DATETIME NOT NULL, actor VARCHAR(120) NOT NULL, action VARCHAR(60) NOT NULL,
            entity VARCHAR(60) NOT NULL, entity_id VARCHAR(60), request_id VARCHAR(64), detail TEXT);
        INSERT INTO audit_log VALUES (1,'2026-12-22 10:00:00.000000','local-dev','incident.create','incident','1',NULL,NULL);
        CREATE TABLE prediction_records (id INTEGER PRIMARY KEY, created_at DATETIME NOT NULL, engine VARCHAR(40) NOT NULL,
            model_version VARCHAR(60) NOT NULL, quantity VARCHAR(80) NOT NULL, subject VARCHAR(120) NOT NULL, input_hash VARCHAR(64),
            output TEXT NOT NULL, request_id VARCHAR(64));
    """)
    con.commit(); con.close()
    eng = create_engine(f"sqlite:///{db.as_posix()}")
    r = run_migrations(eng)
    assert r["applied"] == [4, 5, 6, 7, 8] and r["backup"]  # v7 field verification, v8 client_ref uniqueness (1.1.0-rc.1)
    assert applied_versions(eng) == set(range(1, LATEST + 1))
    con = sqlite3.connect(db)
    assert con.execute("SELECT count(*) FROM fire_events").fetchone()[0] == 2
    assert con.execute("SELECT status, public_id FROM incidents").fetchone() == ("under_investigation", "INC-2026-000001")
    assert con.execute("SELECT role, status, email FROM users").fetchone() == ("observer", "pending", "old@example.org")
    with pytest.raises(sqlite3.DatabaseError):
        con.execute("UPDATE audit_log SET actor='x'")
    con.close()
    from sqlalchemy.orm import Session
    with Session(eng) as s:
        assert verify_audit_chain(s)["valid"]
    assert run_migrations(eng)["applied"] == []
    eng.dispose()


def test_platform_info_requires_login_and_reports_engines(w):
    assert w.c.get("/api/platform/info").status_code == 401
    r = w.c.get("/api/platform/info", headers=h(w.tok["observer"]))
    assert r.status_code == 200 and r.headers["X-Request-ID"]
    d = r.json()
    assert {e["key"] for e in d["engines"]} == {"nilgiris", "blackout"} and d["schema"]["up_to_date"] and "Not certified" in d["disclaimer"]
    assert w.c.get("/api/platform/config", headers=h(w.tok["org_admin"])).status_code == 403
    assert w.c.get("/api/platform/config", headers=h(w.tok_super)).json()["auth_engine_reads_public"] in (True, False)


def test_request_id_is_propagated_when_safe(w):
    assert w.c.get("/api/health", headers={"X-Request-ID": "abc-123"}).headers["X-Request-ID"] == "abc-123"
    assert w.c.get("/api/health", headers={"X-Request-ID": "bad id\n<x>"}).headers["X-Request-ID"] != "bad id\n<x>"


def test_full_incident_lifecycle_with_roles_evidence_timeline_and_audit(w):
    c, t = w.c, w.tok
    r = c.post("/api/incidents", headers=h(t["field_operator"], "req-life-1"),
               json={"title": "Smoke column near ridge", "status": "reported", "severity": "moderate", "latitude": 11.3, "longitude": 76.6,
                     "location_name": "Avalanche ridge", "observation_time": "2026-12-22T09:30:00Z", "source": "field_report"})
    assert r.status_code == 201, r.text
    inc = r.json()
    iid = inc["id"]
    assert inc["public_id"].startswith("INC-") and inc["status"] == "reported" and inc["observation_time"].endswith("Z")
    # analyst triages, cannot confirm
    assert c.post(f"/api/incidents/{iid}/status", headers=h(t["analyst"]), json={"status": "under_investigation"}).status_code == 200
    assert c.post(f"/api/incidents/{iid}/status", headers=h(t["analyst"]), json={"status": "confirmed", "note": "x"}).status_code == 403
    # evidence: satellite detection is evidence only; status unchanged
    assert c.post(f"/api/incidents/{iid}/evidence", headers=h(t["analyst"]),
                  json={"kind": "satellite_detection", "reference": "FIRMS VIIRS_NOAA20_NRT 2026-12-22 08:12 11.30,76.60"}).status_code == 201
    assert c.get(f"/api/incidents/{iid}", headers=h(t["analyst"])).json()["incident"]["status"] == "under_investigation"
    # org admin confirms (note required), assigns operator
    assert c.post(f"/api/incidents/{iid}/status", headers=h(t["org_admin"]), json={"status": "confirmed"}).status_code == 409
    r = c.post(f"/api/incidents/{iid}/status", headers=h(t["org_admin"]), json={"status": "confirmed", "note": "Ground team visual confirmation"})
    assert r.status_code == 200 and r.json()["confirmed_by_user_id"] == w.users["org_admin"]
    assert c.post(f"/api/incidents/{iid}/assign", headers=h(t["org_admin"]), json={"responsible_user_id": w.users["field_operator"]}).status_code == 200
    # operator (assigned) runs operations
    assert c.post(f"/api/incidents/{iid}/status", headers=h(t["field_operator"]), json={"status": "active_response"}).status_code == 200
    assert c.post(f"/api/incidents/{iid}/resources", headers=h(t["field_operator"]), json={"resource": "Engine 4", "action": "on_scene"}).status_code == 201
    assert c.post(f"/api/incidents/{iid}/notes", headers=h(t["field_operator"]), json={"note": "Flank held at road", "kind": "field_observation"}).status_code == 201
    assert c.post(f"/api/incidents/{iid}/status", headers=h(t["field_operator"]), json={"status": "monitoring"}).status_code == 200
    assert c.post(f"/api/incidents/{iid}/status", headers=h(t["field_operator"]), json={"status": "resolved"}).status_code == 403
    assert c.post(f"/api/incidents/{iid}/status", headers=h(t["org_admin"]), json={"status": "resolved"}).status_code == 200
    assert c.post(f"/api/incidents/{iid}/status", headers=h(t["org_admin"]), json={"status": "archived"}).status_code == 200
    assert c.post(f"/api/incidents/{iid}/status", headers=h(t["org_admin"]), json={"status": "reported"}).status_code == 409
    d = c.get(f"/api/incidents/{iid}", headers=h(t["observer"])).json()
    kinds = [e["kind"] for e in d["events"]]
    assert kinds[0] == "created" and {"status_change", "evidence", "assignment", "resource", "field_observation"} <= set(kinds)
    assert d["allowed_transitions"] == [] and d["evidence"][0]["kind"] == "satellite_detection"
    acts = {a["action"] for a in c.get("/api/audit", headers=h(t["org_admin"]), params={"entity": "incident", "limit": 200}).json()
            if a["entity_id"] == inc["public_id"]}
    assert {"incident.create", "incident.status", "incident.evidence", "incident.assign", "resource.assignment", "incident.field_observation"} <= acts


def test_incident_validation_and_creation_rules(w):
    t = w.tok["analyst"]
    assert w.c.post("/api/incidents", headers=h(t), json={"title": "x"}).status_code == 422
    assert w.c.post("/api/incidents", headers=h(t), json={"title": "valid title", "latitude": 95}).status_code == 422
    assert w.c.post("/api/incidents", headers=h(t), json={"title": "valid title", "status": "confirmed"}).status_code == 422
    r = w.c.post("/api/incidents", headers=h(t), json={"title": "Model alert", "source": "engine_alert"})
    assert r.status_code == 201 and r.json()["status"] == "draft"


def test_no_code_path_confirms_incidents_automatically():
    """Only services.change_status may set 'confirmed', and it requires incidents.confirm + a human note."""
    import pathlib
    import re
    root = pathlib.Path(__file__).resolve().parents[1] / "app"
    assign = re.compile(r"\.confirmed_by_user_id\b[^\n=]*=(?!=)")
    literal = re.compile(r"\.status\s*=\s*[\"']confirmed[\"']")
    hits = [p.name for p in root.rglob("*.py") for txt in [p.read_text(encoding="utf-8")] if assign.search(txt) or literal.search(txt)]
    assert hits == ["services.py"]
    from app.platform import services
    import inspect
    assert assign.search(inspect.getsource(services.change_status))  # the only place, behind the permission + note checks


def test_writes_can_be_disabled(w, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "platform_writes_enabled", False)
    assert w.c.post("/api/incidents", headers=h(w.tok["org_admin"]), json={"title": "blocked write"}).status_code == 403
    assert w.c.get("/api/incidents", headers=h(w.tok["org_admin"])).status_code == 200


def test_prediction_record_has_provenance_and_registry_is_read_only():
    import inspect

    from sqlalchemy.orm import Session

    from app.core.database import engine
    from app.platform import engines
    from app.platform.services import record_prediction
    with Session(engine) as db:
        p = record_prediction(db, "nilgiris", "2.0.0", "q", "lat=1,lon=2", {"lat": 1}, {"p": 0.1})
        db.flush()
        assert len(p.input_hash) == 64
        db.rollback()
    src = inspect.getsource(engines)
    for forbidden in ("train_", ".fit(", "joblib.dump", "pipeline.run", "write_text"):
        assert forbidden not in src
