from datetime import datetime

from sqlalchemy import Column, DateTime, Float, Integer, String, Text, UniqueConstraint

from app.core.database import Base


class WeatherObservation(Base):
    """Open-Meteo current-conditions snapshot (model output, not a ground station reading)."""

    __tablename__ = "weather_observations"
    __table_args__ = (UniqueConstraint("latitude", "longitude", "timestamp", name="uq_weather_obs"),)

    id = Column(Integer, primary_key=True, index=True)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    timestamp = Column(DateTime, nullable=False, index=True)  # UTC valid time reported by Open-Meteo
    temperature = Column(Float)
    humidity = Column(Float)
    wind_speed = Column(Float)
    wind_direction = Column(Float)
    precipitation = Column(Float)
    description = Column(Text)
    source = Column(String(40), default="Open-Meteo", nullable=False)
    fetched_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class IngestionRun(Base):
    """Audit record of every external data fetch (success or failure)."""

    __tablename__ = "ingestion_runs"

    id = Column(Integer, primary_key=True, index=True)
    dataset = Column(String(20), nullable=False, index=True)  # "firms" or "weather"
    source = Column(String(40), nullable=False)
    started_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    ok = Column(Integer, nullable=False)  # 1/0
    fetched = Column(Integer, default=0)
    inserted = Column(Integer, default=0)
    duplicates = Column(Integer, default=0)
    error = Column(Text)
