"""NASA FIRMS API Monitor - direct NASA FIRMS API integration for the monitor page.

This module provides endpoints that query NASA FIRMS directly and return
sanitised diagnostics and raw detection data for the API monitor UI.
"""
from __future__ import annotations

import time
from datetime import date, datetime, timedelta
from typing import Any, Optional

from fastapi import HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.intelligence import geo
from app.intelligence.contracts import envelope
from app.platform import auth as A
from app.platform.timeutil import iso_z, utcnow
from app.services.firms_service import FIRMSClient, SOURCES, provenance

READ = A.require("engine.read")


class FirmsMonitorRequest(BaseModel):
    source: str = Field(..., description="FIRMS source (e.g., VIIRS_NOAA20_NRT)")
    bbox: Optional[str] = Field(None, description="Bounding box: west,south,east,north")
    day_range: int = Field(1, ge=1, le=5, description="Number of days (1-5)")
    start_date: Optional[str] = Field(None, description="Start date (YYYY-MM-DD)")


class FirmsMonitorResponse(BaseModel):
    source: str
    source_label: str
    ok: bool
    error: Optional[str] = None
    status: Optional[int] = None
    duration_ms: Optional[float] = None
    from_cache: bool = False
    fetched_at: str
    detections_count: int
    rows_skipped: int
    latest_observation: Optional[str] = None
    detections: list[dict[str, Any]] = Field(default_factory=list)
    diagnostics: dict[str, Any] = Field(default_factory=dict)


def format_detection(d: Any) -> dict[str, Any]:
    """Format a FirmsDetection for the monitor UI."""
    return {
        "latitude": d.latitude,
        "longitude": d.longitude,
        "brightness_temperature": d.brightness_temperature,
        "frp": d.frp,
        "acquisition_date": d.detection_time.strftime("%Y-%m-%d"),
        "acquisition_time": d.detection_time.strftime("%H%M"),
        "acquisition_datetime": iso_z(d.detection_time),
        "satellite": d.satellite,
        "instrument": d.instrument,
        "confidence_raw": d.confidence_raw,
        "confidence_level": d.confidence_level,
        "confidence_numeric": d.confidence,
        "daynight": d.daynight,
        "version": d.version,
    }


def api_health() -> dict[str, Any]:
    """Return NASA FIRMS API health status."""
    client = FIRMSClient()
    return {
        "configured": client.is_configured(),
        "map_key_present": bool(settings.nasa_firms_map_key),
        "live_sources": [s.strip() for s in settings.firms_live_sources.split(",") if s.strip()],
        "cache_ttl_seconds": settings.firms_cache_ttl_seconds,
        "timeout_seconds": settings.firms_timeout_seconds,
        "default_bbox": settings.region_bbox,
        "available_sources": list(SOURCES.keys()),
    }


def fetch_live_data(
    source: str,
    bbox: Optional[str] = None,
    day_range: int = 1,
    start_date: Optional[date] = None,
    use_cache: bool = False,
) -> FirmsMonitorResponse:
    """Fetch live data from NASA FIRMS API."""
    client = FIRMSClient()
    start = time.time()
    
    result = client.fetch_area(
        source=source,
        bbox=bbox,
        day_range=day_range,
        start_date=start_date,
        use_cache=use_cache,
    )
    
    duration_ms = (time.time() - start) * 1000
    
    latest_obs = None
    if result.detections:
        latest_obs = max(d.detection_time for d in result.detections)
    
    return FirmsMonitorResponse(
        source=result.source,
        source_label=SOURCES.get(result.source, result.source),
        ok=result.ok,
        error=result.error,
        status=result.status,
        duration_ms=duration_ms,
        from_cache=result.from_cache,
        fetched_at=iso_z(result.fetched_at),
        detections_count=len(result.detections),
        rows_skipped=result.rows_skipped,
        latest_observation=iso_z(latest_obs) if latest_obs else None,
        detections=[format_detection(d) for d in result.detections],
        diagnostics={
            "retryable": result.retryable,
            "retry_after_seconds": result.retry_after,
        },
    )
