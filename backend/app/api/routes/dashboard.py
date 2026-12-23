"""Dashboard aggregates computed only from stored data (no fabricated values)."""
from collections import Counter
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.models.fire_event import FireEvent
from app.models.weather import WeatherObservation
from app.services import heuristic_risk
from app.services.ingestion_service import last_runs
from app.ml.inference_service import get_ml_service

router = APIRouter(tags=["dashboard"])


@router.get("/dashboard/summary")
def dashboard_summary(db: Session = Depends(get_db)):
    now = datetime.utcnow()
    total = db.query(FireEvent).count()
    last_24h = db.query(FireEvent).filter(FireEvent.detection_time >= now - timedelta(hours=24)).all()
    last_7d = db.query(FireEvent).filter(FireEvent.detection_time >= now - timedelta(days=7)).all()
    latest_fire = db.query(FireEvent).order_by(FireEvent.detection_time.desc()).first()
    latest_weather = db.query(WeatherObservation).order_by(WeatherObservation.timestamp.desc()).first()

    weather = None
    heuristic = heuristic_risk.assess(None, None, None, None)
    if latest_weather:
        weather = {
            "temperature": latest_weather.temperature, "humidity": latest_weather.humidity,
            "wind_speed": latest_weather.wind_speed, "wind_direction": latest_weather.wind_direction,
            "precipitation": latest_weather.precipitation, "description": latest_weather.description,
            "timestamp": latest_weather.timestamp.isoformat() + "Z",
            "age_minutes": int((now - latest_weather.timestamp).total_seconds() // 60),
            "source": latest_weather.source,
        }
        heuristic = heuristic_risk.assess(latest_weather.temperature, latest_weather.humidity, latest_weather.wind_speed, latest_weather.precipitation)

    return {
        "generated_at_utc": now.isoformat() + "Z",
        "region": {"name": settings.region_name, "bbox": settings.region_bbox},
        "detections": {
            "total_stored": total,
            "last_24h": len(last_24h),
            "last_7d": len(last_7d),
            "last_24h_by_confidence": dict(Counter(f.confidence_level or "unknown" for f in last_24h)),
            "latest_detection_utc": latest_fire.detection_time.isoformat() + "Z" if latest_fire else None,
            "note": "Satellite thermal anomalies (NASA FIRMS), not confirmed wildfires.",
        },
        "latest_weather": weather,
        "heuristic_assessment": heuristic,
        "ml_status": get_ml_service().get_model_status(),
        "ingestion": last_runs(db),
        "firms_configured": settings.firms_configured,
    }
