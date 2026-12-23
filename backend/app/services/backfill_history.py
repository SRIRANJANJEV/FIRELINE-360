"""Load cached FIRMS archive chunks (downloaded by app.ml.dataset_builder) into the database.

Usage (from backend/):
    python -m app.services.backfill_history            # all cached products
    python -m app.services.backfill_history VIIRS_SNPP_SP

Inserts are de-duplicated against existing rows, and each product is recorded in ingestion_runs.
"""
from __future__ import annotations

import logging
import sys
from datetime import datetime

import pandas as pd

from app.core.config import BACKEND_DIR
from app.core.database import SessionLocal, init_db
from app.services.firms_service import FirmsDetection, FirmsFetchResult
from app.services.ingestion_service import store_firms_result

logger = logging.getLogger("backfill")
RAW = BACKEND_DIR / "data" / "raw" / "firms"


def _opt(v):
    return None if pd.isna(v) else v


def backfill(product: str) -> dict:
    files = sorted((RAW / product).glob("*.csv"))
    detections: list[FirmsDetection] = []
    for f in files:
        if f.stat().st_size <= 2:
            continue
        try:
            df = pd.read_csv(f, dtype={"confidence_raw": str, "version": str, "satellite": str})
        except pd.errors.EmptyDataError:
            continue
        for r in df.itertuples(index=False):
            detections.append(FirmsDetection(
                latitude=float(r.latitude), longitude=float(r.longitude),
                detection_time=pd.Timestamp(r.detection_time).to_pydatetime(), source=r.source,
                satellite=_opt(r.satellite), instrument=_opt(r.instrument), confidence_raw=str(r.confidence_raw),
                confidence_level=_opt(r.confidence_level), confidence=_opt(r.confidence),
                brightness_temperature=_opt(r.brightness_temperature), frp=_opt(r.frp),
                daynight=_opt(r.daynight), version=_opt(r.version),
            ))
    db = SessionLocal()
    try:
        summary = store_firms_result(db, FirmsFetchResult(source=product, ok=True, detections=detections, fetched_at=datetime.utcnow()), dataset="firms_archive")
    finally:
        db.close()
    logger.info("%s: %d files, %d detections, %d inserted, %d duplicates", product, len(files), summary["fetched"], summary["inserted"], summary["duplicates"])
    return summary


def main(argv: list[str]) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    init_db()
    products = argv or [p.name for p in RAW.iterdir() if p.is_dir()] if RAW.exists() else []
    if not products:
        logger.error("No cached FIRMS archive under %s. Run: python -m app.ml.dataset_builder", RAW)
        return 2
    for p in products:
        backfill(p)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
