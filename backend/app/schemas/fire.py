from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict


class FireResponse(BaseModel):
    """NASA FIRMS satellite thermal-anomaly detection (not a confirmed wildfire)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    latitude: float
    longitude: float
    detection_time: datetime  # UTC
    source: str
    satellite: Optional[str] = None
    instrument: Optional[str] = None
    satellite_source: str
    confidence: Optional[float] = None
    confidence_raw: Optional[str] = None
    confidence_level: Optional[str] = None
    brightness_temperature: Optional[float] = None  # Kelvin
    frp: Optional[float] = None
    daynight: Optional[str] = None
    version: Optional[str] = None
    description: Optional[str] = None
    ingested_at: Optional[datetime] = None
