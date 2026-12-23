"""Regression tests for the races found by the 1.1.0-rc.1 concurrency test: duplicate offline notes and a 500 when two
first requests create notification preferences at the same time. Uniqueness is now enforced by the database."""
import sqlite3
import threading

import pytest
from fastapi.testclient import TestClient

from tests.authutil import World, h


@pytest.fixture(scope="module")
def w():
    from app.main import app
    with TestClient(app, raise_server_exceptions=False) as c:
        yield World(c, "race")


def test_insert_ignore_is_atomic_for_preferences(w):
    from app.core.database import SessionLocal
    from app.core.upsert import insert_ignore
    from app.operations.alerts import _prefs
    from app.operations.models import NotificationPreference
    uid = w.users["observer"]
    with SessionLocal() as a, SessionLocal() as b:
        p1 = _prefs(a, uid); a.commit()          # first request creates the row
        assert insert_ignore(b, NotificationPreference.__table__, {"user_id": uid, "min_severity": "info", "muted_types": "[]"}, ["user_id"]) is False
        p2 = _prefs(b, uid); b.commit()          # the "late" request must not fail
        assert p1.user_id == p2.user_id == uid


def test_client_ref_unique_in_database_and_add_event_idempotent(w):
    from app.core.database import SessionLocal, engine
    r = w.c.post("/api/incidents", headers=h(w.tok["analyst"]), json={"title": "Race test", "status": "reported", "source": "manual"})
    iid = r.json()["id"]
    body = {"note": "offline note", "kind": "note", "client_ref": "dev1-0001"}
    ids = {w.c.post(f"/api/incidents/{iid}/notes", headers=h(w.tok["analyst"]), json=body).json()["id"] for _ in range(3)}
    assert len(ids) == 1
    # the database itself refuses a second row with the same (incident_id, client_ref)
    with engine.begin() as c, pytest.raises(Exception):
        c.exec_driver_sql("INSERT INTO incident_events (incident_id, kind, note, actor, created_at, client_ref) "
                          "VALUES (?, 'note', 'dup', 'x', CURRENT_TIMESTAMP, 'dev1-0001')", (iid,))
    # threads racing on the same client_ref still produce exactly one event and one audit entry
    results = []
    def post():
        results.append(w.c.post(f"/api/incidents/{iid}/notes", headers=h(w.tok["analyst"]),
                                json={"note": "race", "kind": "note", "client_ref": "dev1-0002"}).status_code)
    ts = [threading.Thread(target=post) for _ in range(8)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert all(s == 201 for s in results)
    d = w.c.get(f"/api/incidents/{iid}", headers=h(w.tok["analyst"])).json()
    assert sum(1 for e in d["events"] if e.get("client_ref") == "dev1-0002") == 1


def test_migration_8_keeps_and_rekeys_preexisting_duplicates(tmp_path):
    from sqlalchemy import create_engine
    from app.platform.migrations import _client_ref_unique
    db = tmp_path / "dups.db"
    with sqlite3.connect(db) as c:
        c.execute("CREATE TABLE incident_events (id INTEGER PRIMARY KEY, incident_id INTEGER, kind TEXT, note TEXT, actor TEXT, "
                  "created_at TEXT, client_ref TEXT)")
        c.executemany("INSERT INTO incident_events (incident_id, kind, note, actor, created_at, client_ref) VALUES (1,'note',?, 'a', 'now', ?)",
                      [("first", "r1"), ("second copy", "r1"), ("third copy", "r1"), ("other", "r2"), ("no ref", None)])
    eng = create_engine(f"sqlite:///{db.as_posix()}")
    _client_ref_unique(eng, None)
    with sqlite3.connect(db) as c:
        rows = c.execute("SELECT id, note, client_ref FROM incident_events ORDER BY id").fetchall()
    assert len(rows) == 5  # nothing deleted
    assert rows[0][2] == "r1" and rows[1][2] == "r1#dup2" and rows[2][2] == "r1#dup3" and rows[3][2] == "r2" and rows[4][2] is None
    eng.dispose()
