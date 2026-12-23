"""Alert centre: generation with de-duplication, visibility, receipts and preferences.

Rules:
- Satellite detections produce at most one ADVISORY alert per ~5 km cluster per UTC day, labelled
  'unverified_observation'. Repeat detections only increase `occurrences`. They are never 'critical' and never
  described as a confirmed fire.
- Incident alerts come only from human actions (status changes, assignments) and carry 'human_confirmed' only when the
  incident status is confirmed or later.
- Stale feeds and model failures produce one alert per source per day / per failed run.
"""
from __future__ import annotations

import json
from datetime import timedelta

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.operations.models import Alert, AlertReceipt, NotificationPreference
from app.platform.timeutil import iso_z, utcnow

SEVERITIES = ["info", "advisory", "warning", "critical"]
RANK = {s: i for i, s in enumerate(SEVERITIES)}
TYPES = ["thermal_detection", "data_staleness", "model_failure", "incident_status", "incident_assignment", "resource_assignment"]
CLUSTER_DEG = 0.05  # ~5 km
STATUS_SEVERITY = {"reported": "advisory", "under_investigation": "advisory", "confirmed": "warning", "active_response": "critical",
                   "monitoring": "info", "resolved": "info", "archived": "info", "draft": "info"}


def upsert(db: Session, *, key: str, type: str, severity: str, source: str, title: str, message: str, verification: str,
           organisation_id: int | None = None, target_user_id: int | None = None, incident_id: int | None = None, related=None) -> Alert:
    """Create an alert or, if the same key exists, record another occurrence (no duplicate)."""
    assert type in TYPES and severity in SEVERITIES
    db.flush()
    a = db.query(Alert).filter_by(dedupe_key=key).first()
    now = utcnow()
    if a is None:
        a = Alert(dedupe_key=key, type=type, severity=severity, source=source, title=title, message=message, verification=verification,
                  organisation_id=organisation_id, target_user_id=target_user_id, incident_id=incident_id,
                  related_ref=json.dumps(related, default=str) if related is not None else None, first_seen_at=now, last_seen_at=now)
        db.add(a)
    else:
        a.last_seen_at, a.message = now, message
        if related is not None:
            a.related_ref = json.dumps(related, default=str)
    return a


def emit_incident_status(db: Session, inc, to_status: str, actor_email: str, event_id: int | None) -> None:
    upsert(db, key=f"incident:{inc.id}:status:{to_status}:{event_id or utcnow().isoformat()}", type="incident_status",
           severity=STATUS_SEVERITY.get(to_status, "info"), source="incident_command",
           title=f"{inc.public_id} → {to_status.replace('_', ' ')}", message=f"{inc.title} (by {actor_email})",
           verification="human_confirmed" if to_status in ("confirmed", "active_response", "monitoring") else "not_applicable",
           organisation_id=inc.organisation_id, incident_id=inc.id)


def emit_assignment(db: Session, inc, assignee_id: int | None, actor_email: str) -> None:
    if assignee_id is None:
        return
    upsert(db, key=f"incident:{inc.id}:assigned:{assignee_id}:{utcnow().isoformat()}", type="incident_assignment", severity="warning",
           source="incident_command", title=f"You are responsible for {inc.public_id}", message=f"{inc.title} (assigned by {actor_email})",
           verification="not_applicable", organisation_id=inc.organisation_id, target_user_id=assignee_id, incident_id=inc.id)


def refresh_system_alerts(db: Session, now=None) -> dict:
    """Generate de-duplicated alerts from satellite detections, stale feeds and model failures."""
    from app.core.config import settings
    from app.intelligence.sources import inventory
    from app.models.fire_event import FireEvent
    from app.platform.models import PredictionRecord

    now = now or utcnow()
    w, s, e, n = settings.bbox_tuple
    made = {"thermal_clusters": 0, "stale_sources": 0, "model_failures": 0}
    rows = db.query(FireEvent).filter(FireEvent.detection_time >= now - timedelta(hours=24), FireEvent.longitude.between(w, e),
                                      FireEvent.latitude.between(s, n)).all()
    clusters: dict[str, list] = {}
    for r in rows:
        key = f"thermal:{r.detection_time.date().isoformat()}:{int(r.latitude // CLUSTER_DEG)}:{int(r.longitude // CLUSTER_DEG)}"
        clusters.setdefault(key, []).append(r)
    for key, det in clusters.items():
        high = sum(1 for d in det if d.confidence_level == "high")
        a = upsert(db, key=key, type="thermal_detection", severity="advisory", source="nasa_firms",
                   title=f"Unverified satellite thermal detection{'s' if len(det) > 1 else ''} near {det[0].latitude:.2f}, {det[0].longitude:.2f}",
                   message=f"{len(det)} detection(s), {high} high-confidence, latest {iso_z(max(d.detection_time for d in det))}. "
                           "A thermal anomaly is not a confirmed fire; verify before acting.",
                   verification="unverified_observation", related=[f"fire_event:{d.id}" for d in det])
        a.occurrences = len(det)
        made["thermal_clusters"] += 1
    for src in inventory(db):
        if src["status"].get("freshness") == "stale" and src["live_threshold_minutes"]:
            upsert(db, key=f"stale:{src['id']}:{now.date().isoformat()}", type="data_staleness", severity="warning", source=src["id"],
                   title=f"Data feed stale: {src['name']}", message=f"Newest data {src['status'].get('data_as_of')} "
                   f"({src['status'].get('age_minutes')} min old; live threshold {src['live_threshold_minutes']} min).", verification="system")
            made["stale_sources"] += 1
    for r in db.query(PredictionRecord).filter(PredictionRecord.status == "failed", PredictionRecord.created_at >= now - timedelta(hours=24)).all():
        upsert(db, key=f"model_failure:{r.id}", type="model_failure", severity="warning", source=f"engine:{r.engine}",
               title=f"{r.engine} model run failed", message=(r.error or "")[:400], verification="system")
        made["model_failures"] += 1
    return made


def _prefs(db: Session, user_id: int) -> NotificationPreference:
    """Get or atomically create the user's preferences (concurrent first requests must not collide)."""
    p = db.get(NotificationPreference, user_id)
    if p is None:
        from app.core.upsert import insert_ignore
        from app.platform.timeutil import utcnow
        insert_ignore(db, NotificationPreference.__table__, {"user_id": user_id, "min_severity": "info", "muted_types": "[]",
                                                             "updated_at": utcnow()}, ["user_id"])
        p = db.get(NotificationPreference, user_id)
    return p


def visible(db: Session, user, apply_prefs: bool = True):
    q = db.query(Alert)
    if user.role != "super_admin":
        q = q.filter(or_(Alert.organisation_id.is_(None), Alert.organisation_id == user.organisation_id))
    q = q.filter(or_(Alert.target_user_id.is_(None), Alert.target_user_id == user.id))
    if apply_prefs:
        p = _prefs(db, user.id)
        muted = json.loads(p.muted_types or "[]")
        if muted:
            q = q.filter(~Alert.type.in_(muted))
        allowed = [s for s in SEVERITIES if RANK[s] >= RANK[p.min_severity]]
        q = q.filter(Alert.severity.in_(allowed))
    return q


def receipt(db: Session, alert_id: int, user_id: int) -> AlertReceipt:
    r = db.query(AlertReceipt).filter_by(alert_id=alert_id, user_id=user_id).first()
    if r is None:
        r = AlertReceipt(alert_id=alert_id, user_id=user_id)
        db.add(r)
        db.flush()
    return r


def as_dict(a: Alert, r: AlertReceipt | None) -> dict:
    return {"id": a.id, "type": a.type, "severity": a.severity, "source": a.source, "title": a.title, "message": a.message,
            "verification": a.verification, "organisation_id": a.organisation_id, "incident_id": a.incident_id,
            "related_ref": json.loads(a.related_ref) if a.related_ref else None, "occurrences": a.occurrences,
            "first_seen_at": iso_z(a.first_seen_at), "last_seen_at": iso_z(a.last_seen_at),
            "read_at": iso_z(r.read_at) if r else None, "acknowledged_at": iso_z(r.acknowledged_at) if r else None,
            "ack_note": r.ack_note if r else None}
