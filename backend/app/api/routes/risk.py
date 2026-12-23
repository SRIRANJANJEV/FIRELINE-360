"""Risk endpoints. Heuristic assessment and validated ML predictions are kept strictly separate."""
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.models.fire_event import FireEvent
from app.schemas.risk import RiskPredictionRequest
from app.services import heuristic_risk
from app.services.ingestion_service import fetch_and_store_current_weather
from app.services.weather_service import WeatherUnavailable
from app.ml.inference_service import get_ml_service

router = APIRouter(tags=["risk"])


@router.get("/risk/overview")
def risk_overview(
    latitude: Optional[float] = Query(None, ge=-90, le=90),
    longitude: Optional[float] = Query(None, ge=-180, le=180),
    db: Session = Depends(get_db),
):
    lat = settings.default_latitude if latitude is None else latitude
    lon = settings.default_longitude if longitude is None else longitude
    weather, weather_error = None, None
    try:
        weather = fetch_and_store_current_weather(db, lat, lon)
    except WeatherUnavailable as exc:
        weather_error = str(exc)

    heuristic = heuristic_risk.assess(
        weather and weather["temperature"], weather and weather["humidity"],
        weather and weather["wind_speed"], weather and weather["precipitation"],
    ) if weather else heuristic_risk.assess(None, None, None, None)

    since = datetime.utcnow() - timedelta(hours=48)
    recent = db.query(FireEvent).filter(FireEvent.detection_time >= since).order_by(FireEvent.detection_time.desc()).all()
    ml = get_ml_service()
    return {
        "assessment_timestamp": datetime.utcnow().isoformat() + "Z",
        "location": {"latitude": lat, "longitude": lon, "region": settings.region_name},
        "weather": (
            {**{k: weather[k] for k in ("temperature", "humidity", "wind_speed", "wind_direction", "precipitation", "description")},
             "timestamp": weather["timestamp"].isoformat() + "Z", "source": "Open-Meteo",
             "age_minutes": int((datetime.utcnow() - weather["timestamp"]).total_seconds() // 60)}
            if weather else {"available": False, "error": weather_error}
        ),
        "heuristic_assessment": heuristic,
        "ml_status": ml.get_model_status(),
        "satellite_detections_48h": {
            "stored_count": len(recent),
            "high_confidence": sum(1 for r in recent if r.confidence_level == "high"),
            "note": "From stored FIRMS ingestions. Detections are unverified thermal anomalies; zero stored detections is not evidence of no fire.",
        },
    }


@router.post("/risk/predict")
def predict_risk(data: RiskPredictionRequest):
    """Heuristic assessment for user-supplied weather values. The ML model needs a 30-day weather
    history per grid cell, so it is not applied to single ad-hoc inputs (see /risk/ml-forecast)."""
    return {
        "input": data.model_dump(),
        "heuristic_assessment": heuristic_risk.assess(data.temperature, data.humidity, data.wind_speed, data.precipitation),
        "ml_prediction": None,
        "ml_note": "ML predictions are produced per grid cell from live weather history: GET /api/risk/ml-forecast",
        "assessment_timestamp": datetime.utcnow().isoformat() + "Z",
    }


@router.get("/risk/model-status")
def model_status():
    return get_ml_service().get_model_status()


@router.get("/risk/ml-forecast")
def ml_forecast():
    """Validated ML output: per-cell probability of a satellite thermal-anomaly detection (today, tomorrow; UTC).
    Separate from the heuristic assessment. Requires 30-day weather history, so it is not offered for single readings."""
    return get_ml_service().predict_grid()


@router.get("/risk/ml-forecast/point")
def ml_forecast_point(latitude: float = Query(..., ge=-90, le=90), longitude: float = Query(..., ge=-180, le=180)):
    """ML forecast for the grid cell containing a point. Same quantity as /risk/ml-forecast."""
    return get_ml_service().point_forecast(latitude, longitude)
