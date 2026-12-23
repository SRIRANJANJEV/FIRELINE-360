"""NASA FIRMS client (official area CSV API).

API: https://firms.modaps.eosdis.nasa.gov/api/area/csv/[MAP_KEY]/[SOURCE]/[AREA]/[DAY_RANGE]/[DATE]

IMPORTANT
- FIRMS records are satellite thermal-anomaly detections. They are NOT confirmed wildfires.
- An empty response only means no detection was returned for that query (clouds, overpass
  timing, detection limits or outages can hide fires). It is never proof that no fire exists.
- The MAP_KEY is read from backend configuration only and is never logged or returned.
"""
from __future__ import annotations

import csv
import io
import logging
import threading
import time
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Optional

import requests

from app.core.config import settings

logger = logging.getLogger(__name__)

FIRMS_AREA_URL = "https://firms.modaps.eosdis.nasa.gov/api/area/csv"

SOURCES = {
    "MODIS_NRT": "MODIS (Terra/Aqua) Near Real-Time",
    "MODIS_SP": "MODIS (Terra/Aqua) Standard Processing",
    "VIIRS_SNPP_NRT": "VIIRS Suomi-NPP Near Real-Time",
    "VIIRS_SNPP_SP": "VIIRS Suomi-NPP Standard Processing",
    "VIIRS_NOAA20_NRT": "VIIRS NOAA-20 Near Real-Time",
    "VIIRS_NOAA20_SP": "VIIRS NOAA-20 Standard Processing",
    "VIIRS_NOAA21_NRT": "VIIRS NOAA-21 Near Real-Time",
    "VIIRS_NOAA21_SP": "VIIRS NOAA-21 Standard Processing",
}

VIIRS_CONFIDENCE = {"l": "low", "n": "nominal", "h": "high"}


def _redact(text: str) -> str:
    key = settings.nasa_firms_map_key
    if key:
        text = text.replace(key, "<MAP_KEY>")
    return text


def modis_confidence_level(value: float) -> str:
    """FIRMS guidance for MODIS: <30 low, 30-79 nominal, >=80 high."""
    if value < 30:
        return "low"
    if value < 80:
        return "nominal"
    return "high"


@dataclass
class FirmsDetection:
    latitude: float
    longitude: float
    detection_time: datetime  # UTC, naive
    source: str  # FIRMS product, e.g. VIIRS_NOAA20_NRT
    satellite: Optional[str]
    instrument: Optional[str]
    confidence_raw: str
    confidence_level: Optional[str]
    confidence: Optional[float]  # numeric only where FIRMS provides it (MODIS)
    brightness_temperature: Optional[float]  # Kelvin (bright_ti4 for VIIRS, brightness for MODIS)
    frp: Optional[float]  # Fire radiative power, MW
    daynight: Optional[str]
    version: Optional[str]

    def as_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


@dataclass
class FirmsFetchResult:
    source: str
    ok: bool
    detections: list[FirmsDetection] = field(default_factory=list)
    error: Optional[str] = None
    fetched_at: datetime = field(default_factory=datetime.utcnow)
    from_cache: bool = False
    rows_skipped: int = 0
    status: Optional[int] = None  # HTTP status of the provider response, when one was received
    retryable: bool = True  # False for permanent failures (bad key, bad request, unsupported source)
    retry_after: Optional[float] = None  # provider Retry-After in seconds (rate limiting), if sent


def _to_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    s = str(value).strip()
    if s == "" or s.lower() == "nan":
        return None
    try:
        return float(s)
    except ValueError:
        return None


def parse_firms_csv(text: str, source: str, bbox: Optional[tuple[float, float, float, float]] = None) -> tuple[list[FirmsDetection], int]:
    """Parse a FIRMS area CSV body. Returns (detections, skipped_row_count).

    Rows with missing/invalid coordinates or timestamps are skipped, never filled with defaults.
    """
    reader = csv.DictReader(io.StringIO(text))
    detections: list[FirmsDetection] = []
    skipped = 0
    for row in reader:
        lat = _to_float(row.get("latitude"))
        lon = _to_float(row.get("longitude"))
        acq_date = (row.get("acq_date") or "").strip()
        acq_time = (row.get("acq_time") or "").strip()
        if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180) or not acq_date or not acq_time:
            skipped += 1
            continue
        if bbox is not None:
            w, s, e, n = bbox
            if not (w <= lon <= e and s <= lat <= n):
                skipped += 1
                continue
        try:
            detection_time = datetime.strptime(f"{acq_date} {acq_time.zfill(4)}", "%Y-%m-%d %H%M")
        except ValueError:
            skipped += 1
            continue

        conf_raw = (row.get("confidence") or "").strip()
        conf_num: Optional[float] = None
        conf_level: Optional[str] = None
        if conf_raw.lower() in VIIRS_CONFIDENCE:
            conf_level = VIIRS_CONFIDENCE[conf_raw.lower()]
        else:
            conf_num = _to_float(conf_raw)
            if conf_num is not None:
                conf_level = modis_confidence_level(conf_num)

        brightness = _to_float(row.get("bright_ti4")) if "bright_ti4" in row else _to_float(row.get("brightness"))

        detections.append(
            FirmsDetection(
                latitude=lat,
                longitude=lon,
                detection_time=detection_time,
                source=source,
                satellite=(row.get("satellite") or None),
                instrument=(row.get("instrument") or ("VIIRS" if source.startswith("VIIRS") else "MODIS")),
                confidence_raw=conf_raw,
                confidence_level=conf_level,
                confidence=conf_num,
                brightness_temperature=brightness,
                frp=_to_float(row.get("frp")),
                daynight=(row.get("daynight") or None),
                version=(row.get("version") or None),
            )
        )
    return detections, skipped


class FIRMSClient:
    """Thin, cached client for the FIRMS area CSV endpoint."""

    _cache: dict[tuple, tuple[float, FirmsFetchResult]] = {}
    _lock = threading.Lock()

    def __init__(self, session: Optional[requests.Session] = None):
        self.session = session or requests.Session()

    @staticmethod
    def is_configured() -> bool:
        return settings.firms_configured

    def fetch_area(
        self,
        source: str,
        bbox: Optional[str] = None,
        day_range: int = 1,
        start_date: Optional[date] = None,
        use_cache: bool = True,
    ) -> FirmsFetchResult:
        if source not in SOURCES:
            return FirmsFetchResult(source=source, ok=False, error=f"Unsupported FIRMS source '{source}'", retryable=False)
        if not self.is_configured():
            return FirmsFetchResult(source=source, ok=False, error="NASA_FIRMS_MAP_KEY is not configured in backend/.env", retryable=False)
        if not 1 <= day_range <= 5:
            return FirmsFetchResult(source=source, ok=False, error="day_range must be between 1 and 5 (FIRMS API limit)", retryable=False)

        bbox = bbox or settings.region_bbox
        bbox_t = tuple(float(x) for x in bbox.split(","))
        cache_key = (source, bbox, day_range, start_date.isoformat() if start_date else None)
        now = time.time()
        if use_cache:
            with self._lock:
                hit = self._cache.get(cache_key)
            if hit and now - hit[0] < settings.firms_cache_ttl_seconds:
                cached = hit[1]
                return FirmsFetchResult(**{**cached.__dict__, "from_cache": True})

        url = f"{FIRMS_AREA_URL}/{settings.nasa_firms_map_key}/{source}/{bbox}/{day_range}"
        if start_date:
            url += f"/{start_date.isoformat()}"

        try:
            resp = self.session.get(url, timeout=settings.firms_timeout_seconds)
        except requests.Timeout:
            return FirmsFetchResult(source=source, ok=False, error=f"FIRMS request timed out after {settings.firms_timeout_seconds}s")
        except requests.RequestException as exc:
            return FirmsFetchResult(source=source, ok=False, error=_redact(f"FIRMS network error: {type(exc).__name__}"))

        body = resp.text or ""
        if resp.status_code != 200:
            from app.intelligence.ingestion import http_retryable, parse_retry_after
            msg = body.strip().splitlines()[0][:200] if body.strip() else ""
            return FirmsFetchResult(source=source, ok=False, error=_redact(f"FIRMS HTTP {resp.status_code}: {msg}"), status=resp.status_code,
                                    retryable=http_retryable(resp.status_code), retry_after=parse_retry_after((getattr(resp, "headers", None) or {}).get("Retry-After")))

        first_line = body.lstrip().splitlines()[0] if body.strip() else ""
        if "latitude" not in first_line:
            # FIRMS returns plain-text errors (e.g. "Invalid MAP_KEY.", transaction-limit messages) with HTTP 200.
            low = first_line.lower()
            limited = "limit" in low or "exceed" in low  # FIRMS per-key transaction limit: transient, retry later
            permanent = ("invalid" in low and "key" in low) and not limited
            return FirmsFetchResult(source=source, ok=False, error=_redact(f"FIRMS error response: {first_line[:200]}"), status=200,
                                    retryable=not permanent, retry_after=60.0 if limited else None)

        detections, skipped = parse_firms_csv(body, source, bbox_t)
        result = FirmsFetchResult(source=source, ok=True, detections=detections, rows_skipped=skipped)
        with self._lock:
            self._cache[cache_key] = (now, result)
        logger.info("FIRMS %s: %d detections (%d rows skipped)", source, len(detections), skipped)
        return result

    def fetch_live(self, day_range: int = 1, sources: Optional[list[str]] = None) -> list[FirmsFetchResult]:
        sources = sources or [s.strip() for s in settings.firms_live_sources.split(",") if s.strip()]
        return [self.fetch_area(src, day_range=day_range) for src in sources]


def provenance() -> dict[str, str]:
    return {
        "source": "NASA FIRMS",
        "official_url": "https://firms.modaps.eosdis.nasa.gov/",
        "data_type": "Satellite active-fire / thermal anomaly detections",
        "validation_status": "Unverified satellite detections - not confirmed wildfires; require ground verification",
        "absence_note": "No detection does not mean no fire (cloud cover, overpass timing and sensor limits)",
    }
