"""Platform services: tamper-evident audit, incident lifecycle, prediction history. Callers own the transaction."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.platform import rbac
from app.platform.migrations import DEFAULT_ORG_SLUG
from app.platform.models import AuditLog, AuthToken, Incident, IncidentEvent, IncidentEvidence, Organisation, PredictionRecord, User
from app.platform.security import new_token, token_digest
from app.platform.timeutil import utcnow

SECRET_KEYS = {"password", "api_key", "map_key", "token", "secret", "hash"}


# ---------------------------------------------------------------- audit ---------------------------------------------------------
def _scrub(d: dict | None) -> dict | None:
    if d is None:
        return None
    return {k: ("[REDACTED]" if any(s in k.lower() for s in SECRET_KEYS) else v) for k, v in d.items()}


def _ts(v) -> str:
    if v is None:
        return ""
    dt = v if isinstance(v, datetime) else datetime.fromisoformat(str(v))
    return dt.strftime("%Y-%m-%d %H:%M:%S.%f")


def audit_entry_hash(prev_hash, at, actor, action, entity, entity_id, detail, organisation_id, outcome) -> str:
    s = lambda v: "" if v is None else str(v)  # noqa: E731  (0 must hash as "0", exactly as stored)
    payload = "|".join([s(prev_hash), _ts(at), s(actor), s(action), s(entity), s(entity_id), s(detail), s(organisation_id),
                        str(outcome or "success")])
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def audit(db: Session, actor: str | User, action: str, entity: str, entity_id=None, detail: dict | None = None,
          request_id: str | None = None, organisation_id: int | None = None, ip: str | None = None, outcome: str = "success") -> AuditLog:
    """Append one audit row, chained to the previous row's hash. Secret-looking keys are redacted."""
    user = actor if isinstance(actor, User) else None
    actor_name = f"{user.email} (#{user.id})" if user else str(actor)
    org = organisation_id if organisation_id is not None else (user.organisation_id if user else None)
    db.flush()
    last = db.query(AuditLog.entry_hash).order_by(AuditLog.id.desc()).first()
    prev = last[0] if last else None
    at = utcnow()
    det = json.dumps(_scrub(detail), default=str, sort_keys=True) if detail else None
    rec = AuditLog(at=at, actor=actor_name, actor_user_id=user.id if user else None, organisation_id=org, action=action, entity=entity,
                   entity_id=None if entity_id is None else str(entity_id), request_id=request_id, ip=ip, outcome=outcome, detail=det,
                   prev_hash=prev, entry_hash=audit_entry_hash(prev, at, actor_name, action, entity, entity_id, det, org, outcome))
    db.add(rec)
    db.flush()
    return rec


def verify_audit_chain(db: Session) -> dict:
    prev, n = None, 0
    for r in db.query(AuditLog).order_by(AuditLog.id).yield_per(500):
        if r.prev_hash != prev or r.entry_hash != audit_entry_hash(prev, r.at, r.actor, r.action, r.entity, r.entity_id, r.detail,
                                                                    r.organisation_id, r.outcome):
            return {"valid": False, "checked": n, "first_invalid_id": r.id}
        prev, n = r.entry_hash, n + 1
    return {"valid": True, "checked": n, "first_invalid_id": None}


# ---------------------------------------------------------------- organisations / users -----------------------------------------
def default_org(db: Session) -> Organisation:
    org = db.query(Organisation).filter_by(slug=DEFAULT_ORG_SLUG).first()
    if org is None:
        raise RuntimeError("default organisation missing: migrations not applied")
    return org


def issue_user_token(db: Session, user: User, purpose: str, created_by: User | None, hours: int) -> str:
    """Create a single-use activation/reset token. Returns the PLAINTEXT once; only its digest is stored."""
    for t in db.query(AuthToken).filter_by(user_id=user.id, purpose=purpose, used_at=None).all():
        t.used_at = utcnow()  # invalidate older outstanding tokens of the same purpose
    tok = new_token()
    db.add(AuthToken(user_id=user.id, purpose=purpose, token_hash=token_digest(tok), expires_at=utcnow() + timedelta(hours=hours),
                     created_by_user_id=created_by.id if created_by else None))
    return tok


# ---------------------------------------------------------------- incidents -----------------------------------------------------
STATUSES = ["draft", "reported", "under_investigation", "confirmed", "active_response", "monitoring", "resolved", "archived"]
# to_status -> permission required, per from_status
TRANSITIONS: dict[str, dict[str, str]] = {
    "draft": {"reported": "incidents.create", "archived": "incidents.resolve"},
    "reported": {"under_investigation": "incidents.triage", "resolved": "incidents.resolve"},
    "under_investigation": {"confirmed": "incidents.confirm", "reported": "incidents.triage", "resolved": "incidents.resolve"},
    "confirmed": {"active_response": "incidents.respond", "monitoring": "incidents.respond", "resolved": "incidents.resolve"},
    "active_response": {"monitoring": "incidents.respond", "resolved": "incidents.resolve"},
    "monitoring": {"active_response": "incidents.respond", "resolved": "incidents.resolve"},
    "resolved": {"monitoring": "incidents.resolve", "archived": "incidents.resolve"},
    "archived": {},
}
AUTOMATED_SOURCES = {"satellite_detection", "engine_alert"}

# Field verification: a separate axis from the lifecycle. to_status -> permissions (any one suffices), per from_status.
VERIFICATION_STATUSES = ["unreviewed", "under_review", "field_verified", "not_verified"]
VERIFICATION_TRANSITIONS: dict[str, dict[str, tuple[str, ...]]] = {
    "unreviewed": {"under_review": ("incidents.triage", "incidents.respond")},
    "under_review": {"field_verified": ("incidents.confirm",), "not_verified": ("incidents.confirm",), "unreviewed": ("incidents.triage",)},
    "field_verified": {"under_review": ("incidents.confirm",)},
    "not_verified": {"under_review": ("incidents.confirm",)},
}
FIELD_EVIDENCE_KINDS = {"field_observation", "photo", "document"}


class TransitionError(ValueError):
    pass


class PermissionDenied(PermissionError):
    pass


def can_see_incident(user: User, inc: Incident) -> bool:
    if user.role == rbac.SUPER_ADMIN:
        return True
    if inc.organisation_id != user.organisation_id:
        return False
    if rbac.has(user.role, "incidents.read_all"):
        return True
    return rbac.has(user.role, "incidents.read_assigned") and user.id in (inc.responsible_user_id, inc.created_by_user_id)


def visible_incidents(db: Session, user: User):
    q = db.query(Incident)
    if user.role == rbac.SUPER_ADMIN:
        return q
    q = q.filter(Incident.organisation_id == user.organisation_id)
    if rbac.has(user.role, "incidents.read_all"):
        return q
    return q.filter((Incident.responsible_user_id == user.id) | (Incident.created_by_user_id == user.id))


def _operator_scope_ok(user: User, inc: Incident, perm: str) -> bool:
    """Field operators may only act operationally on incidents assigned to them (or drafts they created)."""
    if user.role != rbac.FIELD_OPERATOR:
        return True
    if perm == "incidents.create":
        return inc.created_by_user_id == user.id
    return inc.responsible_user_id == user.id


def allowed_transitions(user: User, inc: Incident) -> list[str]:
    return sorted(t for t, perm in TRANSITIONS.get(inc.status, {}).items() if rbac.has(user.role, perm) and _operator_scope_ok(user, inc, perm))


def allowed_verification(user: User, inc: Incident) -> list[str]:
    out = []
    for to, perms in VERIFICATION_TRANSITIONS.get(inc.verification_status or "unreviewed", {}).items():
        if any(rbac.has(user.role, p) and _operator_scope_ok(user, inc, p) for p in perms):
            out.append(to)
    return sorted(out)


def has_field_evidence(db: Session, inc: Incident) -> bool:
    """A field verification must rest on something from the ground: a field-observation entry or field evidence."""
    if db.query(IncidentEvidence).filter(IncidentEvidence.incident_id == inc.id, IncidentEvidence.kind.in_(FIELD_EVIDENCE_KINDS)).first():
        return True
    return db.query(IncidentEvent).filter_by(incident_id=inc.id, kind="field_observation").first() is not None


def change_verification(db: Session, inc: Incident, to_status: str, user: User, note: str | None, request_id: str | None,
                        ip: str | None = None, expected: str | None = None) -> Incident:
    frm = inc.verification_status or "unreviewed"
    if expected is not None and frm != expected:
        raise ConflictError(f"verification is now '{frm}', not '{expected}' as your copy assumed; review and retry")
    perms = VERIFICATION_TRANSITIONS.get(frm, {}).get(to_status)
    if perms is None:
        raise TransitionError(f"cannot change verification from '{frm}' to '{to_status}'")
    if not any(rbac.has(user.role, p) and _operator_scope_ok(user, inc, p) for p in perms):
        raise PermissionDenied(f"'{user.role}' may not set verification to '{to_status}'")
    if to_status in ("field_verified", "not_verified") or frm in ("field_verified", "not_verified"):
        if not (note and note.strip()):
            raise TransitionError("a verification decision requires a note stating its basis (who checked, how, when)")
    if to_status == "field_verified" and not has_field_evidence(db, inc):
        raise TransitionError("field verification requires field evidence: add a field observation or attach a photo, document "
                              "or field-observation reference first (satellite detections and model outputs are not field evidence)")
    inc.verification_status = to_status
    inc.verification_by_user_id, inc.verification_at = user.id, utcnow()
    inc.verification_basis = note.strip() if note else None
    db.add(IncidentEvent(incident_id=inc.id, kind="verification", from_status=frm, to_status=to_status, actor=user.email,
                         actor_user_id=user.id, note=note))
    db.flush()
    audit(db, user, "incident.verification", "incident", inc.public_id, {"from": frm, "to": to_status}, request_id, inc.organisation_id, ip)
    return inc


def create_incident(db: Session, data: dict, user: User, organisation_id: int, request_id: str | None, ip: str | None = None) -> Incident:
    status = data.pop("status", "draft")
    if status not in ("draft", "reported"):
        raise TransitionError("new incidents start as 'draft' or 'reported'")
    inc = Incident(organisation_id=organisation_id, created_by=user.email, created_by_user_id=user.id, status=status, **data)
    db.add(inc)
    db.flush()
    inc.public_id = f"INC-{(inc.created_at or utcnow()).year}-{inc.id:06d}"
    db.add(IncidentEvent(incident_id=inc.id, kind="created", to_status=status, actor=user.email, actor_user_id=user.id,
                         note=data.get("description")))
    audit(db, user, "incident.create", "incident", inc.public_id,
          {"title": inc.title, "severity": inc.severity, "source": inc.source, "status": status}, request_id, organisation_id, ip)
    return inc


class ConflictError(ValueError):
    """The incident changed since the client last saw it (offline/field optimistic concurrency)."""


def change_status(db: Session, inc: Incident, to_status: str, user: User, note: str | None, request_id: str | None,
                  ip: str | None = None, expected_status: str | None = None) -> Incident:
    if expected_status is not None and inc.status != expected_status:
        raise ConflictError(f"incident is now '{inc.status}', not '{expected_status}' as your copy assumed; review and retry")
    perm = TRANSITIONS.get(inc.status, {}).get(to_status)
    if perm is None:
        raise TransitionError(f"cannot move incident from '{inc.status}' to '{to_status}'")
    if not rbac.has(user.role, perm) or not _operator_scope_ok(user, inc, perm):
        raise PermissionDenied(f"'{user.role}' may not move an incident to '{to_status}'")
    if to_status == "confirmed" and not (note and note.strip()):
        raise TransitionError("confirmation requires a note stating the basis for confirmation")
    frm = inc.status
    inc.status = to_status
    if to_status == "confirmed":
        inc.confirmed_by_user_id, inc.confirmed_at = user.id, utcnow()
    ev = IncidentEvent(incident_id=inc.id, kind="status_change", from_status=frm, to_status=to_status, actor=user.email,
                       actor_user_id=user.id, note=note)
    db.add(ev)
    db.flush()
    audit(db, user, "incident.status", "incident", inc.public_id, {"from": frm, "to": to_status}, request_id, inc.organisation_id, ip)
    from app.operations.alerts import emit_incident_status
    emit_incident_status(db, inc, to_status, user.email, ev.id)
    return inc


def find_client_event(db: Session, inc: Incident, client_ref: str | None) -> IncidentEvent | None:
    """Idempotency for offline clients: the same client_ref on the same incident is applied once."""
    if not client_ref:
        return None
    return db.query(IncidentEvent).filter_by(incident_id=inc.id, client_ref=client_ref).first()


def add_event(db: Session, inc: Incident, kind: str, note: str, user: User, request_id: str | None, ip: str | None = None,
              client_ref: str | None = None) -> IncidentEvent:
    existing = find_client_event(db, inc, client_ref)
    if existing is not None:
        return existing
    if client_ref:
        # Atomic idempotency: the unique index (incident_id, client_ref) decides; a concurrent retry of the same offline
        # item inserts nothing and gets the stored event back (no duplicate timeline entry, no duplicate audit entry).
        from app.core.upsert import insert_ignore
        from sqlalchemy import text
        t = IncidentEvent.__table__
        inserted = insert_ignore(db, t, {"incident_id": inc.id, "kind": kind, "note": note, "actor": user.email, "actor_user_id": user.id,
                                         "client_ref": client_ref, "created_at": utcnow()},
                                 ["incident_id", "client_ref"], where=text("client_ref IS NOT NULL"))
        ev = find_client_event(db, inc, client_ref)
        if inserted:
            audit(db, user, f"incident.{kind}", "incident", inc.public_id, {"kind": kind}, request_id, inc.organisation_id, ip)
        return ev
    ev = IncidentEvent(incident_id=inc.id, kind=kind, note=note, actor=user.email, actor_user_id=user.id, client_ref=client_ref)
    db.add(ev)
    audit(db, user, f"incident.{kind}", "incident", inc.public_id, {"kind": kind}, request_id, inc.organisation_id, ip)
    return ev


def add_evidence(db: Session, inc: Incident, data: dict, user: User, request_id: str | None, ip: str | None = None) -> IncidentEvidence:
    ev = IncidentEvidence(incident_id=inc.id, added_by_user_id=user.id, **data)
    db.add(ev)
    db.add(IncidentEvent(incident_id=inc.id, kind="evidence", note=f"{data['kind']}: {data['reference']}", actor=user.email,
                         actor_user_id=user.id))
    audit(db, user, "incident.evidence", "incident", inc.public_id, {"kind": data["kind"]}, request_id, inc.organisation_id, ip)
    return ev


def assign_responsible(db: Session, inc: Incident, assignee: User | None, user: User, request_id: str | None, ip: str | None = None):
    if assignee is not None and (assignee.organisation_id != inc.organisation_id or assignee.status != "active"):
        raise TransitionError("responsible operator must be an active user of the incident's organisation")
    inc.responsible_user_id = assignee.id if assignee else None
    db.add(IncidentEvent(incident_id=inc.id, kind="assignment", note=f"responsible: {assignee.email if assignee else 'none'}",
                         actor=user.email, actor_user_id=user.id))
    audit(db, user, "incident.assign", "incident", inc.public_id, {"responsible_user_id": inc.responsible_user_id}, request_id,
          inc.organisation_id, ip)
    from app.operations.alerts import emit_assignment
    emit_assignment(db, inc, assignee.id if assignee else None, user.email)


def record_resource(db: Session, inc: Incident, resource: str, action: str, note: str | None, user: User, request_id: str | None,
                    ip: str | None = None) -> IncidentEvent:
    if user.role == rbac.FIELD_OPERATOR and inc.responsible_user_id != user.id:
        raise PermissionDenied("field operators may update resources only on incidents assigned to them")
    ev = IncidentEvent(incident_id=inc.id, kind="resource", note=f"{action}: {resource}" + (f" — {note}" if note else ""),
                       actor=user.email, actor_user_id=user.id)
    db.add(ev)
    audit(db, user, "resource.assignment", "incident", inc.public_id, {"resource": resource, "action": action}, request_id,
          inc.organisation_id, ip)
    return ev


# ---------------------------------------------------------------- prediction history --------------------------------------------
def record_prediction(db: Session, engine: str, model_version: str, quantity: str, subject: str, inputs: dict, output: dict,
                      request_id: str | None = None) -> PredictionRecord:
    """Persist a prediction with provenance. Engines are not modified; platform callers decide what to record."""
    h = hashlib.sha256(json.dumps(inputs, sort_keys=True, default=str).encode()).hexdigest()
    rec = PredictionRecord(engine=engine, model_version=model_version, quantity=quantity, subject=subject, input_hash=h,
                           output=json.dumps(output, default=str), request_id=request_id)
    db.add(rec)
    return rec
