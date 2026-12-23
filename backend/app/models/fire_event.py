from datetime import datetime

from sqlalchemy import Column, DateTime, Float, Integer, String, Text, UniqueConstraint

from app.core.database import Base


class FireEvent(Base):
    """A NASA FIRMS satellite thermal-anomaly detection (NOT a confirmed wildfire)."""

    __tablename__ = "fire_events"
    __table_args__ = (UniqueConstraint("source", "latitude", "longitude", "detection_time", name="uq_fire_detection"),)

    id = Column(Integer, primary_key=True, index=True)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    detection_time = Column(DateTime, nullable=False, index=True)  # UTC acquisition time from FIRMS
    source = Column(String(40), nullable=False, index=True)  # FIRMS product, e.g. VIIRS_NOAA20_NRT
    satellite = Column(String(20))
    instrument = Column(String(20))
    satellite_source = Column(String(50), nullable=False)  # human-readable "instrument (satellite)"
    confidence = Column(Float)  # numeric confidence (MODIS only)
    confidence_raw = Column(String(10))  # value exactly as delivered by FIRMS
    confidence_level = Column(String(10), index=True)  # low / nominal / high
    brightness_temperature = Column(Float)  # Kelvin
    frp = Column(Float)  # fire radiative power, MW
    daynight = Column(String(1))
    version = Column(String(20))
    description = Column(Text)
    ingested_at = Column(DateTime, default=datetime.utcnow, nullable=False)
