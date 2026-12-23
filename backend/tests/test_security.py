"""Security tests: unauthenticated access, invalid/expired tokens, refresh rotation and reuse, cross-organisation isolation,
role escalation, restricted operations, password handling, lockout, account lifecycle, audit integrity."""
import sqlite3
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from tests.authutil import PW, World, h, login, make_user


@pytest.fixture(scope="module")
def w():
    from app.main import app
    with TestClient(app) as c:
        yield World(c, "sec")


def _db():
    from app.core.database import SessionLocal
    return SessionLocal()


# ---------------------------------------------------------------- unauthenticated / invalid / expired --------------------------
PROTECTED = [("get", "/api/incidents"), ("get", "/api/users"), ("get", "/api/audit"), ("get", "/api/platform/info"), ("get", "/api/auth/me"),
             ("get", "/api/orgs"), ("get", "/api/roles"), ("post", "/api/incidents"), ("post", "/api/users"), ("post", "/api/orgs")]


@pytest.mark.parametrize("method,path", PROTECTED)
def test_unauthenticated_requests_are_rejected(w, method, path):
    r = getattr(w.c, method)(path, **({"json": {}} if method == "post" else {}))
    assert r.status_code == 401 and r.headers.get("WWW-Authenticate") == "Bearer"


def test_engine_reads_require_login_by_default(w, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "auth_engine_reads_public", False)
    for path in ("/api/fires/recent", "/api/blackout/status", "/api/risk/ml-forecast", "/api/reports/summary", "/api/dashboard/summary"):
        assert w.c.get(path).status_code == 401, path
    assert w.c.get("/api/blackout/status", headers=h(w.tok["observer"])).status_code == 200
    assert w.c.post("/api/assistant/chat", json={"query": "hi"}, headers=h(w.tok["observer"])).status_code == 403  # no assistant.use
    assert w.c.get("/api/health").status_code == 200  # liveness stays public


def test_report_generation_is_audited(w, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "auth_engine_reads_public", False)
    assert w.c.get("/api/reports/summary", headers=h(w.tok["analyst"])).status_code == 200
    a = w.c.get("/api/audit", headers=h(w.tok["org_admin"]), params={"action": "report.generate"}).json()
    assert a and a[0]["actor_user_id"] == w.users["analyst"]


@pytest.mark.parametrize("header", ["Bearer not-a-real-token-xxxxxxxxxxxxxxxx", "Bearer ", "Basic abc", "bearer"])
def test_invalid_tokens_are_rejected(w, header):
    assert w.c.get("/api/auth/me", headers={"Authorization": header}).status_code == 401


def test_expired_access_token_is_rejected_and_refresh_rotates(w):
    from app.platform.models import AuthSession
    from app.platform.security import token_digest
    from app.platform.timeutil import utcnow
    r = w.c.post("/api/auth/login", json={"email": f"analyst.sec@alpha.test", "password": PW, "include_refresh_in_body": True})
    access, refresh = r.json()["access_token"], r.json()["refresh_token"]
    assert "fireline_refresh" in r.headers.get("set-cookie", "") and "HttpOnly" in r.headers["set-cookie"]
    with _db() as db:
        s = db.query(AuthSession).filter_by(access_hash=token_digest(access)).one()
        s.access_expires_at = utcnow() - timedelta(seconds=1)
        db.commit()
    r = w.c.get("/api/auth/me", headers=h(access))
    assert r.status_code == 401 and "expired" in r.json()["detail"].lower()
    r2 = w.c.post("/api/auth/refresh", json={"refresh_token": refresh})
    assert r2.status_code == 200
    new_access, new_refresh = r2.json()["access_token"], r2.json()["refresh_token"]
    assert new_refresh != refresh and w.c.get("/api/auth/me", headers=h(new_access)).status_code == 200
    # reuse of the rotated-out refresh token revokes the whole session
    assert w.c.post("/api/auth/refresh", json={"refresh_token": refresh}).status_code == 401
    assert w.c.get("/api/auth/me", headers=h(new_access)).status_code == 401
    assert w.c.post("/api/auth/refresh", json={"refresh_token": new_refresh}).status_code == 401


def test_expired_refresh_token_is_rejected(w):
    from app.platform.models import AuthSession
    from app.platform.security import token_digest
    from app.platform.timeutil import utcnow
    r = w.c.post("/api/auth/login", json={"email": "observer.sec@alpha.test", "password": PW, "include_refresh_in_body": True})
    with _db() as db:
        s = db.query(AuthSession).filter_by(refresh_hash=token_digest(r.json()["refresh_token"])).one()
        s.refresh_expires_at = utcnow() - timedelta(seconds=1)
        db.commit()
    assert w.c.post("/api/auth/refresh", json={"refresh_token": r.json()["refresh_token"]}).status_code == 401


def test_logout_revokes_the_session(w):
    t = login(w.c, "observer.sec@beta.test")
    assert w.c.post("/api/auth/logout", headers=h(t)).status_code == 200
    assert w.c.get("/api/auth/me", headers=h(t)).status_code == 401


# ---------------------------------------------------------------- cross-organisation isolation ----------------------------------
def test_cross_organisation_data_is_invisible(w):
    c = w.c
    inc = c.post("/api/incidents", headers=h(w.tok["analyst"]), json={"title": "Alpha-only incident", "status": "reported"}).json()
    # beta users cannot see, list, modify or annotate alpha's incident: 404 (no enumeration)
    for role in ("org_admin", "analyst", "observer"):
        assert c.get(f"/api/incidents/{inc['id']}", headers=h(w.tok_b[role])).status_code == 404
        assert inc["id"] not in [i["id"] for i in c.get("/api/incidents", headers=h(w.tok_b[role])).json()]
    assert c.post(f"/api/incidents/{inc['id']}/status", headers=h(w.tok_b["org_admin"]), json={"status": "under_investigation"}).status_code == 404
    assert c.post(f"/api/incidents/{inc['id']}/notes", headers=h(w.tok_b["org_admin"]), json={"note": "x"}).status_code == 404
    # users and orgs
    assert c.get(f"/api/users/{w.users['analyst']}", headers=h(w.tok_b["org_admin"])).status_code == 404
    assert all(u["organisation_id"] == w.org_b for u in c.get("/api/users", headers=h(w.tok_b["org_admin"])).json())
    assert c.post(f"/api/users/{w.users['analyst']}/role", headers=h(w.tok_b["org_admin"]), json={"role": "observer"}).status_code == 404
    assert c.get(f"/api/orgs/{w.org}", headers=h(w.tok_b["org_admin"])).status_code == 404
    assert c.post(f"/api/orgs/{w.org}", headers=h(w.tok_b["org_admin"]), json={"name": "hijack"}).status_code == 404
    assert [o["id"] for o in c.get("/api/orgs", headers=h(w.tok_b["org_admin"])).json()] == [w.org_b]
    # cannot assign an incident to a user of another organisation
    assert c.post(f"/api/incidents/{inc['id']}/assign", headers=h(w.tok["org_admin"]),
                  json={"responsible_user_id": w.users_b["field_operator"]}).status_code == 409
    # audit is scoped
    assert all(a["organisation_id"] == w.org_b for a in c.get("/api/audit", headers=h(w.tok_b["org_admin"]), params={"limit": 500}).json())
    # super admin sees across organisations
    assert c.get(f"/api/incidents/{inc['id']}", headers=h(w.tok_super)).status_code == 200


def test_field_operator_sees_only_own_or_assigned_incidents(w):
    c = w.c
    other = c.post("/api/incidents", headers=h(w.tok["analyst"]), json={"title": "Not assigned to operator"}).json()
    assert c.get(f"/api/incidents/{other['id']}", headers=h(w.tok["field_operator"])).status_code == 404
    c.post(f"/api/incidents/{other['id']}/assign", headers=h(w.tok["org_admin"]), json={"responsible_user_id": w.users["field_operator"]})
    assert c.get(f"/api/incidents/{other['id']}", headers=h(w.tok["field_operator"])).status_code == 200


# ---------------------------------------------------------------- role escalation / restricted operations -----------------------
def test_role_escalation_is_blocked(w):
    c, t = w.c, w.tok
    assert c.post("/api/users", headers=h(t["org_admin"]), json={"email": "x1@alpha.test", "display_name": "X1", "role": "super_admin"}).status_code == 403
    assert c.post("/api/users", headers=h(t["analyst"]), json={"email": "x2@alpha.test", "display_name": "X2", "role": "observer"}).status_code == 403
    assert c.post(f"/api/users/{w.users['org_admin']}/role", headers=h(t["org_admin"]), json={"role": "super_admin"}).status_code == 403  # self
    peer = make_user(w.org, "peer.admin@alpha.test", "org_admin")
    assert c.post(f"/api/users/{peer}/role", headers=h(t["org_admin"]), json={"role": "observer"}).status_code == 403  # equal rank
    assert c.post(f"/api/users/{w.users['analyst']}/role", headers=h(t["analyst"]), json={"role": "org_admin"}).status_code == 403
    assert c.post("/api/orgs", headers=h(t["org_admin"]), json={"slug": "rogue", "name": "Rogue"}).status_code == 403
    assert c.post(f"/api/orgs/{w.org}/status", headers=h(t["org_admin"]), json={"status": "suspended"}).status_code == 403
    assert c.get("/api/audit/verify", headers=h(t["org_admin"])).status_code == 403
    assert c.get("/api/audit", headers=h(t["analyst"])).status_code == 403


def test_role_change_takes_effect_and_revokes_sessions(w):
    uid = make_user(w.org, "promote.me@alpha.test", "observer")
    tok = login(w.c, "promote.me@alpha.test")
    assert w.c.post("/api/incidents", headers=h(tok), json={"title": "observer tries"}).status_code == 403
    assert w.c.post(f"/api/users/{uid}/role", headers=h(w.tok["org_admin"]), json={"role": "analyst"}).status_code == 200
    assert w.c.get("/api/auth/me", headers=h(tok)).status_code == 401  # old session revoked
    tok2 = login(w.c, "promote.me@alpha.test")
    assert w.c.post("/api/incidents", headers=h(tok2), json={"title": "analyst now"}).status_code == 201


def test_restricted_incident_operations(w):
    c, t = w.c, w.tok
    assert c.post("/api/incidents", headers=h(t["observer"]), json={"title": "observer write"}).status_code == 403
    inc = c.post("/api/incidents", headers=h(t["analyst"]), json={"title": "Restricted ops", "status": "reported"}).json()
    assert c.post(f"/api/incidents/{inc['id']}/notes", headers=h(t["observer"]), json={"note": "x"}).status_code == 403
    assert c.post(f"/api/incidents/{inc['id']}/assign", headers=h(t["analyst"]), json={"responsible_user_id": None}).status_code == 403
    c.post(f"/api/incidents/{inc['id']}/status", headers=h(t["analyst"]), json={"status": "under_investigation"})
    for role in ("analyst", "observer"):
        assert c.post(f"/api/incidents/{inc['id']}/status", headers=h(t[role]), json={"status": "confirmed", "note": "n"}).status_code == 403
    assert c.post(f"/api/incidents/{inc['id']}/resources", headers=h(t["analyst"]), json={"resource": "E1", "action": "assigned"}).status_code == 403


# ---------------------------------------------------------------- passwords / lockout / account lifecycle ------------------------
def test_passwords_are_hashed_never_returned_and_policy_enforced(w):
    from app.platform.models import User
    from app.platform.security import check_password_policy, PasswordPolicyError, verify_password
    with _db() as db:
        u = db.get(User, w.users["analyst"])
        assert u.password_hash.startswith("scrypt$") and PW not in u.password_hash and verify_password(PW, u.password_hash)
    me = w.c.get("/api/auth/me", headers=h(w.tok["analyst"])).text
    assert "password" not in me.lower() and "scrypt" not in me
    for weak in ("short1!", "alllowercaseletters", "NoDigitsOrSymbolsHere"):
        with pytest.raises(PasswordPolicyError):
            check_password_policy(weak)
    audit_text = w.c.get("/api/audit", headers=h(w.tok_super), params={"limit": 1000}).text
    assert PW not in audit_text


def test_login_failures_are_generic_and_lock_the_account(w):
    make_user(w.org, "lock.me@alpha.test", "observer")
    bad = [w.c.post("/api/auth/login", json={"email": "lock.me@alpha.test", "password": "Wrong-Password-123!"}) for _ in range(5)]
    unknown = w.c.post("/api/auth/login", json={"email": "nobody@alpha.test", "password": "Wrong-Password-123!"})
    assert all(r.status_code == 401 for r in bad) and unknown.status_code == 401 and bad[0].json() == unknown.json()
    r = w.c.post("/api/auth/login", json={"email": "lock.me@alpha.test", "password": PW})
    assert r.status_code == 423  # locked even with the correct password
    acts = [a["action"] for a in w.c.get("/api/audit", headers=h(w.tok["org_admin"]), params={"action": "auth.", "limit": 100}).json()]
    assert "auth.lockout" in acts


def test_activation_reset_and_password_change_flows(w):
    c = w.c
    r = c.post("/api/users", headers=h(w.tok["org_admin"]), json={"email": "new.analyst@alpha.test", "display_name": "New Analyst", "role": "analyst"})
    assert r.status_code == 201
    uid, token = r.json()["user"]["id"], r.json()["activation_token"]
    assert r.json()["user"]["status"] == "pending"
    assert c.post("/api/auth/login", json={"email": "new.analyst@alpha.test", "password": PW}).status_code == 401
    assert c.post("/api/auth/activate", json={"token": token, "password": "weakpass"}).status_code == 422
    assert c.post("/api/auth/activate", json={"token": token, "password": PW}).status_code == 200
    assert c.post("/api/auth/activate", json={"token": token, "password": PW}).status_code == 400  # single use
    t1 = login(c, "new.analyst@alpha.test")
    t2 = login(c, "new.analyst@alpha.test")
    new_pw = "Changed-Passw0rd-2026"
    assert c.post("/api/auth/me/password", headers=h(t1), json={"current_password": "wrong", "new_password": new_pw}).status_code == 400
    assert c.post("/api/auth/me/password", headers=h(t1), json={"current_password": PW, "new_password": new_pw}).status_code == 200
    assert c.get("/api/auth/me", headers=h(t2)).status_code == 401 and c.get("/api/auth/me", headers=h(t1)).status_code == 200
    rt = c.post(f"/api/users/{uid}/reset-token", headers=h(w.tok["org_admin"])).json()
    assert rt["purpose"] == "reset"
    assert c.post("/api/auth/reset", json={"token": rt["token"], "password": "Reset-Passw0rd-2026"}).status_code == 200
    assert c.get("/api/auth/me", headers=h(t1)).status_code == 401  # reset revokes all sessions
    login(c, "new.analyst@alpha.test", "Reset-Passw0rd-2026")
    assert c.post("/api/auth/forgot", json={"email": "nobody@x.test"}).json() == c.post("/api/auth/forgot", json={"email": "new.analyst@alpha.test"}).json()


def test_deactivation_and_org_suspension_block_access(w):
    c = w.c
    uid = make_user(w.org, "deact.me@alpha.test", "analyst")
    tok = login(c, "deact.me@alpha.test")
    assert c.post(f"/api/users/{uid}/status", headers=h(w.tok["org_admin"]), json={"status": "deactivated"}).status_code == 200
    assert c.get("/api/auth/me", headers=h(tok)).status_code == 401
    assert c.post("/api/auth/login", json={"email": "deact.me@alpha.test", "password": PW}).status_code == 401
    assert c.post(f"/api/users/{w.users['org_admin']}/status", headers=h(w.tok["org_admin"]), json={"status": "deactivated"}).status_code == 403
    # suspend beta organisation: its tokens stop working
    assert c.post(f"/api/orgs/{w.org_b}/status", headers=h(w.tok_super), json={"status": "suspended"}).status_code == 200
    assert c.get("/api/auth/me", headers=h(w.tok_b["observer"])).status_code == 401
    assert c.post(f"/api/orgs/{w.org_b}/status", headers=h(w.tok_super), json={"status": "active"}).status_code == 200


def test_self_registration_disabled_by_default_and_pending_when_enabled(w, monkeypatch):
    from app.core.config import settings
    body = {"email": "self.reg@alpha.test", "display_name": "Self Reg", "password": PW, "organisation_slug": "sec-alpha"}
    assert w.c.post("/api/auth/register", json=body).status_code == 403
    monkeypatch.setattr(settings, "auth_self_registration", True)
    assert w.c.post("/api/auth/register", json=body).status_code == 202
    assert w.c.post("/api/auth/login", json={"email": "self.reg@alpha.test", "password": PW}).status_code == 401  # pending approval
    u = [x for x in w.c.get("/api/users", headers=h(w.tok["org_admin"]), params={"q": "self.reg"}).json()][0]
    assert u["role"] == "observer" and u["status"] == "pending"


# ---------------------------------------------------------------- audit integrity -------------------------------------------------
def test_audit_is_append_only_attributable_and_chain_verifies(w):
    from app.core.database import engine
    c = w.c
    assert c.get("/api/audit/verify", headers=h(w.tok_super)).json()["valid"] is True
    rows = c.get("/api/audit", headers=h(w.tok["org_admin"]), params={"limit": 50}).json()
    assert rows and all(r["actor"] for r in rows)
    assert c.delete("/api/audit").status_code == 405 and c.put("/api/audit", json={}).status_code == 405
    with engine.connect() as con:
        with pytest.raises(Exception):
            con.exec_driver_sql("UPDATE audit_log SET actor='tamper' WHERE id = (SELECT min(id) FROM audit_log)")
        with pytest.raises(Exception):
            con.exec_driver_sql("DELETE FROM audit_log")


def test_audit_chain_detects_tampering_when_triggers_are_bypassed(tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from app.platform.migrations import run_migrations
    from app.platform.services import audit, verify_audit_chain
    db = tmp_path / "chain.db"
    eng = create_engine(f"sqlite:///{db.as_posix()}")
    run_migrations(eng)
    with Session(eng) as s:
        for i in range(3):
            audit(s, "tester", "test.event", "x", i, {"i": i})
        s.commit()
        assert verify_audit_chain(s)["valid"]
    con = sqlite3.connect(db)
    con.execute("DROP TRIGGER audit_log_no_update")  # simulate a privileged attacker editing the file directly
    con.execute("UPDATE audit_log SET actor='forged' WHERE id = 2")
    con.commit(); con.close()
    with Session(eng) as s:
        res = verify_audit_chain(s)
    assert res["valid"] is False and res["first_invalid_id"] == 2
    eng.dispose()
