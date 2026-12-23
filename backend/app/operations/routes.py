"""Operations API: /resources, /incidents/{id}/assignments|resource-recommendations, /assignments, /alerts, /reports/generate.

Organisation isolation as elsewhere: anything outside the caller's organisation is 404.
"""
from __future__ import annotations

import json
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.intelligence import geo
from app.operations import alerts as AL
from app.operations.models import Alert, AlertReceipt, Resource, ResourceAssignment
from app.operations.reports import REPORT_TYPES, build_report, to_csv, to_html
from app.platform import auth as A
from app.platform import rbac
from app.platform.middleware import request_id
from app.platform.models import Incident, IncidentEvent
from app.platform.services import audit, can_see_incident
from app.platform.timeutil import iso_z, utcnow

router = APIRouter(tags=["operations"])
KINDS = Literal["engine", "crew", "aircraft", "vehicle", "drone", "equipment", "other"]
RES_STATUS = Literal["available", "assigned", "en_route", "on_scene", "out_of_service"]
OPEN_ASSIGNMENT = ("assigned", "en_route", "on_scene")


def _ctx(request: Request) -> dict:
    return {"request_id": request_id(request), "ip": A.client_ip(request)}


# ---------------------------------------------------------------- resources ------------------------------------------------------
class ResourceIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    kind: KINDS
    call_sign: str | None = Field(default=None, max_length=60)
    capacity_value: float | None = Field(default=None, ge=0)
    capacity_unit: str | None = Field(default=None, max_length=30)
    speed_kmh: float | None = Field(default=None, gt=0, le=1000)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    home_base: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=2000)
    status: RES_STATUS = "available"


class ResourceUpdate(BaseModel):
    status: RES_STATUS | None = None
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    location_source: Literal["manual", "field_report", "gps"] | None = None
    notes: str | None = Field(default=None, max_length=2000)
    name: str | None = Field(default=None, min_length=2, max_length=120)
    capacity_value: float | None = Field(default=None, ge=0)
    capacity_unit: str | None = Field(default=None, max_length=30)
    speed_kmh: float | None = Field(default=None, gt=0, le=1000)
    home_base: str | None = Field(default=None, max_length=120)


def _res_dict(r: Resource, open_assignment: ResourceAssignment | None = None) -> dict:
    return {"id": r.id, "organisation_id": r.organisation_id, "name": r.name, "kind": r.kind, "call_sign": r.call_sign, "status": r.status,
            "capacity_value": r.capacity_value, "capacity_unit": r.capacity_unit, "speed_kmh": r.speed_kmh, "latitude": r.latitude,
            "longitude": r.longitude, "location_updated_at": iso_z(r.location_updated_at), "location_source": r.location_source,
            "home_base": r.home_base, "notes": r.notes, "updated_at": iso_z(r.updated_at),
            "open_assignment": _asg_dict(open_assignment) if open_assignment else None}


def _asg_dict(a: ResourceAssignment, db: Session | None = None) -> dict:
    d = {"id": a.id, "resource_id": a.resource_id, "incident_id": a.incident_id, "status": a.status, "decision": a.decision,
         "assigned_by_user_id": a.assigned_by_user_id, "recommendation": json.loads(a.recommendation_json) if a.recommendation_json else None,
         "note": a.note, "created_at": iso_z(a.created_at), "updated_at": iso_z(a.updated_at), "closed_at": iso_z(a.closed_at)}
    if db is not None:
        inc = db.get(Incident, a.incident_id)
        r = db.get(Resource, a.resource_id)
        d.update(incident_public_id=inc.public_id if inc else None, incident_title=inc.title if inc else None, resource_name=r.name if r else None)
    return d


def _scope(q, model, p: A.Principal):
    return q if p.user.role == rbac.SUPER_ADMIN else q.filter(model.organisation_id == p.user.organisation_id)


def _resource(db: Session, p: A.Principal, rid: int) -> Resource:
    r = db.get(Resource, rid)
    if r is None or (p.user.role != rbac.SUPER_ADMIN and r.organisation_id != p.user.organisation_id):
        raise HTTPException(status_code=404, detail="Resource not found")
    return r


def _open(db: Session, rid: int) -> ResourceAssignment | None:
    return db.query(ResourceAssignment).filter(ResourceAssignment.resource_id == rid, ResourceAssignment.status.in_(OPEN_ASSIGNMENT)).first()


@router.get("/resources")
def list_resources(status: str | None = None, p: A.Principal = Depends(A.require("resources.read")), db: Session = Depends(get_db)):
    q = _scope(db.query(Resource), Resource, p)
    if status:
        q = q.filter(Resource.status == status)
    return [_res_dict(r, _open(db, r.id)) for r in q.order_by(Resource.name).all()]


@router.post("/resources", status_code=201)
def create_resource(body: ResourceIn, request: Request, p: A.Principal = Depends(A.require("resources.manage")), db: Session = Depends(get_db)):
    if db.query(Resource).filter_by(organisation_id=p.user.organisation_id, name=body.name).first():
        raise HTTPException(status_code=409, detail="A resource with this name already exists")
    if (body.latitude is None) != (body.longitude is None):
        raise HTTPException(status_code=422, detail="latitude and longitude must be given together")
    r = Resource(organisation_id=p.user.organisation_id, **body.model_dump(),
                 location_updated_at=utcnow() if body.latitude is not None else None, location_source="manual" if body.latitude is not None else None)
    db.add(r)
    db.flush()
    audit(db, p.user, "resource.create", "resource", r.id, {"name": r.name, "kind": r.kind}, **_ctx(request))
    db.commit()
    return _res_dict(r)


@router.get("/resources/{rid}")
def get_resource(rid: int, p: A.Principal = Depends(A.require("resources.read")), db: Session = Depends(get_db)):
    r = _resource(db, p, rid)
    hist = db.query(ResourceAssignment).filter_by(resource_id=r.id).order_by(ResourceAssignment.id.desc()).limit(100).all()
    return {**_res_dict(r, _open(db, r.id)), "assignment_history": [_asg_dict(a, db) for a in hist]}


@router.post("/resources/{rid}")
def update_resource(rid: int, body: ResourceUpdate, request: Request, p: A.Principal = Depends(A.current_principal), db: Session = Depends(get_db)):
    r = _resource(db, p, rid)
    changes = body.model_dump(exclude_none=True)
    directory_fields = {"name", "capacity_value", "capacity_unit", "speed_kmh", "home_base"}
    if not p.has("resources.manage"):
        # field operators may update status/location/notes only for resources working on incidents they are responsible for
        open_a = _open(db, r.id)
        inc = db.get(Incident, open_a.incident_id) if open_a else None
        if not (p.has("resources.assign") and inc and inc.responsible_user_id == p.user.id) or directory_fields & set(changes):
            raise HTTPException(status_code=403, detail="Only resource managers, or the responsible operator of the resource's incident, may update it")
    if ("latitude" in changes) != ("longitude" in changes):
        raise HTTPException(status_code=422, detail="latitude and longitude must be given together")
    if changes.get("status") == "available" and _open(db, r.id):
        raise HTTPException(status_code=409, detail="Release the open assignment instead of setting the resource available")
    for k, v in changes.items():
        if k != "location_source":
            setattr(r, k, v)
    if "latitude" in changes:
        r.location_updated_at, r.location_source = utcnow(), changes.get("location_source", "manual")
    audit(db, p.user, "resource.update", "resource", r.id, {"fields": sorted(changes)}, **_ctx(request))
    db.commit()
    return _res_dict(r, _open(db, r.id))


# ---------------------------------------------------------------- recommendations + assignments ---------------------------------
def _incident(db: Session, p: A.Principal, iid: int) -> Incident:
    inc = db.get(Incident, iid)
    if inc is None or not can_see_incident(p.user, inc):
        raise HTTPException(status_code=404, detail="Incident not found")
    return inc


@router.get("/incidents/{iid}/resource-recommendations")
def recommend(iid: int, limit: int = Query(5, ge=1, le=20), p: A.Principal = Depends(A.require("resources.read")), db: Session = Depends(get_db)):
    """Algorithmic suggestion only: available resources ranked by straight-line distance. Nothing is assigned."""
    inc = _incident(db, p, iid)
    if inc.latitude is None:
        return {"kind": "recommendation", "decision_required": True, "incident_id": inc.id, "candidates": [],
                "reason": "The incident has no coordinates, so distances cannot be estimated."}
    rows = db.query(Resource).filter_by(organisation_id=inc.organisation_id, status="available").all()
    cands = []
    for r in rows:
        if r.latitude is None:
            cands.append({"resource_id": r.id, "name": r.name, "kind": r.kind, "distance_km": None, "travel_minutes_estimate": None,
                          "note": "No known location; cannot estimate distance."})
            continue
        km = geo.haversine_km(inc.latitude, inc.longitude, r.latitude, r.longitude)
        cands.append({"resource_id": r.id, "name": r.name, "kind": r.kind, "capacity": f"{r.capacity_value:g} {r.capacity_unit}" if r.capacity_value else None,
                      "distance_km": round(km, 1), "travel_minutes_estimate": round(km / r.speed_kmh * 60) if r.speed_kmh else None,
                      "location_age_minutes": round((utcnow() - r.location_updated_at).total_seconds() / 60) if r.location_updated_at else None})
    cands.sort(key=lambda c: (c["distance_km"] is None, c["distance_km"] or 0))
    return {"kind": "recommendation", "decision_required": True, "incident_id": inc.id, "method": "available resources of the incident's "
            "organisation ranked by straight-line (great-circle) distance; travel = distance / declared typical speed",
            "limitations": ["Straight-line distance ignores roads and terrain.", "Resource locations may be out of date (see location age).",
                            "This is a suggestion; an authorised person decides."], "candidates": cands[:limit]}


class AssignIn(BaseModel):
    resource_id: int
    note: str | None = Field(default=None, max_length=1000)
    recommendation: dict | None = None  # the suggestion shown to the person, kept as context


@router.get("/incidents/{iid}/assignments")
def incident_assignments(iid: int, p: A.Principal = Depends(A.require("resources.read")), db: Session = Depends(get_db)):
    inc = _incident(db, p, iid)
    return [_asg_dict(a, db) for a in db.query(ResourceAssignment).filter_by(incident_id=inc.id).order_by(ResourceAssignment.id.desc()).all()]


@router.post("/incidents/{iid}/assignments", status_code=201)
def assign(iid: int, body: AssignIn, request: Request, p: A.Principal = Depends(A.require("resources.assign")), db: Session = Depends(get_db)):
    inc = _incident(db, p, iid)
    if p.user.role == rbac.FIELD_OPERATOR and inc.responsible_user_id != p.user.id:
        raise HTTPException(status_code=403, detail="Field operators may assign resources only to incidents they are responsible for")
    if inc.status in ("draft", "resolved", "archived"):
        raise HTTPException(status_code=409, detail=f"Cannot assign resources to a '{inc.status}' incident")
    r = _resource(db, p, body.resource_id)
    if r.organisation_id != inc.organisation_id:
        raise HTTPException(status_code=404, detail="Resource not found")
    if r.status != "available" or _open(db, r.id):
        raise HTTPException(status_code=409, detail=f"Resource is '{r.status}', not available")
    a = ResourceAssignment(resource_id=r.id, incident_id=inc.id, organisation_id=inc.organisation_id, status="assigned",
                           assigned_by_user_id=p.user.id, decision="human", note=body.note,
                           recommendation_json=json.dumps(body.recommendation) if body.recommendation else None)
    db.add(a)
    r.status = "assigned"
    db.flush()
    db.add(IncidentEvent(incident_id=inc.id, kind="resource", note=f"assigned: {r.name}" + (f" — {body.note}" if body.note else ""),
                         actor=p.user.email, actor_user_id=p.user.id))
    audit(db, p.user, "resource.assignment", "incident", inc.public_id, {"resource_id": r.id, "assignment_id": a.id,
                                                                        "from_recommendation": bool(body.recommendation)}, **_ctx(request))
    AL.upsert(db, key=f"assignment:{a.id}", type="resource_assignment", severity="info", source="resource_management",
              title=f"{r.name} assigned to {inc.public_id}", message=inc.title, verification="not_applicable",
              organisation_id=inc.organisation_id, incident_id=inc.id)
    db.commit()
    return _asg_dict(a, db)


class AssignmentStatusIn(BaseModel):
    status: Literal["en_route", "on_scene", "released", "cancelled"]
    note: str | None = Field(default=None, max_length=1000)


NEXT = {"assigned": {"en_route", "on_scene", "released", "cancelled"}, "en_route": {"on_scene", "released", "cancelled"}, "on_scene": {"released"}}


@router.post("/assignments/{aid}/status")
def assignment_status(aid: int, body: AssignmentStatusIn, request: Request, p: A.Principal = Depends(A.require("resources.assign")),
                      db: Session = Depends(get_db)):
    a = db.get(ResourceAssignment, aid)
    inc = db.get(Incident, a.incident_id) if a else None
    if a is None or inc is None or not can_see_incident(p.user, inc):
        raise HTTPException(status_code=404, detail="Assignment not found")
    if p.user.role == rbac.FIELD_OPERATOR and inc.responsible_user_id != p.user.id:
        raise HTTPException(status_code=403, detail="Only the incident's responsible operator or a manager may update this assignment")
    if body.status not in NEXT.get(a.status, set()):
        raise HTTPException(status_code=409, detail=f"Cannot move an assignment from '{a.status}' to '{body.status}'")
    r = db.get(Resource, a.resource_id)
    frm, a.status = a.status, body.status
    if body.status in ("released", "cancelled"):
        a.closed_at, r.status = utcnow(), "available"
    else:
        r.status = body.status
    db.add(IncidentEvent(incident_id=inc.id, kind="resource", note=f"{body.status}: {r.name}" + (f" — {body.note}" if body.note else ""),
                         actor=p.user.email, actor_user_id=p.user.id))
    audit(db, p.user, "resource.assignment_status", "incident", inc.public_id, {"assignment_id": a.id, "from": frm, "to": body.status}, **_ctx(request))
    db.commit()
    return _asg_dict(a, db)


@router.get("/assignments")
def all_assignments(open_only: bool = False, p: A.Principal = Depends(A.require("resources.read")), db: Session = Depends(get_db)):
    q = _scope(db.query(ResourceAssignment), ResourceAssignment, p)
    if open_only:
        q = q.filter(ResourceAssignment.status.in_(OPEN_ASSIGNMENT))
    if p.user.role == rbac.FIELD_OPERATOR:
        mine = [i.id for i in db.query(Incident.id).filter(Incident.responsible_user_id == p.user.id).all()]
        q = q.filter(ResourceAssignment.incident_id.in_(mine or [-1]))
    return [_asg_dict(a, db) for a in q.order_by(ResourceAssignment.id.desc()).limit(500).all()]


# ---------------------------------------------------------------- alerts ---------------------------------------------------------
_last_refresh = {"at": None}


@router.post("/alerts/refresh")
def alerts_refresh(p: A.Principal = Depends(A.current_principal), db: Session = Depends(get_db)):
    made = AL.refresh_system_alerts(db)
    _last_refresh["at"] = utcnow()
    db.commit()
    return made


@router.get("/alerts")
def list_alerts(unread_only: bool = False, unacknowledged_only: bool = False, type: str | None = None, limit: int = Query(100, ge=1, le=500),
                p: A.Principal = Depends(A.current_principal), db: Session = Depends(get_db)):
    if _last_refresh["at"] is None or (utcnow() - _last_refresh["at"]).total_seconds() > 60:
        AL.refresh_system_alerts(db)
        _last_refresh["at"] = utcnow()
        db.commit()
    q = AL.visible(db, p.user)
    if type:
        q = q.filter(Alert.type == type)
    alerts = q.order_by(Alert.last_seen_at.desc()).limit(limit * 3).all()
    rec = {r.alert_id: r for r in db.query(AlertReceipt).filter(AlertReceipt.user_id == p.user.id,
                                                                AlertReceipt.alert_id.in_([a.id for a in alerts] or [-1])).all()}
    out = [AL.as_dict(a, rec.get(a.id)) for a in alerts]
    if unread_only:
        out = [x for x in out if not x["read_at"]]
    if unacknowledged_only:
        out = [x for x in out if not x["acknowledged_at"]]
    db.commit()
    return {"alerts": out[:limit], "unread": sum(1 for x in out if not x["read_at"]),
            "note": "Satellite-detection alerts are unverified observations, not confirmed emergencies."}


def _alert(db: Session, p: A.Principal, aid: int) -> Alert:
    a = AL.visible(db, p.user, apply_prefs=False).filter(Alert.id == aid).first()
    if a is None:
        raise HTTPException(status_code=404, detail="Alert not found")
    return a


@router.post("/alerts/{aid}/read")
def read_alert(aid: int, p: A.Principal = Depends(A.current_principal), db: Session = Depends(get_db)):
    a = _alert(db, p, aid)
    r = AL.receipt(db, a.id, p.user.id)
    r.read_at = r.read_at or utcnow()
    db.commit()
    return AL.as_dict(a, r)


class AckIn(BaseModel):
    note: str | None = Field(default=None, max_length=500)


@router.post("/alerts/{aid}/acknowledge")
def ack_alert(aid: int, request: Request, body: AckIn | None = None, p: A.Principal = Depends(A.current_principal), db: Session = Depends(get_db)):
    a = _alert(db, p, aid)
    r = AL.receipt(db, a.id, p.user.id)
    now = utcnow()
    r.read_at, r.acknowledged_at, r.ack_note = r.read_at or now, r.acknowledged_at or now, (body.note if body else None) or r.ack_note
    audit(db, p.user, "alert.acknowledge", "alert", a.id, {"type": a.type, "severity": a.severity}, **_ctx(request))
    db.commit()
    return AL.as_dict(a, r)


@router.post("/alerts/read-all")
def read_all(p: A.Principal = Depends(A.current_principal), db: Session = Depends(get_db)):
    n = 0
    for a in AL.visible(db, p.user).all():
        r = AL.receipt(db, a.id, p.user.id)
        if not r.read_at:
            r.read_at, n = utcnow(), n + 1
    db.commit()
    return {"marked_read": n}


class PrefsIn(BaseModel):
    min_severity: Literal["info", "advisory", "warning", "critical"] = "info"
    muted_types: list[Literal["thermal_detection", "data_staleness", "model_failure", "incident_status", "incident_assignment",
                              "resource_assignment"]] = []


@router.get("/alerts/preferences")
def get_prefs(p: A.Principal = Depends(A.current_principal), db: Session = Depends(get_db)):
    pr = AL._prefs(db, p.user.id)
    db.commit()
    return {"min_severity": pr.min_severity, "muted_types": json.loads(pr.muted_types), "types": AL.TYPES, "severities": AL.SEVERITIES}


@router.post("/alerts/preferences")
def set_prefs(body: PrefsIn, request: Request, p: A.Principal = Depends(A.current_principal), db: Session = Depends(get_db)):
    pr = AL._prefs(db, p.user.id)
    pr.min_severity, pr.muted_types = body.min_severity, json.dumps(sorted(set(body.muted_types)))
    audit(db, p.user, "alert.preferences", "user", p.user.id, body.model_dump(), **_ctx(request))
    db.commit()
    return {"min_severity": pr.min_severity, "muted_types": json.loads(pr.muted_types)}


# ---------------------------------------------------------------- reports --------------------------------------------------------
@router.get("/reports/generate/{report_type}")
def generate_report(report_type: str, request: Request, format: Literal["json", "csv", "html"] = "json", incident_id: int | None = None,
                    scenario: str | None = None, days: int = Query(30, ge=1, le=3650), lat: float | None = None, lon: float | None = None,
                    p: A.Principal = Depends(A.require("engine.read")), db: Session = Depends(get_db)):
    if report_type not in REPORT_TYPES:
        raise HTTPException(status_code=404, detail=f"Unknown report type. Available: {', '.join(REPORT_TYPES)}")
    perm = REPORT_TYPES[report_type]["permission"]
    if not p.has(perm):
        raise HTTPException(status_code=403, detail=f"Permission '{perm}' required")
    if report_type == "incident":
        if incident_id is None:
            raise HTTPException(status_code=422, detail="incident_id is required")
        _incident(db, p, incident_id)
    try:
        rep = build_report(db, report_type, p.user, incident_id=incident_id, scenario=scenario, days=days, lat=lat, lon=lon)
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    audit(db, p.user, "report.generate", "report", report_type, {"format": format, "incident_id": incident_id, "scenario": scenario, "days": days},
          **_ctx(request))
    db.commit()
    fname = f"fireline360_{report_type}_{utcnow().strftime('%Y%m%dT%H%M%SZ')}"
    if format == "csv":
        return PlainTextResponse(to_csv(rep), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{fname}.csv"'})
    if format == "html":
        return HTMLResponse(to_html(rep), headers={"Content-Disposition": f'attachment; filename="{fname}.html"'})
    return rep


@router.get("/reports/catalog")
def report_catalog(p: A.Principal = Depends(A.current_principal)):
    return [{"type": k, **{kk: vv for kk, vv in v.items() if kk != "builder"}, "allowed": p.has(v["permission"])} for k, v in REPORT_TYPES.items()]
