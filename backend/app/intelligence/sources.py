"""Data-source inventory and freshness.

Freshness classes (never inferred optimistically):
  live         newest data younger than the source's live threshold
  stale        older than the threshold; shown with its age, never presented as current
  no_data      the source is configured but nothing has been received
  not_configured  missing credentials/files
  static       a fixed dataset (competition files, historical archives); not live by definition
  on_demand    fetched at request time and not stored (freshness is reported per response)
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.platform.timeutil import iso_z, utcnow


@dataclass
class Source:
    id: str
    name: str
    kind: str  # satellite_thermal / weather_observation / weather_forecast / reanalysis / terrain / historical / station / iot / simulation_dataset
    provider: str
    access: str  # pull_api / push_api / local_file / archive
    cadence: str
    live_threshold_minutes: int | None
    spatial_resolution: str
    units: str
    used_by: list[str]
    notes: str = ""
    limitations: list[str] = field(default_factory=list)


SOURCES: list[Source] = [
    Source("nasa_firms_nrt", "NASA FIRMS near-real-time thermal anomalies", "satellite_thermal", "NASA LANCE FIRMS (VIIRS NOAA-20/21, MODIS)",
           "pull_api", "several overpasses/day; NRT latency ~3 h", 12 * 60, "VIIRS 375 m, MODIS 1 km pixel (location = pixel centre)",
           "brightness K, FRP MW, confidence low/nominal/high (VIIRS) or 0-100 (MODIS)", ["Live Monitoring", "Satellite intelligence"],
           limitations=["Thermal anomalies are not verified wildfires.", "No detection does not mean no fire (cloud, overpass gaps)."]),
    Source("nasa_firms_archive", "NASA FIRMS standard-processing archive (VIIRS S-NPP SP)", "historical", "NASA FIRMS", "archive",
           "historical backfill", None, "VIIRS 375 m", "as above", ["Nilgiris ML training labels", "Historical analysis"]),
    Source("open_meteo_current", "Open-Meteo current conditions", "weather_observation", "Open-Meteo (NWP model analysis)", "pull_api",
           "on request; stored snapshots", 3 * 60, "model grid ~9-11 km (not a ground station)", "degC, %, m/s, deg, mm",
           ["Weather", "Heuristic indicator", "Environment"], limitations=["Model output, not an in-situ measurement."]),
    Source("open_meteo_forecast", "Open-Meteo daily forecast + recent days", "weather_forecast", "Open-Meteo", "pull_api",
           "fetched per Nilgiris forecast run (cached 30 min)", None, "model grid ~9-11 km", "daily aggregates", ["Nilgiris ML forecast inputs"]),
    Source("open_meteo_archive", "Open-Meteo historical archive (ERA5-based reanalysis)", "reanalysis", "Open-Meteo / ECMWF ERA5", "archive",
           "historical", None, "~25 km (ERA5)", "daily aggregates", ["Nilgiris ML training features"]),
    Source("blackout_competition", "PS1 BLACKOUT competition dataset (10 CSVs)", "simulation_dataset", "Ooty Hacks 2026 organisers", "local_file",
           "static", None, "64x64 grid, 100 m cells, local metres (no geographic reference)", "see docs/BLACKOUT_DATA_LINEAGE.md",
           ["BLACKOUT simulation"], limitations=["Simulation data, not real fires.", "Grid is not georeferenced; it cannot be placed on a real map."]),
    Source("blackout_terrain", "BLACKOUT terrain and fuel (terrain.csv)", "terrain", "Ooty Hacks 2026 organisers", "local_file", "static", None,
           "100 m cells, local grid", "elevation m (ft converted), fuel density/moisture fraction, land cover", ["BLACKOUT simulation", "Environment"]),
    Source("nilgiris_terrain", "Terrain for the Nilgiris region", "terrain", "none configured", "none", "—", None, "—", "—", [],
           notes="No DEM or fuel map is integrated for the real region. Terrain is reported as unavailable rather than approximated."),
    Source("environmental_stations", "Environmental monitoring stations (push API)", "station", "organisation-operated", "push_api",
           "as reported", 3 * 60, "point; precision as declared", "canonical units (see ingestion.CANONICAL)", ["Environment"]),
    Source("iot_sensors", "IoT field sensors (push API, future integrations)", "iot", "organisation-operated", "push_api", "as reported", 60,
           "point; precision as declared", "canonical units", ["Environment"]),
]
BY_ID = {s.id: s for s in SOURCES}


def classify(latest: datetime | None, threshold_min: int | None, now: datetime | None = None) -> dict:
    now = now or utcnow()
    if latest is None:
        return {"freshness": "no_data", "data_as_of": None, "age_minutes": None}
    age = (now - latest).total_seconds() / 60
    status = "live" if threshold_min is None or age <= threshold_min else "stale"
    return {"freshness": status, "data_as_of": iso_z(latest), "age_minutes": round(age, 1), "live_threshold_minutes": threshold_min}


def _last_run(db: Session, dataset: str, source_like: str | None = None) -> dict:
    from app.models.weather import IngestionRun
    q = db.query(IngestionRun).filter(IngestionRun.dataset == dataset)
    if source_like:
        q = q.filter(IngestionRun.source.like(source_like))
    last = q.order_by(IngestionRun.started_at.desc(), IngestionRun.id.desc()).first()
    ok = q.filter(IngestionRun.ok == 1).order_by(IngestionRun.started_at.desc()).first()
    fails = q.filter(IngestionRun.ok == 0).count()
    return {"last_attempt": iso_z(last.started_at) if last else None, "last_attempt_ok": bool(last.ok) if last else None,
            "last_success": iso_z(ok.started_at) if ok else None, "last_error": (last.error or "")[:300] if last and not last.ok else None,
            "failed_runs_total": fails}


def inventory(db: Session) -> list[dict]:
    from app.competition.blackout import data as D
    from app.core.config import settings
    from app.intelligence.models import SensorObservation
    from app.models.fire_event import FireEvent
    from app.models.weather import WeatherObservation

    out = []
    for s in SOURCES:
        d = asdict(s)
        if s.id == "nasa_firms_nrt":
            latest = db.query(func.max(FireEvent.detection_time)).filter(FireEvent.source.like("%NRT")).scalar()
            st = classify(latest, s.live_threshold_minutes) if settings.firms_configured else {"freshness": "not_configured"}
            st.update(records=db.query(FireEvent).filter(FireEvent.source.like("%NRT")).count(), ingestion=_last_run(db, "firms"))
        elif s.id == "nasa_firms_archive":
            latest = db.query(func.max(FireEvent.detection_time)).filter(~FireEvent.source.like("%NRT")).scalar()
            st = {"freshness": "static", "data_as_of": iso_z(latest),
                  "records": db.query(FireEvent).filter(~FireEvent.source.like("%NRT")).count(), "ingestion": _last_run(db, "firms_archive")}
        elif s.id == "open_meteo_current":
            latest = db.query(func.max(WeatherObservation.timestamp)).scalar()
            st = classify(latest, s.live_threshold_minutes)
            st.update(records=db.query(WeatherObservation).count(), ingestion=_last_run(db, "weather"))
        elif s.id in ("open_meteo_forecast", "open_meteo_archive"):
            st = {"freshness": "on_demand" if s.id == "open_meteo_forecast" else "static"}
        elif s.id in ("blackout_competition", "blackout_terrain"):
            st = {"freshness": "static" if D.raw_present() else "not_configured", "local_path": "backend/data/competition/blackout/raw"}
        elif s.id == "nilgiris_terrain":
            st = {"freshness": "not_configured"}
        else:
            src = "station" if s.id == "environmental_stations" else "iot"
            q = db.query(SensorObservation).filter(SensorObservation.source_id.like(f"{src}%"))
            latest = q.with_entities(func.max(SensorObservation.observed_at)).scalar()
            st = classify(latest, s.live_threshold_minutes)
            st.update(records=q.count(), missing_values=q.filter(SensorObservation.status == "missing").count(),
                      stations=q.with_entities(func.count(func.distinct(SensorObservation.station_id))).scalar(),
                      ingestion=_last_run(db, "sensor", f"{src}%"))
        d["status"] = st
        out.append(d)
    return out
