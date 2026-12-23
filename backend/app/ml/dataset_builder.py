"""Build the labelled training table from real archives.

Usage (from backend/):
    python -m app.ml.dataset_builder --start 2013-01-01 --end 2026-09-30

Sources (all real, downloaded and cached under backend/data/raw/):
- NASA FIRMS area CSV API, product VIIRS_SNPP_SP (standard processing archive), 5-day chunks.
- Open-Meteo historical archive API (ERA5-based reanalysis), daily variables per grid-cell centre.

Label (per 0.25° grid cell and UTC day D):
    y = 1  if >= 1 VIIRS_SNPP_SP detection with confidence nominal or high fell in the cell on D
    y = 0  if no detection at all fell in the cell on D
    dropped if the only detections that day were low-confidence (ambiguous)

What the label means: "a satellite thermal anomaly was detected". It is NOT a confirmed wildfire, and
y = 0 is "nothing detected by VIIRS S-NPP", not "no fire" (clouds/overpass gaps hide fires).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

from app.core.config import BACKEND_DIR, settings
from app.ml.features import FEATURE_COLUMNS, build_grid, cell_for_point, compute_features, open_meteo_daily_to_frame
from app.services.firms_service import FIRMSClient
from app.services.weather_service import OpenMeteoClient, WeatherUnavailable

logger = logging.getLogger("dataset_builder")

LABEL_SOURCE = "VIIRS_SNPP_SP"
RAW_DIR = BACKEND_DIR / "data" / "raw"
PROCESSED_DIR = BACKEND_DIR / "data" / "processed"
WEATHER_WARMUP_DAYS = 45


def wait_for_transaction_budget(max_used: int = 4000) -> None:
    """Pause while the MAP_KEY's 10-minute FIRMS transaction budget is nearly used up."""
    import requests

    for _ in range(30):
        try:
            r = requests.get("https://firms.modaps.eosdis.nasa.gov/mapserver/mapkey_status/",
                             params={"MAP_KEY": settings.nasa_firms_map_key}, timeout=20)
            used = int(r.json().get("current_transactions", 0))
        except Exception:  # status endpoint unavailable: fall back to the retry delay
            return
        if used < max_used:
            return
        logger.info("FIRMS transaction budget %d/5000 used; waiting 60 s", used)
        time.sleep(60)


def download_firms(start: date, end: date, source: str = LABEL_SOURCE, sleep_s: float = 0.3) -> pd.DataFrame:
    """Download FIRMS archive in 5-day chunks (cached as parsed CSV per chunk; resumable)."""
    out_dir = RAW_DIR / "firms" / source
    out_dir.mkdir(parents=True, exist_ok=True)
    client = FIRMSClient()
    chunk_start = start
    frames = []
    failures = []
    n_chunks = ((end - start).days // 5) + 1
    i = 0
    while chunk_start <= end:
        i += 1
        days = min(5, (end - chunk_start).days + 1)
        path = out_dir / f"{chunk_start.isoformat()}_{days}.csv"
        if not path.exists():
            result = None
            for attempt in range(15):
                wait_for_transaction_budget()
                result = client.fetch_area(source, bbox=settings.region_bbox, day_range=days, start_date=chunk_start, use_cache=False)
                if result.ok:
                    break
                # FIRMS answers "Invalid MAP_KEY" when the 10-minute transaction budget is exhausted.
                logger.info("FIRMS chunk %s attempt %d failed (%s); waiting 60 s", chunk_start, attempt + 1, result.error)
                time.sleep(60)
            if not result or not result.ok:
                failures.append({"chunk_start": chunk_start.isoformat(), "error": result.error if result else "unknown"})
                logger.warning("FIRMS chunk %s failed: %s", chunk_start, result.error if result else "unknown")
                chunk_start += timedelta(days=days)
                continue
            pd.DataFrame([d.as_dict() for d in result.detections]).to_csv(path, index=False)
            time.sleep(sleep_s)
        if path.stat().st_size > 2:
            try:
                frames.append(pd.read_csv(path, dtype={"confidence_raw": str}))
            except pd.errors.EmptyDataError:
                pass
        if i % 50 == 0:
            logger.info("FIRMS progress: %d/%d chunks", i, n_chunks)
        chunk_start += timedelta(days=days)
    if failures:
        (out_dir / "_failures.json").write_text(json.dumps(failures, indent=2))
        raise RuntimeError(f"{len(failures)} FIRMS chunks failed; rerun to resume (see {out_dir / '_failures.json'})")
    if not frames:
        return pd.DataFrame(columns=["latitude", "longitude", "detection_time", "confidence_level"])
    df = pd.concat(frames, ignore_index=True)
    df["detection_time"] = pd.to_datetime(df["detection_time"])
    return df


def download_weather(start: date, end: date) -> dict[str, pd.DataFrame]:
    """Daily archive weather per cell centre, fetched in calendar-year pieces (each cached; resumable)."""
    out_dir = RAW_DIR / "weather"
    out_dir.mkdir(parents=True, exist_ok=True)
    client = OpenMeteoClient()
    frames = {}
    for cell in build_grid(settings.bbox_tuple):
        parts = []
        for year in range(start.year, end.year + 1):
            p_start, p_end = max(start, date(year, 1, 1)), min(end, date(year, 12, 31))
            path = out_dir / f"{cell.cell_id}_{p_start.isoformat()}_{p_end.isoformat()}.json"
            if not path.exists():
                for attempt in range(5):
                    try:
                        payload = client.daily_archive(cell.lat_center, cell.lon_center, p_start, p_end)
                        break
                    except WeatherUnavailable as exc:
                        logger.warning("Open-Meteo archive %s %d attempt %d failed: %s", cell.cell_id, year, attempt + 1, exc)
                        time.sleep(15 * (attempt + 1))
                else:
                    raise RuntimeError(f"Open-Meteo archive failed for {cell.cell_id} {year}")
                path.write_text(json.dumps(payload))
                time.sleep(0.5)
            parts.append(open_meteo_daily_to_frame(json.loads(path.read_text())))
        df = pd.concat(parts).sort_index()
        frames[cell.cell_id] = df[~df.index.duplicated(keep="first")]
        logger.info("Weather %s: %d days", cell.cell_id, len(frames[cell.cell_id]))
    return frames


def build_dataset(start: date, end: date) -> Path:
    bbox = settings.bbox_tuple
    cells = build_grid(bbox)
    logger.info("Grid: %d cells over bbox %s", len(cells), settings.region_bbox)

    fires = download_firms(start, end)
    logger.info("FIRMS %s detections in bbox: %d", LABEL_SOURCE, len(fires))
    weather = download_weather(start - timedelta(days=WEATHER_WARMUP_DAYS), end)

    # Label aggregation per cell-day
    if len(fires):
        fires["cell_id"] = [cell_for_point(la, lo, bbox) for la, lo in zip(fires["latitude"], fires["longitude"])]
        fires = fires.dropna(subset=["cell_id"])
        fires["date"] = fires["detection_time"].dt.normalize()
        fires["confident"] = fires["confidence_level"].isin(["nominal", "high"])
        agg = fires.groupby(["cell_id", "date"]).agg(n_det=("confident", "size"), n_confident=("confident", "sum")).reset_index()
    else:
        agg = pd.DataFrame(columns=["cell_id", "date", "n_det", "n_confident"])

    tables = []
    for cell in cells:
        feats = compute_features(weather[cell.cell_id], cell)
        feats = feats.loc[pd.Timestamp(start):pd.Timestamp(end)].copy()
        feats["cell_id"] = cell.cell_id
        feats = feats.reset_index()
        tables.append(feats)
    table = pd.concat(tables, ignore_index=True)
    table = table.merge(agg, on=["cell_id", "date"], how="left")
    table[["n_det", "n_confident"]] = table[["n_det", "n_confident"]].fillna(0).astype(int)
    ambiguous = (table["n_det"] > 0) & (table["n_confident"] == 0)
    table = table.loc[~ambiguous].copy()
    table["label"] = (table["n_confident"] > 0).astype(int)
    before = len(table)
    table = table.dropna(subset=FEATURE_COLUMNS)

    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    out = PROCESSED_DIR / "training_dataset.csv"
    table.to_csv(out, index=False)
    digest = hashlib.sha256(out.read_bytes()).hexdigest()

    provenance = {
        "built_at_utc": datetime.utcnow().isoformat() + "Z",
        "period": {"start": start.isoformat(), "end": end.isoformat()},
        "region": {"name": settings.region_name, "bbox_west_south_east_north": settings.region_bbox, "grid_step_deg": 0.25, "n_cells": len(cells)},
        "label_source": {
            "provider": "NASA FIRMS",
            "product": LABEL_SOURCE,
            "api": "https://firms.modaps.eosdis.nasa.gov/api/area/",
            "label_definition": "1 if >=1 nominal/high-confidence VIIRS S-NPP detection in the cell on UTC day D; 0 if no detection; low-confidence-only cell-days dropped",
            "caveat": "Satellite thermal anomalies, not confirmed wildfires. 0 means nothing detected, not no fire.",
            "detections_in_bbox": int(len(fires)),
        },
        "feature_source": {
            "provider": "Open-Meteo historical archive (ERA5-based reanalysis)",
            "api": "https://archive-api.open-meteo.com/v1/archive",
            "leakage_rule": "features for day D use weather from D-1 and earlier only",
            "feature_columns": FEATURE_COLUMNS,
        },
        "rows": int(len(table)),
        "rows_dropped_missing_features": int(before - len(table)),
        "rows_dropped_ambiguous_low_confidence": int(ambiguous.sum()),
        "positives": int(table["label"].sum()),
        "positive_rate": float(table["label"].mean()) if len(table) else None,
        "sha256": digest,
    }
    (PROCESSED_DIR / "training_dataset_provenance.json").write_text(json.dumps(provenance, indent=2))
    logger.info("Wrote %s (%d rows, %d positives)", out, len(table), provenance["positives"])
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--start", default="2013-01-01")
    parser.add_argument("--end", default="2026-09-30")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if not settings.firms_configured:
        logger.error("NASA_FIRMS_MAP_KEY is not configured in backend/.env")
        return 2
    build_dataset(date.fromisoformat(args.start), date.fromisoformat(args.end))
    return 0


if __name__ == "__main__":
    sys.exit(main())
