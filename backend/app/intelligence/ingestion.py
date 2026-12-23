"""Extensible ingestion framework.

Every observation passes through: identification (source, station, variable) -> missing-value detection ->
unit normalisation -> range validation -> temporal validation -> duplicate/conflict handling -> storage -> run log.

Integrity rules:
- Missing or sentinel values (None, NaN, "", -999, -9999, ...) are stored with value NULL and status 'missing'.
  They are never converted to 0.
- Values outside physical ranges are rejected, not clipped.
- Observations timestamped in the future (beyond clock-skew tolerance) are rejected.
- A second reading for the same (source, station, variable, time) with the same value is a duplicate (ignored);
  with a different value it is a conflict (rejected, never overwritten).
- Provider failures are logged in ingestion_runs; nothing is fabricated to fill the gap.
"""
from __future__ import annotations

import json
import logging
import math
import random
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.intelligence.models import SensorObservation
from app.models.weather import IngestionRun
from app.platform.timeutil import utcnow

logger = logging.getLogger("fireline.ingestion")

# canonical unit and physically plausible range per variable
CANONICAL: dict[str, tuple[str, float, float]] = {
    "temperature": ("degC", -60.0, 60.0),
    "relative_humidity": ("percent", 0.0, 100.0),
    "wind_speed": ("m/s", 0.0, 75.0),
    "wind_gust": ("m/s", 0.0, 100.0),
    "wind_direction": ("deg_from", 0.0, 360.0),
    "precipitation": ("mm", 0.0, 500.0),
    "pressure": ("hPa", 300.0, 1100.0),
    "soil_moisture": ("m3/m3", 0.0, 1.0),
    "fuel_moisture": ("fraction", 0.0, 1.0),
    "solar_radiation": ("W/m2", 0.0, 1500.0),
    "pm2_5": ("ug/m3", 0.0, 5000.0),
    "surface_temperature": ("degC", -60.0, 150.0),
}
_CONVERT: dict[tuple[str, str], Callable[[float], float]] = {
    ("temperature", "K"): lambda v: v - 273.15, ("temperature", "degF"): lambda v: (v - 32) * 5 / 9,
    ("surface_temperature", "K"): lambda v: v - 273.15, ("surface_temperature", "degF"): lambda v: (v - 32) * 5 / 9,
    ("relative_humidity", "fraction"): lambda v: v * 100,
    ("wind_speed", "km/h"): lambda v: v / 3.6, ("wind_speed", "mph"): lambda v: v * 0.44704, ("wind_speed", "knots"): lambda v: v * 0.514444,
    ("wind_gust", "km/h"): lambda v: v / 3.6, ("wind_gust", "mph"): lambda v: v * 0.44704, ("wind_gust", "knots"): lambda v: v * 0.514444,
    ("precipitation", "in"): lambda v: v * 25.4, ("precipitation", "cm"): lambda v: v * 10,
    ("pressure", "kPa"): lambda v: v * 10, ("pressure", "Pa"): lambda v: v / 100,
    ("fuel_moisture", "percent"): lambda v: v / 100, ("soil_moisture", "percent"): lambda v: v / 100,
}
_UNIT_ALIASES = {"c": "degC", "°c": "degC", "degc": "degC", "celsius": "degC", "k": "K", "kelvin": "K", "f": "degF", "°f": "degF", "degf": "degF",
                 "%": "percent", "pct": "percent", "percent": "percent", "fraction": "fraction", "m/s": "m/s", "ms-1": "m/s", "kmh": "km/h",
                 "km/h": "km/h", "kph": "km/h", "mph": "mph", "kt": "knots", "knots": "knots", "deg": "deg_from", "degrees": "deg_from",
                 "deg_from": "deg_from", "mm": "mm", "in": "in", "cm": "cm", "hpa": "hPa", "mbar": "hPa", "kpa": "kPa", "pa": "Pa",
                 "m3/m3": "m3/m3", "w/m2": "W/m2", "ug/m3": "ug/m3", "µg/m3": "ug/m3"}
SENTINELS = {-999.0, -9999.0, -99999.0, 9999.0, 99999.0}
CLOCK_SKEW = timedelta(minutes=5)


class ValidationError(ValueError):
    pass


def canonical_unit(unit: str) -> str:
    u = _UNIT_ALIASES.get((unit or "").strip().lower())
    if u is None:
        raise ValidationError(f"unknown unit '{unit}'")
    return u


def is_missing(value: Any) -> bool:
    if value is None or (isinstance(value, str) and value.strip() == ""):
        return True
    try:
        f = float(value)
    except (TypeError, ValueError):
        return False
    return math.isnan(f) or f in SENTINELS


def normalise(variable: str, value: Any, unit: str) -> tuple[float | None, str, str]:
    """Return (canonical value or None, canonical unit, status). Raises ValidationError for invalid input."""
    if variable not in CANONICAL:
        raise ValidationError(f"unsupported variable '{variable}'")
    target, lo, hi = CANONICAL[variable]
    u = canonical_unit(unit)
    if is_missing(value):
        return None, target, "missing"
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise ValidationError(f"non-numeric value '{value}'")
    if u != target:
        conv = _CONVERT.get((variable, u))
        if conv is None:
            raise ValidationError(f"cannot convert {variable} from '{unit}' to '{target}'")
        v = conv(v)
    if variable == "wind_direction" and v == 360.0:
        v = 0.0
    if not (lo <= v <= hi):
        raise ValidationError(f"{variable}={v:.3f} {target} outside plausible range [{lo}, {hi}]")
    return round(v, 4), target, "valid"


@dataclass
class IngestSummary:
    source_id: str
    received: int = 0
    stored: int = 0
    missing: int = 0
    duplicates: int = 0
    conflicts: int = 0
    rejected: int = 0
    errors: list[dict] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"source_id": self.source_id, "received": self.received, "stored": self.stored, "stored_missing": self.missing,
                "duplicates": self.duplicates, "conflicts": self.conflicts, "rejected": self.rejected, "errors": self.errors[:50]}


def _naive_utc(dt: datetime) -> datetime:
    """Aware -> naive UTC; naive timestamps are taken to be UTC already (API contract)."""
    return dt.replace(tzinfo=None) - (dt.utcoffset() or timedelta(0))


def ingest_observations(db: Session, source_id: str, records: list[dict], organisation_id: int | None = None,
                        now: datetime | None = None) -> IngestSummary:
    """Validate, normalise, de-duplicate and store station/IoT observations. Caller commits."""
    now = now or utcnow()
    s = IngestSummary(source_id=source_id, received=len(records))
    seen: dict[tuple, float | None] = {}
    for i, r in enumerate(records):
        try:
            station, variable = str(r["station_id"]).strip(), str(r["variable"]).strip()
            if not station:
                raise ValidationError("station_id is required")
            obs_at = r["observed_at"]
            obs_at = _naive_utc(obs_at) if isinstance(obs_at, datetime) else _naive_utc(datetime.fromisoformat(str(obs_at).replace("Z", "+00:00")))
            if obs_at > now + CLOCK_SKEW:
                raise ValidationError(f"observed_at {obs_at.isoformat()}Z is in the future")
            lat, lon = r.get("latitude"), r.get("longitude")
            if (lat is None) != (lon is None) or (lat is not None and not (-90 <= lat <= 90 and -180 <= lon <= 180)):
                raise ValidationError("latitude/longitude must both be given and valid")
            value, unit, status = normalise(variable, r.get("value"), r.get("unit", ""))
            q = r.get("quality")
            if q is not None and not (0 <= float(q) <= 1):
                raise ValidationError("quality must be within [0, 1]")
        except (ValidationError, KeyError, ValueError, TypeError) as e:
            s.rejected += 1
            s.errors.append({"index": i, "error": str(e) if not isinstance(e, KeyError) else f"missing field {e}"})
            continue
        key = (source_id, station, variable, obs_at)
        existing = seen[key] if key in seen else ...
        if existing is ...:
            row = db.query(SensorObservation).filter_by(source_id=source_id, station_id=station, variable=variable, observed_at=obs_at).first()
            existing = ... if row is None else row.value
        if existing is not ...:
            if existing == value:
                s.duplicates += 1
            else:
                s.conflicts += 1
                s.errors.append({"index": i, "error": f"conflicting value for {station}/{variable} at {obs_at.isoformat()}Z (kept the first)"})
            continue
        db.add(SensorObservation(source_id=source_id, station_id=station, latitude=lat, longitude=lon,
                                 location_precision_m=r.get("location_precision_m"), variable=variable, value=value, unit=unit,
                                 raw_value=None if r.get("value") is None else str(r.get("value"))[:60], raw_unit=str(r.get("unit", ""))[:20],
                                 quality=q, status=status, observed_at=obs_at, received_at=now, organisation_id=organisation_id))
        seen[key] = value
        s.stored += 1
        s.missing += status == "missing"
    db.add(IngestionRun(dataset="sensor", source=source_id[:40], ok=int(s.rejected == 0 and s.conflicts == 0), fetched=s.received,
                        inserted=s.stored, duplicates=s.duplicates,
                        error=json.dumps({"rejected": s.rejected, "conflicts": s.conflicts, "errors": s.errors[:10]}) if (s.rejected or s.conflicts) else None))
    return s


# ---------------------------------------------------------------- retry -----------------------------------------------------------
RETRYABLE_STATUS = {408, 425, 429, 500, 502, 503, 504}
MAX_RETRY_AFTER_SECONDS = 60.0


def http_retryable(status: int | None) -> bool:
    """Transient provider statuses are retried; other 4xx (bad request, bad key, forbidden, not found) are permanent."""
    return status is None or status in RETRYABLE_STATUS or status >= 500


def parse_retry_after(value: str | None, now: float | None = None) -> float | None:
    """Retry-After as delta-seconds or an HTTP date (RFC 9110). Returns seconds to wait, or None when absent/invalid."""
    if not value:
        return None
    v = value.strip()
    if v.isdigit():
        return float(v)
    from email.utils import parsedate_to_datetime
    try:
        dt = parsedate_to_datetime(v)
    except (TypeError, ValueError):
        return None
    if dt is None:
        return None
    return max(0.0, dt.timestamp() - (now if now is not None else time.time()))


class RetryExhausted(RuntimeError):
    def __init__(self, attempts: list[dict]):
        super().__init__(f"all {len(attempts)} attempts failed: {attempts[-1]['error'] if attempts else ''}")
        self.attempts = attempts


def with_retry(fn: Callable[[], Any], attempts: int = 3, base_delay: float = 1.0, max_delay: float = 20.0,
               retry_on: tuple[type[BaseException], ...] = (Exception,), is_failure: Callable[[Any], str | None] | None = None,
               sleep: Callable[[float], None] = time.sleep,
               classify: Callable[[Any], tuple[bool, float | None]] | None = None) -> tuple[Any, list[dict]]:
    """Run fn with exponential backoff + jitter. `is_failure(result)` may flag a returned value as a soft failure.
    `classify(failure)` (the exception or the failed result) returns (retryable, retry_after_seconds): permanent
    failures stop immediately; a provider's Retry-After (capped at MAX_RETRY_AFTER_SECONDS) overrides a shorter backoff.
    Returns (result, attempt_log). Raises RetryExhausted when every attempt fails or a failure is permanent."""
    log: list[dict] = []
    for n in range(1, attempts + 1):
        t0 = time.perf_counter()
        failure: Any = None
        try:
            result = fn()
            soft = is_failure(result) if is_failure else None
            if soft is None:
                log.append({"attempt": n, "ok": True, "ms": round((time.perf_counter() - t0) * 1000, 1)})
                return result, log
            err, failure = soft, result
        except retry_on as e:  # noqa: PERF203
            err, failure = f"{type(e).__name__}: {e}", e
        retryable, retry_after = classify(failure) if classify else (True, None)
        entry = {"attempt": n, "ok": False, "error": str(err)[:300], "ms": round((time.perf_counter() - t0) * 1000, 1)}
        if not retryable:
            entry["permanent"] = True
        if retry_after is not None:
            entry["retry_after_s"] = round(retry_after, 1)
        log.append(entry)
        logger.warning("ingestion attempt %d/%d failed%s: %s", n, attempts, " (permanent)" if not retryable else "", str(err)[:200])
        if not retryable:
            break
        if n < attempts:
            backoff = min(max_delay, base_delay * 2 ** (n - 1)) * (0.8 + 0.4 * random.random())
            sleep(max(backoff, min(retry_after, MAX_RETRY_AFTER_SECONDS)) if retry_after is not None else backoff)
    raise RetryExhausted(log)


def run_source(db: Session, source_id: str, sleep: Callable[[float], None] = time.sleep) -> dict:
    """Pull a live provider with retry. Failures are logged by the underlying services; nothing is fabricated."""
    from app.core.config import settings
    from app.services.ingestion_service import fetch_and_store_current_weather, ingest_firms
    from app.services.weather_service import WeatherUnavailable

    if source_id == "nasa_firms_nrt":
        def firms_failed(r: dict) -> str | None:
            if not r.get("configured"):
                return None  # configuration problem: retrying cannot help, report as-is
            return None if r.get("all_ok") else "; ".join(f"{s.get('source')}: {s.get('error')}" for s in r.get("sources", []) if not s.get("ok"))
        def firms_classify(r: dict) -> tuple[bool, float | None]:
            bad = [s for s in r.get("sources", []) if not s.get("ok")]
            waits = [s["retry_after_s"] for s in bad if s.get("retry_after_s") is not None]
            return any(s.get("retryable", True) for s in bad), (max(waits) if waits else None)
        try:
            result, log = with_retry(lambda: ingest_firms(db, day_range=1), attempts=2, base_delay=5.0, is_failure=firms_failed, sleep=sleep,
                                     classify=firms_classify)
            return {"source_id": source_id, "ok": bool(result.get("all_ok")), "configured": result.get("configured"), "attempts": log, "result": result}
        except RetryExhausted as e:
            return {"source_id": source_id, "ok": False, "attempts": e.attempts}
    if source_id == "open_meteo_current":
        try:
            cur, log = with_retry(lambda: fetch_and_store_current_weather(db, settings.default_latitude, settings.default_longitude),
                                  attempts=3, base_delay=2.0, retry_on=(WeatherUnavailable,), sleep=sleep,
                                  classify=lambda e: (getattr(e, "retryable", True), getattr(e, "retry_after", None)))
            return {"source_id": source_id, "ok": True, "attempts": log, "result": {k: cur.get(k) for k in ("timestamp", "latitude", "longitude")}}
        except RetryExhausted as e:
            return {"source_id": source_id, "ok": False, "attempts": e.attempts}
    raise ValidationError(f"source '{source_id}' cannot be pulled on demand")
