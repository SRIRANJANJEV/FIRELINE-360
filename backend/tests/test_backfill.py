import pandas as pd

from app.core.database import SessionLocal, init_db
from app.models.fire_event import FireEvent
from app.services import backfill_history


def test_backfill_is_idempotent(tmp_path, monkeypatch):
    init_db()
    prod = tmp_path / "VIIRS_SNPP_SP"
    prod.mkdir()
    pd.DataFrame([
        {"latitude": 11.41, "longitude": 76.71, "detection_time": "2019-03-01 08:00:00", "source": "VIIRS_SNPP_SP",
         "satellite": "N", "instrument": "VIIRS", "confidence_raw": "n", "confidence_level": "nominal", "confidence": None,
         "brightness_temperature": 330.1, "frp": 5.5, "daynight": "D", "version": "2"},
        {"latitude": 11.52, "longitude": 76.82, "detection_time": "2019-03-02 20:00:00", "source": "VIIRS_SNPP_SP",
         "satellite": "N", "instrument": "VIIRS", "confidence_raw": "h", "confidence_level": "high", "confidence": None,
         "brightness_temperature": 345.0, "frp": 20.0, "daynight": "N", "version": "2"},
    ]).to_csv(prod / "2019-03-01_5.csv", index=False)
    (prod / "2019-03-06_5.csv").write_text("")  # empty chunk (no detections) must be tolerated
    monkeypatch.setattr(backfill_history, "RAW", tmp_path)

    first = backfill_history.backfill("VIIRS_SNPP_SP")
    second = backfill_history.backfill("VIIRS_SNPP_SP")
    assert first["inserted"] == 2 and second["inserted"] == 0 and second["duplicates"] == 2
    db = SessionLocal()
    try:
        rows = db.query(FireEvent).filter(FireEvent.source == "VIIRS_SNPP_SP").all()
        assert len(rows) == 2 and {r.confidence_level for r in rows} == {"nominal", "high"}
    finally:
        db.close()
