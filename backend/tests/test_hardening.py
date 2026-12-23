"""Release hardening: health/readiness semantics, security headers, error handling, API docs toggle, password work
factor + rehash, structured logs, backup/verify/restore, integrity, retention."""
import json
import logging
import shutil
import socket
import sqlite3
from contextlib import closing
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.version import VERSION
from tests.authutil import PW, World, h, login, make_user


@pytest.fixture(scope="module")
def w():
    from app.main import app
    with TestClient(app, raise_server_exceptions=False) as c:
        yield World(c, "hard")


def test_liveness_and_readiness(w, monkeypatch):
    r = w.c.get("/api/health")
    assert r.status_code == 200 and r.json()["status"] == "healthy" and r.json()["version"] == VERSION
    rd = w.c.get("/api/health/ready").json()
    assert rd["ready"] is True and rd["checks"]["database"]["status"] == "ok" and rd["checks"]["schema"]["status"] == "ok"
    assert rd["checks"]["nilgiris_model"]["critical"] is False  # degraded ML does not make the API unready
    from app.platform import migrations
    monkeypatch.setattr(migrations, "LATEST", 999)  # pretend an unapplied migration exists
    r = w.c.get("/api/health/ready")
    assert r.status_code == 503 and r.json()["checks"]["schema"]["status"] == "fail"


def test_security_headers_and_no_store(w):
    r = w.c.get("/api/health")
    for k in ("X-Content-Type-Options", "X-Frame-Options", "Referrer-Policy", "Content-Security-Policy", "X-Request-ID"):
        assert k in r.headers
    assert r.headers["Content-Security-Policy"].startswith("default-src 'none'")
    assert w.c.get("/api/auth/me", headers=h(w.tok["observer"])).headers.get("Cache-Control") == "no-store"


def test_unhandled_errors_are_generic_and_carry_request_id(w, monkeypatch):
    from app.api.routes import blackout
    def boom():
        raise RuntimeError("secret internal detail")
    monkeypatch.setattr(blackout.D, "load_checkpoints", boom)
    r = w.c.get("/api/blackout/scenarios", headers={**h(w.tok["observer"]), "X-Request-ID": "err-test-1"})
    assert r.status_code == 500 and r.json() == {"detail": "Internal server error", "request_id": "err-test-1"}
    assert "secret internal detail" not in r.text


def test_api_docs_can_be_disabled():
    import importlib

    from app.core.config import settings
    settings.expose_api_docs = False
    try:
        import app.main as m
        importlib.reload(m)
        with TestClient(m.app) as c:
            assert c.get("/docs").status_code == 404 and c.get("/openapi.json").status_code == 404
    finally:
        settings.expose_api_docs = True
        importlib.reload(m)


def test_password_work_factor_default_and_rehash_on_login(w, monkeypatch):
    from app.core.config import Settings, settings
    from app.platform.models import User
    from app.platform.security import needs_rehash
    assert Settings.model_fields["auth_scrypt_n"].default == 2 ** 17  # OWASP minimum in production
    uid = make_user(w.org, "rehash.me@alpha.test", "observer")  # hashed with the test-time cost (2^14)
    monkeypatch.setattr(settings, "auth_scrypt_n", 2 ** 15)
    from app.core.database import SessionLocal
    with SessionLocal() as db:
        assert needs_rehash(db.get(User, uid).password_hash)
    login(w.c, "rehash.me@alpha.test")
    with SessionLocal() as db:
        stored = db.get(User, uid).password_hash
    assert stored.split("$")[1] == str(2 ** 15) and not needs_rehash(stored)
    login(w.c, "rehash.me@alpha.test")  # the upgraded hash still verifies


def test_json_logs_carry_request_context(capsys):
    from app.core.observability import ContextFilter, JsonFormatter, request_id_var
    rec = logging.LogRecord("fireline.test", logging.INFO, __file__, 1, "hello %s", ("world",), None)
    tok = request_id_var.set("rid-123")
    try:
        ContextFilter().filter(rec)
    finally:
        request_id_var.reset(tok)
    out = json.loads(JsonFormatter().format(rec))
    assert out["msg"] == "hello world" and out["request_id"] == "rid-123" and out["level"] == "INFO"


# ---------------------------------------------------------------- backup / restore / integrity / retention -------------
@pytest.fixture()
def isolated_db(tmp_path, monkeypatch):
    """A private copy of the test database so restore never touches the shared one."""
    from app.platform import maintenance as M
    live = M.db_path()
    copy = tmp_path / "live.db"
    with closing(sqlite3.connect(live)) as s, closing(sqlite3.connect(copy)) as d:
        s.backup(d)
    monkeypatch.setattr(M, "db_path", lambda: copy)
    monkeypatch.setattr(M, "backup_dir", lambda: (tmp_path / "backups").mkdir(exist_ok=True) or tmp_path / "backups")
    return M, copy


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_backup_verify_and_detect_tampering(isolated_db):
    M, _ = isolated_db
    m = M.backup(label="test")
    assert m["verified"] and m["integrity"] == "ok" and m["schema_version"] >= 6 and len(m["sha256"]) == 64
    f = M.backup_dir() / m["file"]
    assert M.verify_backup(f)["ok"]
    tampered = f.with_name("tampered.db")
    shutil.copy(f, tampered)
    shutil.copy(f.with_suffix(".db.json"), tampered.with_suffix(".db.json"))
    with closing(sqlite3.connect(tampered)) as c:
        c.execute("DROP TRIGGER IF EXISTS audit_log_no_update")
        c.execute("UPDATE audit_log SET actor='forged' WHERE id=(SELECT min(id) FROM audit_log)")
        c.commit()
    v = M.verify_backup(tampered)
    assert not v["ok"] and any("checksum" in p for p in v["problems"])


def test_restore_refuses_while_running_and_restores_otherwise(isolated_db):
    M, live = isolated_db
    m = M.backup(label="before-change")
    f = M.backup_dir() / m["file"]
    with closing(sqlite3.connect(live)) as c:
        c.execute("INSERT INTO organisations (slug, name, kind, created_at, status) VALUES ('after-backup', 'After', 'other', '2026-12-22', 'active')")
        c.commit()
    busy = socket.socket()
    busy.bind(("127.0.0.1", 0))
    busy.listen(1)
    try:
        with pytest.raises(RuntimeError, match="still running"):
            M.restore(f, port=busy.getsockname()[1])
    finally:
        busy.close()
    r = M.restore(f, port=_free_port())
    assert r["integrity"] == "ok" and r["safety_backup"]
    with closing(sqlite3.connect(live)) as c:
        assert c.execute("SELECT count(*) FROM organisations WHERE slug='after-backup'").fetchone()[0] == 0
    assert (M.backup_dir() / r["safety_backup"]).exists()  # the pre-restore state is kept


def test_integrity_and_retention_policy(isolated_db):
    M, live = isolated_db
    assert M.integrity()["ok"]
    old = "2020-01-01 00:00:00"
    with closing(sqlite3.connect(live)) as c:
        c.execute("INSERT INTO ingestion_runs (dataset, source, started_at, ok) VALUES ('weather', 'test', ?, 1)", (old,))
        c.execute("INSERT INTO alerts (dedupe_key, type, severity, source, title, verification, occurrences, first_seen_at, last_seen_at) "
                  "VALUES ('old-test', 'data_staleness', 'warning', 't', 't', 'system', 1, ?, ?)", (old, old))
        c.commit()
        audit_before = c.execute("SELECT count(*) FROM audit_log").fetchone()[0]
    dry = M.retention(apply=False)
    assert dry["tables"]["ingestion_runs"]["matching"] >= 1 and dry["tables"]["alerts"]["matching"] >= 1
    with closing(sqlite3.connect(live)) as c:
        assert c.execute("SELECT count(*) FROM ingestion_runs WHERE started_at=?", (old,)).fetchone()[0] == 1  # dry run changed nothing
    M.retention(apply=True)
    with closing(sqlite3.connect(live)) as c:
        assert c.execute("SELECT count(*) FROM ingestion_runs WHERE started_at=?", (old,)).fetchone()[0] == 0
        assert c.execute("SELECT count(*) FROM audit_log").fetchone()[0] == audit_before  # audit is never pruned
    assert {t for t, *_ in M.RETENTION}.isdisjoint(M.PROTECTED_TABLES)


def test_cli_backup_and_integrity_exit_codes(isolated_db, capsys):
    from app.platform import cli
    assert cli.main(["backup", "--label", "cli"]) == 0
    assert cli.main(["restore", "x.db"]) == 1  # refuses without --yes
