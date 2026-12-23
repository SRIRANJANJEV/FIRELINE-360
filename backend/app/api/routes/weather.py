"""Weather endpoints (Open-Meteo)."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.models.weather import WeatherObservation
from app.schemas.weather import WeatherResponse
from app.services import weather_service
from app.services.ingestion_service import fetch_and_store_current_weather
from app.services.weather_service import OpenMeteoClient, WeatherUnavailable

router = APIRouter(tags=["weather"])


@router.get("/weather/current")
def current_weather(
    latitude: Optional[float] = Query(None, ge=-90, le=90),
    longitude: Optional[float] = Query(None, ge=-180, le=180),
    db: Session = Depends(get_db),
):
    lat = settings.default_latitude if latitude is None else latitude
    lon = settings.default_longitude if longitude is None else longitude
    try:
        cur = fetch_and_store_current_weather(db, lat, lon)
    except WeatherUnavailable as exc:
        raise HTTPException(status_code=503, detail=f"Weather data unavailable: {exc}")
    return {**cur, "timestamp": cur["timestamp"].isoformat() + "Z", "provenance": weather_service.provenance()}


@router.get("/weather/forecast")
def weather_forecast(
    latitude: Optional[float] = Query(None, ge=-90, le=90),
    longitude: Optional[float] = Query(None, ge=-180, le=180),
    hours: int = Query(24, ge=1, le=168),
):
    lat = settings.default_latitude if latitude is None else latitude
    lon = settings.default_longitude if longitude is None else longitude
    try:
        return OpenMeteoClient().hourly_forecast(lat, lon, hours)
    except WeatherUnavailable as exc:
        raise HTTPException(status_code=503, detail=f"Weather forecast unavailable: {exc}")


@router.get("/weather", response_model=list[WeatherResponse])
def weather_history(limit: int = Query(200, ge=1, le=5000), db: Session = Depends(get_db)):
    """Stored Open-Meteo snapshots, newest first."""
    return db.query(WeatherObservation).order_by(WeatherObservation.timestamp.desc()).limit(limit).all()


@router.get("/weather/{weather_id}", response_model=WeatherResponse)
def weather_record(weather_id: int, db: Session = Depends(get_db)):
    rec = db.query(WeatherObservation).filter(WeatherObservation.id == weather_id).first()
    if not rec:
        raise HTTPException(status_code=404, detail="Weather record not found")
    return rec
