from typing import Optional

from pydantic import BaseModel, Field


class RiskPredictionRequest(BaseModel):
    temperature: float = Field(..., ge=-50, le=60, description="°C")
    humidity: float = Field(..., ge=0, le=100, description="%")
    wind_speed: float = Field(..., ge=0, le=300, description="km/h")
    precipitation: float = Field(..., ge=0, le=1000, description="mm")
    latitude: Optional[float] = Field(None, ge=-90, le=90)
    longitude: Optional[float] = Field(None, ge=-180, le=180)
