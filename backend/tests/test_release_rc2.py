"""1.0.0-rc.2 hardening: public readiness hides internal detail, authenticated system status, security configuration
for platform admins only, Origin check on the cookie-authenticated refresh endpoint."""
import pytest
from fastapi.testclient import TestClient

from tests.authutil import PW, World, h


@pytest.fixture(scope="module")
def w():
    from app.main import app
    with TestClient(app, raise_server_exceptions=False) as c:
        yield World(c, "rc2")


def test_public_readiness_has_no_internal_detail(w):
    r = w.c.get("/api/health/ready")
    assert r.status_code == 200
    body = r.json()
    assert body["ready"] is True and set(body["checks"]["database"]) == {"status", "critical"}
    assert "MiB" not in r.text and "detail" not in r.text


def test_system_status_requires_engine_read(w):
    assert w.c.get("/api/system/status").status_code == 401
    r = w.c.get("/api/system/status", headers=h(w.tok["observer"]))
    assert r.status_code == 200
    b = r.json()
    assert b["checks"]["disk"]["detail"].endswith("MiB free")
    assert b["schema"]["applied"] == b["schema"]["latest"]
    assert set(b["ingestion"]) == {"firms", "weather"} and b["uptime_seconds"] >= 0
    assert "security" not in b  # observers do not see security configuration


def test_security_configuration_only_for_platform_admin(w):
    r = w.c.get("/api/system/status", headers=h(w.tok_super))
    sec = r.json()["security"]
    assert {"api_docs_exposed", "hsts_enabled", "auth_cookie_secure", "rate_limit_per_minute", "password_hash_cost_n"} <= set(sec)
    assert "TESTKEY0123456789" not in r.text  # never secrets
    for role in ("org_admin", "analyst", "field_operator"):
        assert "security" not in w.c.get("/api/system/status", headers=h(w.tok[role])).json()


def _refresh_cookie(w, email):
    r = w.c.post("/api/auth/login", json={"email": email, "password": PW})
    assert r.status_code == 200
    return r


def test_refresh_rejects_foreign_origin_and_accepts_own(w, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "allowed_origins", "http://localhost:5173,http://127.0.0.1:5173")
    _refresh_cookie(w, "analyst.rc2@alpha.test")
    bad = w.c.post("/api/auth/refresh", headers={"Origin": "https://evil.example"})
    assert bad.status_code == 403
    ok = w.c.post("/api/auth/refresh", headers={"Origin": "http://localhost:5173"})  # configured dev origin
    assert ok.status_code == 200 and ok.json()["access_token"]
    same = w.c.post("/api/auth/refresh", headers={"Origin": "http://testserver"})  # same host as the API
    assert same.status_code == 200
    no_origin = w.c.post("/api/auth/refresh")  # non-browser client
    assert no_origin.status_code == 200


def test_backup_status_reported_and_cli_exit_codes(w, tmp_path, monkeypatch):
    """rc.3 candidate: backup status in system status and `cli backup-status` (exit 3 when no recent verified backup)."""
    from app.platform import cli, maintenance as M
    monkeypatch.setattr(M, "backup_dir", lambda: tmp_path)
    b = w.c.get("/api/system/status", headers=h(w.tok["observer"])).json()["backups"]
    assert b["ok"] is False and b["verified"] == 0 and "backup_dir" not in b
    assert cli.main(["backup-status"]) == 3
    M.backup("test")
    st = M.backup_status()
    assert st["ok"] and st["verified"] == 1 and st["latest_verified"]["age_hours"] <= 0.1
    assert cli.main(["backup-status"]) == 0
    admin = w.c.get("/api/system/status", headers=h(w.tok_super)).json()["backups"]
    assert admin["ok"] and admin["latest_verified"]["file"].endswith(".test.db") and admin["backup_dir"] == str(tmp_path)
    obs = w.c.get("/api/system/status", headers=h(w.tok["observer"])).json()["backups"]
    assert obs["ok"] and "file" not in obs["latest_verified"]


def test_production_https_settings_take_effect(w, monkeypatch):
    """AUTH_COOKIE_SECURE and HSTS_ENABLED (production values) change the actual responses."""
    from app.core.config import settings
    monkeypatch.setattr(settings, "auth_cookie_secure", True)
    monkeypatch.setattr(settings, "hsts_enabled", True)
    r = w.c.post("/api/auth/login", json={"email": "observer.rc2@alpha.test", "password": PW})
    assert r.status_code == 200
    cookie = r.headers.get("set-cookie", "").lower()
    assert "secure" in cookie and "httponly" in cookie and "samesite=strict" in cookie and "path=/api/auth" in cookie
    assert r.headers.get("strict-transport-security", "").startswith("max-age=31536000")
    monkeypatch.setattr(settings, "auth_cookie_secure", False)
    monkeypatch.setattr(settings, "hsts_enabled", False)
    r2 = w.c.post("/api/auth/login", json={"email": "observer.rc2@alpha.test", "password": PW})
    assert "secure" not in r2.headers.get("set-cookie", "").lower().replace("samesite", "")
    assert "strict-transport-security" not in {k.lower() for k in r2.headers}


def test_uvicorn_access_log_disabled_and_server_logs_routed(w):
    """rc.3: no plain-text uvicorn access log (it would include query strings); server logs use the app handler."""
    import logging
    own = lambda lg: [x for x in lg.handlers if type(x).__name__ != "LogCaptureHandler"]  # ignore pytest's capture handlers
    access = logging.getLogger("uvicorn.access")
    assert access.disabled and not own(access) and access.propagate is False
    err = logging.getLogger("uvicorn.error")
    assert err.propagate is True and not own(err)


def test_file_permission_check_private_and_backup_signing(w, tmp_path, monkeypatch):
    """1.1.0-rc.1: file-permission self-check is not public; backup manifests can be HMAC-signed."""
    pub = w.c.get("/api/health/ready").json()
    assert "file_permissions" not in pub["checks"]
    st = w.c.get("/api/system/status", headers=h(w.tok["observer"])).json()
    assert st["checks"]["file_permissions"]["critical"] is False and st["checks"]["file_permissions"]["status"] in ("ok", "warn")
    sec = w.c.get("/api/system/status", headers=h(w.tok_super)).json()["security"]
    assert "items" in sec["file_permissions"] and sec["backup_signing"] is False

    import json as _json
    from app.core.config import settings
    from app.platform import maintenance as M
    monkeypatch.setattr(M, "backup_dir", lambda: tmp_path)
    monkeypatch.setattr(settings, "backup_signing_key", "test-signing-key-not-secret")
    m = M.backup("signed")
    assert m["hmac_sha256"] and M.verify_backup(tmp_path / m["file"])["ok"]
    # an attacker edits the manifest (e.g. after replacing the file and recomputing the checksum) without the key
    man_p = (tmp_path / m["file"]).with_suffix(".db.json")
    man = _json.loads(man_p.read_text()); man["row_counts"]["incidents"] = 999; man_p.write_text(_json.dumps(man))
    v = M.verify_backup(tmp_path / m["file"])
    assert not v["ok"] and any("signature invalid" in p for p in v["problems"])
    # unsigned manifest while a key is configured is rejected
    monkeypatch.setattr(settings, "backup_signing_key", "")
    m2 = M.backup("unsigned")
    monkeypatch.setattr(settings, "backup_signing_key", "test-signing-key-not-secret")
    assert any("not signed" in p for p in M.verify_backup(tmp_path / m2["file"])["problems"])
