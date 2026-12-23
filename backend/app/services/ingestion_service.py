"""Persist external data (FIRMS detections, Open-Meteo snapshots) with de-duplication and audit trail."""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.fire_event import FireEvent
from app.models.weather import IngestionRun, WeatherObservation
from app.services.firms_service import FIRMSClient, FirmsFetchResult
from app.services.weather_service import OpenMeteoClient, WeatherUnavailable

logger = logging.getLogger(__name__)


def _describe(d) -> str:
    return (f"Satellite thermal-anomaly detection by {d.instrument or 'unknown instrument'} "
            f"({d.satellite or 'unknown satellite'}, {d.source}) at {d.detection_time.isoformat()}Z. "
            "Not a confirmed wildfire; requires ground verification.")


def store_firms_result(db: Session, result: FirmsFetchResult, dataset: str = "firms") -> dict[str, Any]:
    inserted = duplicates = 0
    if result.ok and result.detections:
        times = [d.detection_time for d in result.detections]
        existing = {
            (round(r.latitude, 5), round(r.longitude, 5), r.detection_time)
            for r in db.query(FireEvent.latitude, FireEvent.longitude, FireEvent.detection_time)
            .filter(FireEvent.source == result.source, FireEvent.detection_time >= min(times), FireEvent.detection_time <= max(times))
        }
        for d in result.detections:
            key = (round(d.latitude, 5), round(d.longitude, 5), d.detection_time)
            if key in existing:
                duplicates += 1
                continue
            existing.add(key)
            db.add(FireEvent(
                latitude=d.latitude, longitude=d.longitude, detection_time=d.detection_time, source=d.source,
                satellite=d.satellite, instrument=d.instrument,
                satellite_source=f"{d.instrument or 'Unknown'} ({d.satellite or '?'})",
                confidence=d.confidence, confidence_raw=d.confidence_raw, confidence_level=d.confidence_level,
                brightness_temperature=d.brightness_temperature, frp=d.frp, daynight=d.daynight, version=d.version,
                description=_describe(d),
            ))
            inserted += 1
    if not result.from_cache:
        db.add(IngestionRun(dataset=dataset, source=result.source, started_at=result.fetched_at, ok=int(result.ok),
                            fetched=len(result.detections), inserted=inserted, duplicates=duplicates, error=result.error))
    db.commit()
    return {
        "source": result.source, "ok": result.ok, "error": result.error, "fetched": len(result.detections),
        "inserted": inserted, "duplicates": duplicates, "rows_skipped": result.rows_skipped,
        "from_cache": result.from_cache, "fetched_at": result.fetched_at.isoformat() + "Z",
        "status": result.status, "retryable": result.retryable, "retry_after_s": result.retry_after,
    }


def ingest_firms(db: Session, day_range: int = 1, sources: Optional[list[str]] = None, client: Optional[FIRMSClient] = None) -> dict[str, Any]:
    client = client or FIRMSClient()
    if not client.is_configured():
        return {"configured": False, "error": "NASA_FIRMS_MAP_KEY is not configured in backend/.env", "sources": []}
    summaries = [store_firms_result(db, r) for r in client.fetch_live(day_range=day_range, sources=sources)]
    return {
        "configured": True,
        "day_range": day_range,
        "bbox": settings.region_bbox,
        "sources": summaries,
        "all_ok": all(s["ok"] for s in summaries),
        "inserted": sum(s["inserted"] for s in summaries),
    }


def fetch_and_store_current_weather(db: Session, latitude: float, longitude: float, client: Optional[OpenMeteoClient] = None) -> dict[str, Any]:
    client = client or OpenMeteoClient()
    try:
        cur = client.current(latitude, longitude)
    except WeatherUnavailable as exc:
        db.add(IngestionRun(dataset="weather", source="Open-Meteo", ok=0, error=str(exc)))
        db.commit()
        raise
    exists = db.query(WeatherObservation.id).filter(
        WeatherObservation.latitude == cur["latitude"], WeatherObservation.longitude == cur["longitude"],
        WeatherObservation.timestamp == cur["timestamp"]).first()
    if not exists:
        db.add(WeatherObservation(
            latitude=cur["latitude"], longitude=cur["longitude"], timestamp=cur["timestamp"],
            temperature=cur["temperature"], humidity=cur["humidity"], wind_speed=cur["wind_speed"],
            wind_direction=cur["wind_direction"], precipitation=cur["precipitation"], description=cur["description"],
        ))
    db.add(IngestionRun(dataset="weather", source="Open-Meteo", ok=1, fetched=1, inserted=0 if exists else 1, duplicates=1 if exists else 0))
    db.commit()
    return cur


def last_runs(db: Session) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for dataset in ("firms", "weather"):
        last_ok = db.query(IngestionRun).filter(IngestionRun.dataset == dataset, IngestionRun.ok == 1).order_by(IngestionRun.started_at.desc()).first()
        last_any = db.query(IngestionRun).filter(IngestionRun.dataset == dataset).order_by(IngestionRun.started_at.desc()).first()
        out[dataset] = {
            "last_success_utc": last_ok.started_at.isoformat() + "Z" if last_ok else None,
            "last_attempt_utc": last_any.started_at.isoformat() + "Z" if last_any else None,
            "last_attempt_ok": bool(last_any.ok) if last_any else None,
            "last_error": last_any.error if last_any and not last_any.ok else None,
        }
    return out


def utcnow_iso() -> str:
    return datetime.utcnow().isoformat() + "Z"
