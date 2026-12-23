"""Satellite fire-detection endpoints (NASA FIRMS). Detections are NOT confirmed wildfires."""
from collections import Counter
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.fire_event import FireEvent
from app.schemas.fire import FireResponse
from app.services import firms_service
from app.services.ingestion_service import ingest_firms, last_runs

router = APIRouter(tags=["fires"])


def _query(db: Session, days: Optional[int], source: Optional[str], confidence_level: Optional[str]):
    q = db.query(FireEvent)
    if days:
        q = q.filter(FireEvent.detection_time >= datetime.utcnow() - timedelta(days=days))
    if source:
        q = q.filter(FireEvent.source == source)
    if confidence_level:
        q = q.filter(FireEvent.confidence_level == confidence_level)
    return q


@router.get("/fires", response_model=list[FireResponse])
def list_fires(
    days: Optional[int] = Query(None, ge=1, le=7300, description="Only detections from the last N days"),
    source: Optional[str] = None,
    confidence_level: Optional[str] = Query(None, pattern="^(low|nominal|high)$"),
    limit: int = Query(2000, ge=1, le=20000),
    db: Session = Depends(get_db),
):
    """Stored FIRMS detections (from previous ingestions), newest first."""
    return _query(db, days, source, confidence_level).order_by(FireEvent.detection_time.desc()).limit(limit).all()


@router.post("/fires/ingest")
def ingest(day_range: int = Query(1, ge=1, le=5), db: Session = Depends(get_db)):
    """Fetch the latest FIRMS NRT detections for the region and store new ones (de-duplicated)."""
    return ingest_firms(db, day_range=day_range)


@router.get("/fires/live")
def live_fires(day_range: int = Query(1, ge=1, le=5), db: Session = Depends(get_db)):
    """Fetch FIRMS NRT now (cached ~10 min), store new detections, and return detections in that window."""
    summary = ingest_firms(db, day_range=day_range)
    since = datetime.utcnow() - timedelta(days=day_range + 1)
    rows = db.query(FireEvent).filter(FireEvent.detection_time >= since).order_by(FireEvent.detection_time.desc()).all()
    return {
        "ingestion": summary,
        "detections": [FireResponse.model_validate(r).model_dump(mode="json") for r in rows],
        "provenance": firms_service.provenance(),
    }


@router.get("/fires/realtime", include_in_schema=False)
def realtime_alias(day_range: int = Query(1, ge=1, le=5), db: Session = Depends(get_db)):
    return live_fires(day_range=day_range, db=db)


@router.get("/fires/stats")
def fire_stats(days: int = Query(30, ge=1, le=7300), db: Session = Depends(get_db)):
    rows = _query(db, days, None, None).all()
    by_date = Counter(r.detection_time.date().isoformat() for r in rows)
    start = (datetime.utcnow() - timedelta(days=days - 1)).date()
    series = [{"date": (start + timedelta(days=i)).isoformat(), "count": by_date.get((start + timedelta(days=i)).isoformat(), 0)} for i in range(days)]
    frp = [r.frp for r in rows if r.frp is not None]
    return {
        "period_days": days,
        "total_detections": len(rows),
        "daily": series,
        "by_source": dict(Counter(r.source for r in rows)),
        "by_confidence_level": dict(Counter(r.confidence_level or "unknown" for r in rows)),
        "by_daynight": dict(Counter({"D": "day", "N": "night"}.get(r.daynight or "", "unknown") for r in rows)),
        "frp_mw": {"sum": round(sum(frp), 2), "max": max(frp) if frp else None, "mean": round(sum(frp) / len(frp), 2) if frp else None},
        "first_detection_utc": min((r.detection_time for r in rows), default=None),
        "last_detection_utc": max((r.detection_time for r in rows), default=None),
        "ingestion": last_runs(db)["firms"],
        "note": "Counts reflect stored detections only; gaps in ingestion or satellite coverage are not evidence of no fire.",
    }


@router.get("/fires/{fire_id}", response_model=FireResponse)
def get_fire(fire_id: int, db: Session = Depends(get_db)):
    fire = db.query(FireEvent).filter(FireEvent.id == fire_id).first()
    if not fire:
        raise HTTPException(status_code=404, detail="Fire detection not found")
    return fire
