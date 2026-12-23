"""Reports built from stored data, with CSV export of FIRMS detections."""
import csv
import io
from collections import Counter
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.models.fire_event import FireEvent
from app.models.weather import WeatherObservation
from app.services import firms_service, heuristic_risk, weather_service
from app.services.ingestion_service import last_runs
from app.ml.inference_service import get_ml_service

router = APIRouter(tags=["reports"])

CSV_FIELDS = ["id", "detection_time", "latitude", "longitude", "source", "satellite", "instrument",
              "confidence_raw", "confidence_level", "brightness_temperature", "frp", "daynight", "version"]


@router.get("/reports/summary")
def reports_summary(days: int = Query(7, ge=1, le=7300), db: Session = Depends(get_db)):
    now = datetime.utcnow()
    since = now - timedelta(days=days)
    fires = db.query(FireEvent).filter(FireEvent.detection_time >= since).order_by(FireEvent.detection_time.desc()).all()
    weather = db.query(WeatherObservation).filter(WeatherObservation.timestamp >= since).order_by(WeatherObservation.timestamp.desc()).all()
    latest_w = weather[0] if weather else None
    temps = [w.temperature for w in weather if w.temperature is not None]
    hums = [w.humidity for w in weather if w.humidity is not None]
    return {
        "report_generated_utc": now.isoformat() + "Z",
        "period": {"days": days, "from_utc": since.isoformat() + "Z", "to_utc": now.isoformat() + "Z"},
        "region": {"name": settings.region_name, "bbox": settings.region_bbox},
        "satellite_detections": {
            "count": len(fires),
            "by_day": dict(sorted(Counter(f.detection_time.date().isoformat() for f in fires).items())),
            "by_source": dict(Counter(f.source for f in fires)),
            "by_confidence_level": dict(Counter(f.confidence_level or "unknown" for f in fires)),
            "top_frp": [
                {"id": f.id, "detection_time_utc": f.detection_time.isoformat() + "Z", "latitude": f.latitude,
                 "longitude": f.longitude, "frp_mw": f.frp, "confidence_level": f.confidence_level, "source": f.source}
                for f in sorted((f for f in fires if f.frp is not None), key=lambda f: f.frp, reverse=True)[:10]
            ],
        },
        "weather": {
            "snapshots": len(weather),
            "temperature_range_c": [min(temps), max(temps)] if temps else None,
            "humidity_range_pct": [min(hums), max(hums)] if hums else None,
            "latest": {"timestamp_utc": latest_w.timestamp.isoformat() + "Z", "temperature": latest_w.temperature,
                       "humidity": latest_w.humidity, "wind_speed": latest_w.wind_speed, "precipitation": latest_w.precipitation} if latest_w else None,
        },
        "current_heuristic_assessment": heuristic_risk.assess(
            latest_w.temperature, latest_w.humidity, latest_w.wind_speed, latest_w.precipitation) if latest_w else heuristic_risk.assess(None, None, None, None),
        "ml_status": get_ml_service().get_model_status(),
        "ingestion": last_runs(db),
        "provenance": {"fires": firms_service.provenance(), "weather": weather_service.provenance()},
        "disclaimer": "Generated from stored platform data. Satellite detections are unverified; this report is not an official emergency notice.",
    }


@router.get("/reports/fires.csv")
def fires_csv(days: int = Query(7, ge=1, le=7300), db: Session = Depends(get_db)):
    since = datetime.utcnow() - timedelta(days=days)
    rows = db.query(FireEvent).filter(FireEvent.detection_time >= since).order_by(FireEvent.detection_time.desc()).all()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(CSV_FIELDS)
    for r in rows:
        w.writerow([getattr(r, f).isoformat() + "Z" if f == "detection_time" else getattr(r, f) for f in CSV_FIELDS])
    buf.seek(0)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="firms_detections_{days}d.csv"'})
