"""Shared feature definitions for the FIRELINE 360 detection-likelihood model.

The SAME functions are used to build the training table and to compute features at inference
time, so the feature schema cannot drift between the two.

Leakage rule: features for target day D use weather from day D-1 and earlier only.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

GRID_STEP_DEG = 0.25

FEATURE_COLUMNS = [
    "t_max_lag1",
    "rh_min_lag1",
    "wind_max_lag1",
    "precip_lag1",
    "et0_lag1",
    "t_max_mean_7d",
    "rh_min_mean_7d",
    "rh_mean_mean_7d",
    "precip_sum_7d",
    "precip_sum_30d",
    "et0_sum_7d",
    "days_since_rain",
    "doy_sin",
    "doy_cos",
    "cell_lat",
    "cell_lon",
]

DAILY_RENAME = {
    "temperature_2m_max": "t_max",
    "temperature_2m_mean": "t_mean",
    "relative_humidity_2m_min": "rh_min",
    "relative_humidity_2m_mean": "rh_mean",
    "precipitation_sum": "precip",
    "wind_speed_10m_max": "wind_max",
    "et0_fao_evapotranspiration": "et0",
}

RAIN_DAY_MM = 1.0
DAYS_SINCE_RAIN_CAP = 60


@dataclass(frozen=True)
class Cell:
    cell_id: str
    lat_center: float
    lon_center: float
    south: float
    west: float


def build_grid(bbox: tuple[float, float, float, float], step: float = GRID_STEP_DEG) -> list[Cell]:
    w, s, e, n = bbox
    rows = int(round((n - s) / step))
    cols = int(round((e - w) / step))
    cells = []
    for r in range(rows):
        for c in range(cols):
            south = s + r * step
            west = w + c * step
            cells.append(Cell(f"r{r}c{c}", round(south + step / 2, 4), round(west + step / 2, 4), south, west))
    return cells


def cell_for_point(lat: float, lon: float, bbox: tuple[float, float, float, float], step: float = GRID_STEP_DEG) -> str | None:
    w, s, e, n = bbox
    if not (w <= lon <= e and s <= lat <= n):
        return None
    r = min(int((lat - s) / step), int(round((n - s) / step)) - 1)
    c = min(int((lon - w) / step), int(round((e - w) / step)) - 1)
    return f"r{r}c{c}"


def open_meteo_daily_to_frame(payload: dict) -> pd.DataFrame:
    daily = payload.get("daily") or {}
    if not daily.get("time"):
        raise ValueError("Open-Meteo payload has no daily data")
    df = pd.DataFrame(daily)
    df["date"] = pd.to_datetime(df.pop("time")).dt.normalize()
    df = df.rename(columns=DAILY_RENAME)
    return df.set_index("date").sort_index()


def _days_since_rain(precip: pd.Series) -> pd.Series:
    out = []
    count = DAYS_SINCE_RAIN_CAP
    for v in precip.to_numpy():
        if np.isnan(v):
            count = min(count + 1, DAYS_SINCE_RAIN_CAP)  # unknown day: treat as no rain observed
        elif v >= RAIN_DAY_MM:
            count = 0
        else:
            count = min(count + 1, DAYS_SINCE_RAIN_CAP)
        out.append(count)
    return pd.Series(out, index=precip.index, dtype=float)


def compute_features(daily: pd.DataFrame, cell: Cell) -> pd.DataFrame:
    """Return a frame indexed by target date D with FEATURE_COLUMNS (weather from D-1 and earlier).

    ``daily`` must be indexed by consecutive UTC dates. The returned frame includes one extra row for
    the day after the last weather date, so the most recent available weather can score "tomorrow".
    """
    d = daily.copy()
    full_index = pd.date_range(d.index.min(), d.index.max() + pd.Timedelta(days=1), freq="D")
    d = d.reindex(full_index)

    lag = d.shift(1)  # value on D is weather of D-1
    feats = pd.DataFrame(index=full_index)
    feats["t_max_lag1"] = lag["t_max"]
    feats["rh_min_lag1"] = lag["rh_min"]
    feats["wind_max_lag1"] = lag["wind_max"]
    feats["precip_lag1"] = lag["precip"]
    feats["et0_lag1"] = lag["et0"]
    feats["t_max_mean_7d"] = lag["t_max"].rolling(7, min_periods=5).mean()
    feats["rh_min_mean_7d"] = lag["rh_min"].rolling(7, min_periods=5).mean()
    feats["rh_mean_mean_7d"] = lag["rh_mean"].rolling(7, min_periods=5).mean()
    feats["precip_sum_7d"] = lag["precip"].rolling(7, min_periods=5).sum()
    feats["precip_sum_30d"] = lag["precip"].rolling(30, min_periods=25).sum()
    feats["et0_sum_7d"] = lag["et0"].rolling(7, min_periods=5).sum()
    feats["days_since_rain"] = _days_since_rain(lag["precip"])
    doy = full_index.dayofyear.to_numpy()
    feats["doy_sin"] = np.sin(2 * math.pi * doy / 365.25)
    feats["doy_cos"] = np.cos(2 * math.pi * doy / 365.25)
    feats["cell_lat"] = cell.lat_center
    feats["cell_lon"] = cell.lon_center
    feats.index.name = "date"
    return feats[FEATURE_COLUMNS]
