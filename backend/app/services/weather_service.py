"""Open-Meteo client (https://open-meteo.com/en/docs). No API key required.

Units used throughout FIRELINE 360 (Open-Meteo defaults):
temperature °C, relative humidity %, wind speed km/h, wind direction degrees, precipitation mm.
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import date, datetime
from typing import Any, Optional

import requests

from app.core.config import settings

logger = logging.getLogger(__name__)

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"

CURRENT_VARS = "temperature_2m,relative_humidity_2m,wind_speed_10m,wind_direction_10m,precipitation,weather_code"
HOURLY_VARS = "temperature_2m,relative_humidity_2m,wind_speed_10m,wind_direction_10m,precipitation,precipitation_probability,weather_code"
# Daily variables used by the ML feature pipeline (same names in forecast and archive APIs).
DAILY_VARS = [
    "temperature_2m_max",
    "temperature_2m_mean",
    "relative_humidity_2m_min",
    "relative_humidity_2m_mean",
    "precipitation_sum",
    "wind_speed_10m_max",
    "et0_fao_evapotranspiration",
]

WMO_CODES = {
    0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Fog", 48: "Depositing rime fog",
    51: "Light drizzle", 53: "Moderate drizzle", 55: "Dense drizzle",
    56: "Light freezing drizzle", 57: "Dense freezing drizzle",
    61: "Slight rain", 63: "Moderate rain", 65: "Heavy rain",
    66: "Light freezing rain", 67: "Heavy freezing rain",
    71: "Slight snow", 73: "Moderate snow", 75: "Heavy snow", 77: "Snow grains",
    80: "Slight rain showers", 81: "Moderate rain showers", 82: "Violent rain showers",
    85: "Slight snow showers", 86: "Heavy snow showers",
    95: "Thunderstorm", 96: "Thunderstorm with slight hail", 99: "Thunderstorm with heavy hail",
}

UNITS = {
    "temperature": "°C",
    "humidity": "%",
    "wind_speed": "km/h",
    "wind_direction": "°",
    "precipitation": "mm",
}


class WeatherUnavailable(Exception):
    """Raised when Open-Meteo cannot be reached or returns an unusable response. `retryable` is False for permanent
    errors (e.g. HTTP 400 invalid parameters); `retry_after` carries the provider's Retry-After in seconds, if sent."""

    def __init__(self, message: str, retryable: bool = True, retry_after: float | None = None, status: int | None = None):
        super().__init__(message)
        self.retryable, self.retry_after, self.status = retryable, retry_after, status


def describe_weather_code(code: Optional[int]) -> Optional[str]:
    if code is None:
        return None
    return WMO_CODES.get(int(code), f"WMO code {code}")


class OpenMeteoClient:
    _cache: dict[tuple, tuple[float, Any]] = {}
    _lock = threading.Lock()

    def __init__(self, session: Optional[requests.Session] = None):
        self.session = session or requests.Session()

    def _get(self, url: str, params: dict[str, Any], cache_ttl: Optional[int] = None, timeout: Optional[int] = None) -> Any:
        key = (url, tuple(sorted((k, str(v)) for k, v in params.items())))
        ttl = settings.weather_cache_ttl_seconds if cache_ttl is None else cache_ttl
        now = time.time()
        if ttl > 0:
            with self._lock:
                hit = self._cache.get(key)
            if hit and now - hit[0] < ttl:
                return hit[1]
        try:
            resp = self.session.get(url, params=params, timeout=timeout or settings.weather_timeout_seconds)
        except requests.Timeout as exc:
            raise WeatherUnavailable(f"Open-Meteo request timed out after {timeout or settings.weather_timeout_seconds}s") from exc
        except requests.RequestException as exc:
            raise WeatherUnavailable(f"Open-Meteo network error: {type(exc).__name__}") from exc
        if resp.status_code != 200:
            reason = ""
            try:
                reason = resp.json().get("reason", "")
            except ValueError:
                pass
            from app.intelligence.ingestion import http_retryable, parse_retry_after
            raise WeatherUnavailable(f"Open-Meteo HTTP {resp.status_code} {reason}".strip(), retryable=http_retryable(resp.status_code),
                                     retry_after=parse_retry_after((getattr(resp, "headers", None) or {}).get("Retry-After")), status=resp.status_code)
        try:
            data = resp.json()
        except ValueError as exc:
            raise WeatherUnavailable("Open-Meteo returned a non-JSON response") from exc
        if ttl > 0:
            with self._lock:
                self._cache[key] = (now, data)
        return data

    # ---- current conditions -------------------------------------------------
    def current(self, latitude: float, longitude: float) -> dict[str, Any]:
        data = self._get(FORECAST_URL, {"latitude": latitude, "longitude": longitude, "current": CURRENT_VARS, "timezone": "UTC"})
        cur = data.get("current") or {}
        if not cur or "time" not in cur:
            raise WeatherUnavailable("Open-Meteo response contained no current conditions")
        return {
            "latitude": data.get("latitude", latitude),
            "longitude": data.get("longitude", longitude),
            "timestamp": datetime.fromisoformat(cur["time"]),  # UTC
            "temperature": cur.get("temperature_2m"),
            "humidity": cur.get("relative_humidity_2m"),
            "wind_speed": cur.get("wind_speed_10m"),
            "wind_direction": cur.get("wind_direction_10m"),
            "precipitation": cur.get("precipitation"),
            "weather_code": cur.get("weather_code"),
            "description": describe_weather_code(cur.get("weather_code")),
            "source": "Open-Meteo",
            "units": UNITS,
        }

    # ---- hourly forecast ----------------------------------------------------
    def hourly_forecast(self, latitude: float, longitude: float, hours: int = 24) -> dict[str, Any]:
        hours = max(1, min(hours, 168))
        data = self._get(
            FORECAST_URL,
            {"latitude": latitude, "longitude": longitude, "hourly": HOURLY_VARS, "forecast_hours": hours, "timezone": "UTC"},
        )
        h = data.get("hourly") or {}
        times = h.get("time") or []
        if not times:
            raise WeatherUnavailable("Open-Meteo response contained no hourly forecast")
        rows = []
        for i, t in enumerate(times):
            def pick(name: str) -> Any:
                values = h.get(name) or []
                return values[i] if i < len(values) else None
            rows.append({
                "time": t,
                "temperature": pick("temperature_2m"),
                "humidity": pick("relative_humidity_2m"),
                "wind_speed": pick("wind_speed_10m"),
                "wind_direction": pick("wind_direction_10m"),
                "precipitation": pick("precipitation"),
                "precipitation_probability": pick("precipitation_probability"),
                "description": describe_weather_code(pick("weather_code")),
            })
        return {"latitude": data.get("latitude"), "longitude": data.get("longitude"), "timezone": "UTC", "units": UNITS, "source": "Open-Meteo forecast", "hourly": rows}

    # ---- daily series (for ML features) -------------------------------------
    def daily_recent(self, latitudes: list[float], longitudes: list[float], past_days: int = 40, forecast_days: int = 2) -> list[dict[str, Any]]:
        """Daily series for several points from the forecast API (recent past + short forecast)."""
        data = self._get(
            FORECAST_URL,
            {
                "latitude": ",".join(f"{x:.4f}" for x in latitudes),
                "longitude": ",".join(f"{x:.4f}" for x in longitudes),
                "daily": ",".join(DAILY_VARS),
                "past_days": past_days,
                "forecast_days": forecast_days,
                "timezone": "UTC",
            },
            cache_ttl=1800,
        )
        return data if isinstance(data, list) else [data]

    def daily_archive(self, latitude: float, longitude: float, start: date, end: date) -> dict[str, Any]:
        """Daily ERA5-based reanalysis series from the Open-Meteo historical archive API."""
        return self._get(
            ARCHIVE_URL,
            {
                "latitude": latitude,
                "longitude": longitude,
                "start_date": start.isoformat(),
                "end_date": end.isoformat(),
                "daily": ",".join(DAILY_VARS),
                "timezone": "UTC",
            },
            cache_ttl=0,
            timeout=120,
        )


def provenance() -> dict[str, str]:
    return {
        "source": "Open-Meteo",
        "official_url": "https://open-meteo.com/",
        "data_type": "Numerical weather model output (forecast) / ERA5-based reanalysis (archive)",
        "units": "temperature °C, humidity %, wind km/h, precipitation mm",
    }
