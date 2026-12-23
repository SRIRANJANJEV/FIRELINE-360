"""PS1 THE BLACKOUT — loading, cleaning and unit normalisation (raw files are never modified).

Every cleaning rule here is backed by the audit in docs/BLACKOUT_DATA_AUDIT.md.
The ONLY way packet data should reach feature code at a checkpoint is through `available()`.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from app.core.config import BACKEND_DIR

RAW_DIR = BACKEND_DIR / "data" / "competition" / "blackout" / "raw"
ARTIFACT_DIR = BACKEND_DIR / "competition_models" / "blackout"
OUTPUT_DIR = BACKEND_DIR / "competition_outputs" / "blackout"

GRID = 64
CELL_M = 100.0
STEP_MIN = 10
SENTINEL = -900.0  # values <= this are sentinels (-999 in the files)
FT_TO_M = 0.3048
KMH_TO_MS = 1 / 3.6
MAX_VALID_WIND_MS = 40.0  # 95 m/s (= 342 km/h) appears only as an invalid code
INVALID_WIND_DIR_CODES = (400.0, 721.0, -45.0)


def cell_to_rc(cell_id: str) -> tuple[int, int]:
    n = int(cell_id[1:])
    return n // GRID, n % GRID


def rc_to_cell(r: int, c: int) -> str:
    return f"C{r * GRID + c:04d}"


ALL_CELLS = [rc_to_cell(i // GRID, i % GRID) for i in range(GRID * GRID)]


def _read(name: str) -> pd.DataFrame:
    return pd.read_csv(RAW_DIR / name)


def dedupe_exact(df: pd.DataFrame, key: str | None = None) -> tuple[pd.DataFrame, dict]:
    """Drop exact duplicate rows. If a key is given, verify no key is duplicated with different content."""
    n0 = len(df)
    out = df.drop_duplicates()
    conflicts = int(out[key].duplicated().sum()) if key else 0
    if conflicts:
        raise ValueError(f"{conflicts} conflicting duplicates on {key}")
    return out.reset_index(drop=True), {"rows_in": n0, "exact_duplicates_dropped": n0 - len(out), "key_conflicts": conflicts}


def normalize_thermal(value: pd.Series, unit: pd.Series) -> pd.DataFrame:
    """Return fraction in [0,1] plus artifact flags. Sentinels / NaN -> NaN."""
    v = value.astype(float).where(value.astype(float) > SENTINEL)
    frac = np.where(unit.eq("pct"), v / 100.0, v)
    frac = pd.Series(frac, index=value.index, dtype=float)
    bad_unit = ~unit.isin(["pct", "fraction"])
    frac[bad_unit] = np.nan
    return pd.DataFrame({
        "thermal_frac_raw": frac,
        "artifact_high": (frac > 1.0).astype(int),
        "artifact_low": (frac < 0.0).astype(int),
        "thermal_frac": frac.clip(0.0, 1.0),
    })


def normalize_wind_speed(speed: pd.Series, unit: pd.Series) -> pd.Series:
    s = speed.astype(float).where(speed.astype(float) > SENTINEL)
    ms = pd.Series(np.where(unit.eq("km/h"), s * KMH_TO_MS, np.where(unit.eq("m/s"), s, np.nan)), index=speed.index, dtype=float)
    return ms.where((ms >= 0) & (ms <= MAX_VALID_WIND_MS))


def clean_wind_dir(deg: pd.Series) -> pd.Series:
    d = deg.astype(float)
    d = d.where(~d.isin(INVALID_WIND_DIR_CODES)).where(d > SENTINEL)
    d = d.where((d >= 0) & (d <= 360))
    return d % 360


def wind_vectors(speed_ms: pd.Series | np.ndarray, from_deg: pd.Series | np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Vector the air moves TOWARD, in grid axes (x = +col / east-like, y = +row / north-like)."""
    toward = np.radians((np.asarray(from_deg, dtype=float) + 180.0) % 360.0)
    s = np.asarray(speed_ms, dtype=float)
    return s * np.sin(toward), s * np.cos(toward)


@lru_cache(maxsize=1)
def load_thermal() -> tuple[pd.DataFrame, dict]:
    df, rep = dedupe_exact(_read("thermal_packets.csv"), key="packet_id")
    df = pd.concat([df, normalize_thermal(df["thermal_value"], df["thermal_unit"])], axis=1)
    rows = df["cell_id"].map(lambda c: cell_to_rc(c)[0]); cols = df["cell_id"].map(lambda c: cell_to_rc(c)[1])
    df["row"], df["col"] = rows.astype(int), cols.astype(int)
    df["latency"] = df["available_step"] - df["event_step"]
    if (df["latency"] < 0).any():
        raise ValueError("packet available before its event")
    rep.update({"missing_or_sentinel": int(df["thermal_frac"].isna().sum()), "artifact_high": int(df["artifact_high"].sum()),
                "artifact_low": int(df["artifact_low"].sum())})
    return df, rep


@lru_cache(maxsize=1)
def load_weather_packets() -> tuple[pd.DataFrame, dict]:
    df, rep = dedupe_exact(_read("weather_packets.csv"), key="packet_id")
    df["wind_ms"] = normalize_wind_speed(df["wind_speed"], df["speed_unit"])
    df["wind_from"] = clean_wind_dir(df["wind_from_deg"])
    df["temp"] = df["temp_c"].where(df["temp_c"] > SENTINEL)
    df["humidity"] = df["humidity_pct"].where((df["humidity_pct"] >= 0) & (df["humidity_pct"] <= 100))
    rep.update({k: int(df[k].isna().sum()) for k in ("wind_ms", "wind_from", "temp", "humidity")})
    return df, rep


@lru_cache(maxsize=1)
def load_terrain() -> tuple[pd.DataFrame, dict]:
    df, rep = dedupe_exact(_read("core_reference/terrain.csv"), key="cell_id")
    df["elevation_m"] = np.where(df["elevation_unit"].eq("ft"), df["elevation"] * FT_TO_M, df["elevation"])
    df["fuel_density_missing"] = (df["fuel_density"] <= SENTINEL).astype(int)
    df["fuel_moisture_missing"] = df["fuel_moisture"].isna().astype(int)
    df["fuel_density"] = df["fuel_density"].where(df["fuel_density"] > SENTINEL)
    for col in ("fuel_density", "fuel_moisture"):
        df[col] = df[col].fillna(df.groupby("land_cover")[col].transform("median")).fillna(df[col].median())
    df["row"], df["col"] = (df["y_m"] // CELL_M).astype(int), (df["x_m"] // CELL_M).astype(int)
    df["burnable"] = (df["land_cover"] != "rock").astype(int)
    df = df.set_index("cell_id").loc[ALL_CELLS].reset_index()
    elev = df["elevation_m"].to_numpy().reshape(GRID, GRID)
    gy, gx = np.gradient(elev, CELL_M)  # rows (y), cols (x)
    df["slope_deg"] = np.degrees(np.arctan(np.hypot(gx, gy))).ravel()
    df["aspect_sin"], df["aspect_cos"] = (np.sin(np.arctan2(gx, gy)).ravel(), np.cos(np.arctan2(gx, gy)).ravel())
    rep.update({"cells": len(df), "ft_converted": int((df["elevation_unit"] == "ft").sum()),
                "fuel_density_imputed": int(df["fuel_density_missing"].sum()), "fuel_moisture_imputed": int(df["fuel_moisture_missing"].sum()),
                "burnable": int(df["burnable"].sum())})
    return df, rep


@lru_cache(maxsize=1)
def load_reference_weather() -> pd.DataFrame:
    df, _ = dedupe_exact(_read("core_reference/weather.csv"))
    df["wind_ms"] = normalize_wind_speed(df["wind_speed"], df["speed_unit"])
    df["wind_from"] = clean_wind_dir(df["wind_from_deg"])
    return df


@lru_cache(maxsize=1)
def load_transitions() -> tuple[pd.DataFrame, dict]:
    df, rep = dedupe_exact(_read("core_reference/historical_transitions.csv"))
    df["moisture_missing"] = df["moisture"].isna().astype(int)
    df["moisture"] = df["moisture"].fillna(df["moisture"].median())
    rep["moisture_imputed"] = int(df["moisture_missing"].sum())
    return df, rep


@lru_cache(maxsize=1)
def load_truth() -> pd.DataFrame:
    return _read("calibration_truth.csv")


def load_checkpoints() -> pd.DataFrame:
    return _read("checkpoints.csv")


def load_scenarios() -> pd.DataFrame:
    return _read("scenario_catalog.csv")


def load_resources() -> pd.DataFrame:
    return _read("core_reference/resources.csv")


def load_sensor_sources() -> pd.DataFrame:
    return _read("sensor_sources.csv")


def available(packets: pd.DataFrame, scenario_id: str, cutoff_step: int) -> pd.DataFrame:
    """The single temporal gate: packets of one scenario that had ARRIVED by the checkpoint."""
    sel = packets[(packets["scenario_id"] == scenario_id) & (packets["available_step"] <= cutoff_step)]
    assert (sel["available_step"] <= cutoff_step).all()
    return sel


@dataclass(frozen=True)
class Checkpoint:
    scenario_id: str
    cutoff_step: int


def forecast_horizons() -> tuple[int, int]:
    """Forecast horizons from checkpoints.csv (must be identical for every checkpoint; the targets are new_affected_3/_6)."""
    cp = load_checkpoints()
    h = cp[["forecast_horizon_steps_1", "forecast_horizon_steps_2"]].drop_duplicates()
    if len(h) != 1:
        raise ValueError("checkpoints.csv has differing forecast horizons")
    h1, h2 = int(h.iloc[0, 0]), int(h.iloc[0, 1])
    if (h1, h2) != (3, 6):
        raise ValueError(f"horizons {(h1, h2)} do not match the new_affected_3/_6 targets")
    if not (cp["cutoff_minute"] == cp["cutoff_step"] * STEP_MIN).all():
        raise ValueError("cutoff_minute inconsistent with 10-minute steps")
    return h1, h2


def all_checkpoints() -> list[Checkpoint]:
    return [Checkpoint(r.scenario_id, int(r.cutoff_step)) for r in load_checkpoints().itertuples()]


def raw_present() -> bool:
    return (RAW_DIR / "thermal_packets.csv").exists()


def ensure_dirs() -> None:
    for d in (ARTIFACT_DIR, OUTPUT_DIR):
        Path(d).mkdir(parents=True, exist_ok=True)
