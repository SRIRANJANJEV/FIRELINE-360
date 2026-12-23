from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict


class WeatherResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: Optional[int] = None
    latitude: float
    longitude: float
    timestamp: datetime  # UTC
    temperature: Optional[float] = None
    humidity: Optional[float] = None
    wind_speed: Optional[float] = None  # km/h
    wind_direction: Optional[float] = None
    precipitation: Optional[float] = None
    description: Optional[str] = None
    source: Optional[str] = "Open-Meteo"
