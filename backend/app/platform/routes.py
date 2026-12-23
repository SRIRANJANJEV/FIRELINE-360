"""Platform API: /platform/*, /incidents/*. Authenticated; permissions and organisation isolation enforced here.

Isolation rule: an incident outside the caller's visibility returns 404 (not 403), so other organisations' incident IDs
cannot be enumerated.
"""
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import engine, get_db
from app.platform import PLATFORM_VERSION, rbac
from app.platform import auth as A
from app.platform.engines import describe_all
from app.platform.middleware import request_id
from app.platform.migrations import LATEST, MIGRATIONS, applied_versions
from app.platform.models import Incident, IncidentEvent, IncidentEvidence, Organisation, User
from app.platform.schemas import (VerificationChange, AssignIn, EvidenceIn, EvidenceOut, IncidentCreate, IncidentEventOut, IncidentOut, NoteIn, ResourceIn,
                                  StatusChange)
from app.platform.services import (VERIFICATION_STATUSES, VERIFICATION_TRANSITIONS, allowed_verification, change_verification, STATUSES, TRANSITIONS, ConflictError, PermissionDenied, TransitionError, add_event, add_evidence, allowed_transitions,
                                   assign_responsible, can_see_incident, change_status, create_incident, record_resource,
                                   visible_incidents)

router = APIRouter()


def _writes_allowed():
    if not settings.platform_writes_enabled:
        raise HTTPException(status_code=403, detail="Platform writes are disabled (PLATFORM_WRITES_ENABLED=false)")


def _ctx(request: Request) -> dict:
    return {"request_id": request_id(request), "ip": A.client_ip(request)}


@router.get("/platform/info", tags=["platform"])
def platform_info(_: A.Principal = Depends(A.current_principal)):
    done = applied_versions(engine)
    return {
        "product": "FIRELINE 360", "platform_version": PLATFORM_VERSION, "architecture": "modular monolith (FastAPI + React)",
        "time_convention": "UTC everywhere; ISO-8601 with 'Z' in the API; naive UTC in SQLite",
        "auth": {"enabled": True, "method": "opaque bearer access token + rotating httpOnly refresh cookie; scrypt password hashes",
                 "note": "Role-based access is enforced by the API. This is not a certified security product."},
        "writes_enabled": settings.platform_writes_enabled,
        "schema": {"applied": sorted(done), "latest": LATEST, "up_to_date": LATEST in done,
                   "migrations": [{"version": v, "name": n} for v, n, _ in MIGRATIONS]},
        "engines": describe_all(),
        "disclaimer": "Decision-support software. Not certified or operationally validated for emergency response.",
    }


@router.get("/platform/engines", tags=["platform"])
def engines(_: A.Principal = Depends(A.require("engine.read"))):
    return {"engines": describe_all()}


@router.get("/platform/config", tags=["platform"])
def platform_config(_: A.Principal = Depends(A.require("platform.admin"))):
    """Non-secret security configuration (super admin)."""
    keys = ["auth_access_ttl_minutes", "auth_refresh_ttl_days", "auth_max_failed_logins", "auth_lockout_minutes", "auth_login_rate_limit",
            "auth_self_registration", "auth_cookie_secure", "auth_activation_hours", "auth_reset_hours", "auth_engine_reads_public",
            "platform_writes_enabled", "rate_limit_enabled", "allowed_origins"]
    return {k: getattr(settings, k) for k in keys}


# ---------------------------------------------------------------- incidents ------------------------------------------------------
def _readable(p: A.Principal) -> None:
    if not (p.has("incidents.read_all") or p.has("incidents.read_assigned")):
        raise HTTPException(status_code=403, detail="Permission to read incidents required")


def _get(db: Session, p: A.Principal, incident_id: int) -> Incident:
    _readable(p)
    inc = db.get(Incident, incident_id)
    if inc is None or not can_see_incident(p.user, inc):
        raise HTTPException(status_code=404, detail="Incident not found")
    return inc


@router.get("/incidents", response_model=list[IncidentOut], tags=["incidents"])
def list_incidents(status: str | None = None, q: str | None = Query(None, max_length=100), organisation_id: int | None = None,
                   limit: int = Query(200, ge=1, le=1000), p: A.Principal = Depends(A.current_principal), db: Session = Depends(get_db)):
    _readable(p)
    query = visible_incidents(db, p.user)
    if organisation_id and p.user.role == rbac.SUPER_ADMIN:
        query = query.filter(Incident.organisation_id == organisation_id)
    if status:
        query = query.filter(Incident.status == status)
    if q:
        like = f"%{q}%"
        query = query.filter(Incident.title.like(like) | Incident.public_id.like(like) | Incident.location_name.like(like))
    return query.order_by(Incident.created_at.desc(), Incident.id.desc()).limit(limit).all()


@router.post("/incidents", response_model=IncidentOut, status_code=201, tags=["incidents"])
def post_incident(body: IncidentCreate, request: Request, p: A.Principal = Depends(A.require("incidents.create")),
                  db: Session = Depends(get_db), _=Depends(_writes_allowed)):
    data = body.model_dump()
    org_id = data.pop("organisation_id") if p.user.role == rbac.SUPER_ADMIN and body.organisation_id else p.user.organisation_id
    data.pop("organisation_id", None)
    if db.get(Organisation, org_id) is None:
        raise HTTPException(status_code=404, detail="Organisation not found")
    try:
        inc = create_incident(db, data, p.user, org_id, **_ctx(request))
    except TransitionError as e:
        raise HTTPException(status_code=422, detail=str(e))
    db.commit()
    db.refresh(inc)
    return inc


@router.get("/incidents/meta/lifecycle", tags=["incidents"])
def lifecycle(_: A.Principal = Depends(A.current_principal)):
    return {"statuses": STATUSES, "transitions": TRANSITIONS,
            "rules": ["Satellite detections and model outputs are evidence only; they never create or confirm incidents automatically.",
                      "Only users with incidents.confirm may confirm, and a confirmation note is required.",
                      "Field operators may act operationally only on incidents assigned to them.",
                      "Field verification is separate from the lifecycle: unreviewed -> under_review -> field_verified | not_verified. "
                      "A verdict needs incidents.confirm and a stated basis; field_verified also needs field evidence."],
            "verification_statuses": VERIFICATION_STATUSES, "verification_transitions": {k: {t: list(v) for t, v in d.items()} for k, d in VERIFICATION_TRANSITIONS.items()}}


@router.get("/incidents/{incident_id}", tags=["incidents"])
def get_incident(incident_id: int, p: A.Principal = Depends(A.current_principal), db: Session = Depends(get_db)):
    inc = _get(db, p, incident_id)
    events = db.query(IncidentEvent).filter_by(incident_id=inc.id).order_by(IncidentEvent.id).all()
    evidence = db.query(IncidentEvidence).filter_by(incident_id=inc.id).order_by(IncidentEvidence.id).all()
    names = {u.id: u.display_name for u in db.query(User).filter(User.organisation_id == inc.organisation_id).all()}
    return {"incident": IncidentOut.model_validate(inc).model_dump(mode="json"),
            "responsible_name": names.get(inc.responsible_user_id), "confirmed_by_name": names.get(inc.confirmed_by_user_id),
            "verification_by_name": names.get(inc.verification_by_user_id),
            "allowed_verification": allowed_verification(p.user, inc),
            "events": [IncidentEventOut.model_validate(e).model_dump(mode="json") for e in events],
            "evidence": [EvidenceOut.model_validate(e).model_dump(mode="json") for e in evidence],
            "allowed_transitions": allowed_transitions(p.user, inc),
            "can": {k: p.has(k) for k in ("incidents.note", "incidents.assign", "resources.assign")}}


def _guard(fn):
    try:
        return fn()
    except PermissionDenied as e:
        raise HTTPException(status_code=403, detail=str(e))
    except TransitionError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ConflictError as e:
        raise HTTPException(status_code=409, detail={"conflict": True, "message": str(e)})


@router.post("/incidents/{incident_id}/status", response_model=IncidentOut, tags=["incidents"])
def post_status(incident_id: int, body: StatusChange, request: Request, p: A.Principal = Depends(A.current_principal),
                db: Session = Depends(get_db), _=Depends(_writes_allowed)):
    inc = _get(db, p, incident_id)
    _guard(lambda: change_status(db, inc, body.status, p.user, body.note, **_ctx(request), expected_status=body.expected_status))
    db.commit()
    db.refresh(inc)
    return inc


@router.post("/incidents/{incident_id}/verification", response_model=IncidentOut, tags=["incidents"])
def post_verification(incident_id: int, body: VerificationChange, request: Request, p: A.Principal = Depends(A.current_principal),
                      db: Session = Depends(get_db), _=Depends(_writes_allowed)):
    """Field-verification status change (separate from the lifecycle). Audited; never automatic."""
    inc = _get(db, p, incident_id)
    _guard(lambda: change_verification(db, inc, body.status, p.user, body.note, **_ctx(request), expected=body.expected_status))
    db.commit()
    db.refresh(inc)
    return inc


@router.post("/incidents/{incident_id}/notes", status_code=201, tags=["incidents"])
def post_note(incident_id: int, body: NoteIn, request: Request, p: A.Principal = Depends(A.require("incidents.note")),
              db: Session = Depends(get_db), _=Depends(_writes_allowed)):
    inc = _get(db, p, incident_id)
    if p.user.role == rbac.FIELD_OPERATOR and p.user.id not in (inc.responsible_user_id, inc.created_by_user_id):
        raise HTTPException(status_code=403, detail="Field operators may add notes only to their own or assigned incidents")
    ev = add_event(db, inc, body.kind, body.note, p.user, **_ctx(request), client_ref=body.client_ref)
    db.commit()
    db.refresh(ev)
    return IncidentEventOut.model_validate(ev).model_dump(mode="json")


@router.post("/incidents/{incident_id}/evidence", status_code=201, tags=["incidents"])
def post_evidence(incident_id: int, body: EvidenceIn, request: Request, p: A.Principal = Depends(A.require("incidents.note")),
                  db: Session = Depends(get_db), _=Depends(_writes_allowed)):
    inc = _get(db, p, incident_id)
    if p.user.role == rbac.FIELD_OPERATOR and p.user.id not in (inc.responsible_user_id, inc.created_by_user_id):
        raise HTTPException(status_code=403, detail="Field operators may add evidence only to their own or assigned incidents")
    ev = add_evidence(db, inc, body.model_dump(), p.user, **_ctx(request))
    db.commit()
    db.refresh(ev)
    return EvidenceOut.model_validate(ev).model_dump(mode="json")


@router.post("/incidents/{incident_id}/assign", response_model=IncidentOut, tags=["incidents"])
def post_assign(incident_id: int, body: AssignIn, request: Request, p: A.Principal = Depends(A.require("incidents.assign")),
                db: Session = Depends(get_db), _=Depends(_writes_allowed)):
    inc = _get(db, p, incident_id)
    assignee = db.get(User, body.responsible_user_id) if body.responsible_user_id else None
    if body.responsible_user_id and assignee is None:
        raise HTTPException(status_code=404, detail="User not found")
    _guard(lambda: assign_responsible(db, inc, assignee, p.user, **_ctx(request)))
    db.commit()
    db.refresh(inc)
    return inc


@router.post("/incidents/{incident_id}/resources", status_code=201, tags=["incidents"])
def post_resource(incident_id: int, body: ResourceIn, request: Request, p: A.Principal = Depends(A.require("resources.assign")),
                  db: Session = Depends(get_db), _=Depends(_writes_allowed)):
    inc = _get(db, p, incident_id)
    ev = _guard(lambda: record_resource(db, inc, body.resource, body.action, body.note, p.user, **_ctx(request)))
    db.commit()
    db.refresh(ev)
    return IncidentEventOut.model_validate(ev).model_dump(mode="json")
