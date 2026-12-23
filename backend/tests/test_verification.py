"""Incident field verification (schema v7): unreviewed -> under_review -> field_verified | not_verified.
Separate from the lifecycle; never automatic; verdicts need incidents.confirm, a basis and (for field_verified) field evidence."""
import pytest
from fastapi.testclient import TestClient

from tests.authutil import World, h


@pytest.fixture(scope="module")
def w():
    from app.main import app
    with TestClient(app, raise_server_exceptions=False) as c:
        yield World(c, "verif")


def _incident(w, tok, **kw):
    r = w.c.post("/api/incidents", headers=h(tok), json={"title": kw.get("title", "Verification test"), "status": "reported", "source": kw.get("source", "manual")})
    assert r.status_code == 201, r.text
    return r.json()


def _verify(w, tok, iid, status, note=None, expected=None):
    return w.c.post(f"/api/incidents/{iid}/verification", headers=h(tok), json={"status": status, "note": note, "expected_status": expected})


def test_new_incidents_start_unreviewed_and_detail_lists_allowed_steps(w):
    inc = _incident(w, w.tok["analyst"])
    assert inc["verification_status"] == "unreviewed" and inc["verification_by_user_id"] is None
    d = w.c.get(f"/api/incidents/{inc['id']}", headers=h(w.tok["org_admin"])).json()
    assert d["allowed_verification"] == ["under_review"]
    meta = w.c.get("/api/incidents/meta/lifecycle", headers=h(w.tok["observer"])).json()
    assert meta["verification_statuses"] == ["unreviewed", "under_review", "field_verified", "not_verified"]


def test_full_path_requires_basis_and_field_evidence(w):
    inc = _incident(w, w.tok["analyst"], source="satellite_detection")
    iid = inc["id"]
    assert _verify(w, w.tok["analyst"], iid, "field_verified", "x").status_code == 409  # must pass through review
    r = _verify(w, w.tok["analyst"], iid, "under_review")
    assert r.status_code == 200 and r.json()["verification_status"] == "under_review"
    # a verdict needs incidents.confirm (analyst lacks it)
    assert _verify(w, w.tok["analyst"], iid, "field_verified", "seen").status_code == 403
    # basis required
    assert _verify(w, w.tok["org_admin"], iid, "field_verified", "  ").status_code == 409
    # satellite evidence is NOT field evidence
    w.c.post(f"/api/incidents/{iid}/evidence", headers=h(w.tok["analyst"]), json={"kind": "satellite_detection", "reference": "VIIRS_NOAA20_NRT:1"})
    r = _verify(w, w.tok["org_admin"], iid, "field_verified", "Patrol confirmed smoke at 10:20 UTC")
    assert r.status_code == 409 and "field evidence" in r.json()["detail"]
    # add a field observation, then the verdict is accepted and recorded
    assert w.c.post(f"/api/incidents/{iid}/notes", headers=h(w.tok["analyst"]), json={"note": "Ground team: active flames 2 ha", "kind": "field_observation"}).status_code == 201
    r = _verify(w, w.tok["org_admin"], iid, "field_verified", "Patrol confirmed active flames at 10:20 UTC")
    assert r.status_code == 200
    b = r.json()
    assert b["verification_status"] == "field_verified" and b["verification_by_user_id"] == w.users["org_admin"] and b["verification_at"]
    assert b["verification_basis"].startswith("Patrol confirmed")
    assert b["status"] == "reported"  # lifecycle untouched
    d = w.c.get(f"/api/incidents/{iid}", headers=h(w.tok["org_admin"])).json()
    kinds = [e for e in d["events"] if e["kind"] == "verification"]
    assert [(e["from_status"], e["to_status"]) for e in kinds] == [("unreviewed", "under_review"), ("under_review", "field_verified")]
    assert d["verification_by_name"]
    audit = w.c.get("/api/audit", headers=h(w.tok["org_admin"]), params={"action": "incident.verification"}).json()
    assert any(a["entity_id"] == inc["public_id"] and '"field_verified"' in (a["detail"] or "") for a in audit)


def test_not_verified_and_reopen(w):
    iid = _incident(w, w.tok["analyst"])["id"]
    _verify(w, w.tok["analyst"], iid, "under_review")
    assert _verify(w, w.tok["org_admin"], iid, "not_verified").status_code == 409  # basis required
    r = _verify(w, w.tok["org_admin"], iid, "not_verified", "Patrol found a controlled agricultural burn, no wildfire")
    assert r.status_code == 200 and r.json()["verification_status"] == "not_verified"
    assert _verify(w, w.tok["analyst"], iid, "under_review", "new info").status_code == 403  # reopening needs incidents.confirm
    assert _verify(w, w.tok["org_admin"], iid, "under_review", "New smoke report from the same area").status_code == 200


def test_field_operator_only_on_assigned_and_observer_never(w):
    iid = _incident(w, w.tok["analyst"])["id"]
    assert _verify(w, w.tok["observer"], iid, "under_review").status_code == 403
    assert _verify(w, w.tok["field_operator"], iid, "under_review").status_code == 404  # not visible: not assigned
    w.c.post(f"/api/incidents/{iid}/assign", headers=h(w.tok["org_admin"]), json={"responsible_user_id": w.users["field_operator"]})
    assert _verify(w, w.tok["field_operator"], iid, "under_review").status_code == 200
    assert _verify(w, w.tok["field_operator"], iid, "field_verified", "I saw it").status_code == 403  # no incidents.confirm


def test_organisation_isolation_and_conflict(w):
    iid = _incident(w, w.tok["analyst"])["id"]
    assert _verify(w, w.tok_b["org_admin"], iid, "under_review").status_code == 404
    assert _verify(w, w.tok["analyst"], iid, "under_review", expected="field_verified").status_code == 409
    r = _verify(w, w.tok["analyst"], iid, "under_review", expected="unreviewed")
    assert r.status_code == 200


def test_lifecycle_confirmation_does_not_imply_field_verification(w):
    iid = _incident(w, w.tok["analyst"])["id"]
    w.c.post(f"/api/incidents/{iid}/status", headers=h(w.tok["analyst"]), json={"status": "under_investigation"})
    r = w.c.post(f"/api/incidents/{iid}/status", headers=h(w.tok["org_admin"]), json={"status": "confirmed", "note": "Official report"})
    assert r.status_code == 200 and r.json()["verification_status"] == "unreviewed"
