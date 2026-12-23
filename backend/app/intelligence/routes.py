"""Unified intelligence API: /api/intel/*.

Every endpoint requires login. Engines keep their own implementations and payloads; this layer adds the standard
envelope (kind, quantity, provenance, freshness, uncertainty, limitations), history, monitoring and registry.
"""
from __future__ import annotations

import json
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.intelligence import geo, registry
from app.intelligence.contracts import envelope
from app.intelligence.ingestion import ValidationError, ingest_observations, run_source
from app.intelligence.models import ModelRegistryEntry, SensorObservation
from app.intelligence.monitoring import monitoring_summary, record_as_dict, record_run, summarise_nilgiris_grid, timed
from app.intelligence.sources import BY_ID, SOURCES, classify, inventory
from app.intelligence.firms_monitor import FirmsMonitorRequest
from app.platform import auth as A
from app.platform import rbac
from app.platform.middleware import request_id
from app.platform.models import Incident, IncidentEvidence, PredictionRecord
from app.platform.services import audit
from app.platform.timeutil import iso_z, utcnow

router = APIRouter(prefix="/intel", tags=["intelligence"])
READ = A.require("engine.read")


def _ctx(request: Request) -> dict:
    return {"request_id": request_id(request), "ip": A.client_ip(request)}


# ---------------------------------------------------------------- catalogue -------------------------------------------------------
@router.get("/catalog")
def catalog(_: A.Principal = Depends(READ)):
    products = [
        {"product": "thermal_detections", "kind": "observation", "endpoint": "/api/intel/observations/thermal",
         "meaning": "NASA FIRMS satellite thermal anomalies. Unverified; not wildfires until confirmed by people."},
        {"product": "confirmed_incidents", "kind": "incident", "endpoint": "/api/incidents?status=confirmed",
         "meaning": "Incidents confirmed by authorised personnel with a stated basis."},
        {"product": "historical_detections", "kind": "historical", "endpoint": "/api/intel/observations/history",
         "meaning": "Archived FIRMS detections aggregated by month."},
        {"product": "nilgiris_detection_likelihood", "kind": "prediction", "endpoint": "/api/intel/nilgiris/forecast",
         "meaning": "Calibrated probability that VIIRS S-NPP detects >=1 thermal anomaly in a 0.25 deg cell on a UTC day. Not a wildfire probability."},
        {"product": "heuristic_fire_weather_indicator", "kind": "prediction", "endpoint": "/api/risk/predict",
         "meaning": "Rule-based fire-weather indicator from current weather. Not a trained model."},
        {"product": "blackout_simulation", "kind": "simulation", "endpoint": "/api/intel/blackout/overview + /api/blackout/{scenario}/{cutoff}",
         "meaning": "Competition-grid fire-state estimates and 3/6-step forecasts. CAL01 evaluated; BLIND01/02 unevaluated."},
        {"product": "environment", "kind": "environment", "endpoint": "/api/intel/environment",
         "meaning": "Weather (model analysis) and station/IoT observations, each labelled by source, time and freshness."},
        {"product": "model_registry", "kind": "registry", "endpoint": "/api/intel/models", "meaning": "Registered models, evaluation, deployment state."},
        {"product": "prediction_monitoring", "kind": "monitoring", "endpoint": "/api/intel/monitoring", "meaning": "Execution status, history, distributions."},
    ]
    return envelope("catalog", "intelligence_catalog", products,
                    limitations=["Different products answer different questions; their numbers are not interchangeable."])


# ---------------------------------------------------------------- sources & ingestion --------------------------------------------
@router.get("/sources")
def sources(_: A.Principal = Depends(READ), db: Session = Depends(get_db)):
    return envelope("catalog", "data_sources", inventory(db))


@router.post("/sources/{source_id}/run")
def run(source_id: str, request: Request, p: A.Principal = Depends(A.require("data.ingest")), db: Session = Depends(get_db)):
    if source_id not in BY_ID:
        raise HTTPException(status_code=404, detail="Unknown source")
    try:
        result = run_source(db, source_id)
    except ValidationError as e:
        raise HTTPException(status_code=400, detail=str(e))
    audit(db, p.user, "data.pull", "source", source_id, {"ok": result["ok"], "attempts": len(result.get("attempts", []))}, **_ctx(request),
          outcome="success" if result["ok"] else "failure")
    db.commit()
    return result


class SensorRecord(BaseModel):
    station_id: str = Field(min_length=1, max_length=80)
    variable: str = Field(min_length=1, max_length=40)
    value: float | str | None = None
    unit: str = Field(min_length=1, max_length=20)
    observed_at: str = Field(min_length=10, max_length=40)
    latitude: float | None = None
    longitude: float | None = None
    location_precision_m: float | None = Field(default=None, ge=0)
    quality: float | None = None


class SensorBatch(BaseModel):
    source_id: str = Field(min_length=3, max_length=60, pattern=r"^(station|iot)[a-z0-9_.-]*$")
    records: list[SensorRecord] = Field(min_length=1, max_length=5000)


@router.post("/observations/sensors", status_code=202)
def push_sensors(body: SensorBatch, request: Request, p: A.Principal = Depends(A.require("data.ingest")), db: Session = Depends(get_db)):
    s = ingest_observations(db, body.source_id, [r.model_dump() for r in body.records], organisation_id=p.user.organisation_id)
    audit(db, p.user, "data.ingest", "source", body.source_id, {k: v for k, v in s.as_dict().items() if k != "errors"}, **_ctx(request),
          outcome="success" if not s.rejected and not s.conflicts else "failure")
    db.commit()
    return s.as_dict()


# ---------------------------------------------------------------- satellite intelligence -----------------------------------------
@router.get("/observations/thermal")
def thermal(hours: int = Query(72, ge=1, le=24 * 365), bbox: str | None = None, confidence: str | None = Query(None, pattern="^(low|nominal|high)$"),
            limit: int = Query(2000, ge=1, le=10000), p: A.Principal = Depends(READ), db: Session = Depends(get_db)):
    from app.models.fire_event import FireEvent
    try:
        box = geo.parse_bbox(bbox)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    since = utcnow() - timedelta(hours=hours)
    q = db.query(FireEvent).filter(FireEvent.detection_time >= since)
    if confidence:
        q = q.filter(FireEvent.confidence_level == confidence)
    if box:
        w, s, e, n = box
        q = q.filter(FireEvent.longitude.between(w, e), FireEvent.latitude.between(s, n))
    rows = q.order_by(FireEvent.detection_time.desc()).limit(limit).all()
    refs = {f"fire_event:{r.id}" for r in rows}
    linked: dict[str, list[str]] = {}
    if refs:
        inc_q = db.query(Incident.public_id, Incident.source_ref, Incident.status, Incident.organisation_id)
        ev_q = db.query(Incident.public_id, IncidentEvidence.reference, Incident.status, Incident.organisation_id).join(
            IncidentEvidence, IncidentEvidence.incident_id == Incident.id).filter(IncidentEvidence.reference.in_(refs))
        for pid, ref, st, org in list(inc_q.filter(Incident.source_ref.in_(refs)).all()) + list(ev_q.all()):
            if p.user.role == rbac.SUPER_ADMIN or org == p.user.organisation_id:  # never reveal other organisations' incidents
                linked.setdefault(ref, []).append(f"{pid} ({st})")
    res = {"VIIRS": 375, "MODIS": 1000}
    data = [{"id": r.id, "reference": f"fire_event:{r.id}", "latitude": r.latitude, "longitude": r.longitude,
             "pixel_size_m": res.get(r.instrument or "", None), "acquisition_time": iso_z(r.detection_time), "ingested_at": iso_z(r.ingested_at),
             "source": r.source, "satellite": r.satellite, "instrument": r.instrument, "confidence_level": r.confidence_level,
             "confidence_raw": r.confidence_raw, "brightness_k": r.brightness_temperature, "frp_mw": r.frp, "daynight": r.daynight,
             "processing": "near-real-time" if (r.source or "").endswith("NRT") else "standard (archive)",
             "verification_status": "linked_to_incident" if f"fire_event:{r.id}" in linked else "unverified_thermal_anomaly",
             "linked_incidents": linked.get(f"fire_event:{r.id}", [])} for r in rows]
    latest = rows[0].detection_time if rows else None
    return envelope("observation", "thermal_detections", data, quantity="satellite thermal anomaly (pixel centre)",
                    data_as_of=iso_z(latest), freshness=classify(latest, BY_ID["nasa_firms_nrt"].live_threshold_minutes),
                    provenance={"provider": "NASA FIRMS", "window_hours": hours, "bbox": bbox or settings.region_bbox},
                    uncertainty={"sensor": "Per-detection confidence as delivered (VIIRS low/nominal/high, MODIS 0-100); location uncertain "
                                           "within the pixel; clouds and overpass timing cause missed detections."},
                    limitations=["A thermal anomaly is not a verified wildfire.", "No detection is not evidence of no fire.",
                                 "verification_status only reflects links to incidents in your organisation."])


@router.get("/observations/history")
def thermal_history(_: A.Principal = Depends(READ), db: Session = Depends(get_db)):
    from app.models.fire_event import FireEvent
    month = func.strftime("%Y-%m", FireEvent.detection_time)
    rows = db.query(month, FireEvent.source, func.count()).group_by(month, FireEvent.source).order_by(month).all()
    first_last = db.query(func.min(FireEvent.detection_time), func.max(FireEvent.detection_time)).one()
    return envelope("historical", "thermal_detections_by_month", [{"month": m, "source": s, "detections": n} for m, s, n in rows],
                    quantity="count of satellite thermal anomalies", data_as_of=iso_z(first_last[1]),
                    provenance={"period": [iso_z(first_last[0]), iso_z(first_last[1])]}, freshness="static",
                    limitations=["Counts depend on satellite availability (e.g. VIIRS S-NPP ended 2026-11-02); not fire counts."])


# ---------------------------------------------------------------- environment ----------------------------------------------------
@router.get("/environment")
def environment(lat: float = Query(settings.default_latitude, ge=-90, le=90), lon: float = Query(settings.default_longitude, ge=-180, le=180),
                radius_km: float = Query(50, gt=0, le=500), _: A.Principal = Depends(READ), db: Session = Depends(get_db)):
    from app.models.weather import WeatherObservation
    w = db.query(WeatherObservation).order_by(WeatherObservation.timestamp.desc()).limit(200).all()
    near = [x for x in w if geo.haversine_km(lat, lon, x.latitude, x.longitude) <= radius_km]
    wx = near[0] if near else None
    thr = BY_ID["open_meteo_current"].live_threshold_minutes
    weather = None
    if wx:
        val = lambda v, u: {"value": v, "unit": u, "status": "valid" if v is not None else "missing"}  # noqa: E731
        weather = {"source": "open_meteo_current", "nature": "NWP model analysis (not an in-situ measurement)",
                   "location": {"lat": wx.latitude, "lon": wx.longitude, "distance_km": round(geo.haversine_km(lat, lon, wx.latitude, wx.longitude), 2),
                                "precision": "model grid ~9-11 km"},
                   "valid_time": iso_z(wx.timestamp), **classify(wx.timestamp, thr),
                   "variables": {"temperature": val(wx.temperature, "degC"), "relative_humidity": val(wx.humidity, "percent"),
                                 # stored Open-Meteo wind is km/h (provider default); canonical unit here is m/s
                                 "wind_speed": val(None if wx.wind_speed is None else round(wx.wind_speed / 3.6, 2), "m/s"),
                                 "wind_direction": val(wx.wind_direction, "deg_from"),
                                 "precipitation": val(wx.precipitation, "mm")}}
    # latest value per (station, variable) within radius
    sub = db.query(SensorObservation.station_id, SensorObservation.variable, func.max(SensorObservation.observed_at).label("t")) \
        .group_by(SensorObservation.station_id, SensorObservation.variable).subquery()
    rows = db.query(SensorObservation).join(sub, (SensorObservation.station_id == sub.c.station_id) & (SensorObservation.variable == sub.c.variable)
                                            & (SensorObservation.observed_at == sub.c.t)).all()
    stations: dict[str, dict] = {}
    for r in rows:
        if r.latitude is None or geo.haversine_km(lat, lon, r.latitude, r.longitude) > radius_km:
            continue
        st = stations.setdefault(r.station_id, {"station_id": r.station_id, "source_id": r.source_id, "latitude": r.latitude, "longitude": r.longitude,
                                                "location_precision_m": r.location_precision_m,
                                                "distance_km": round(geo.haversine_km(lat, lon, r.latitude, r.longitude), 2), "variables": {}})
        thr_s = BY_ID["iot_sensors" if r.source_id.startswith("iot") else "environmental_stations"].live_threshold_minutes
        st["variables"][r.variable] = {"value": r.value, "unit": r.unit, "status": r.status, "quality": r.quality, "observed_at": iso_z(r.observed_at),
                                       **classify(r.observed_at, thr_s)}
    terrain = {"nilgiris": {"available": False, "reason": "No DEM or fuel map is integrated for the real region; terrain is not approximated."},
               "blackout_grid": {"available": True, "endpoint": "/api/intel/environment/blackout-terrain", "note": "Competition grid only (unreferenced)."}}
    return envelope("environment", "environmental_conditions", {"query": {"lat": lat, "lon": lon, "radius_km": radius_km}, "weather": weather,
                                                                 "stations": list(stations.values()), "terrain": terrain,
                                                                 "fuel": {"available": False, "reason": "No fuel-moisture source for the real region."}},
                    data_as_of=weather["valid_time"] if weather else None,
                    uncertainty={"sensor": "Station/IoT values carry the provider quality flag where supplied; weather is model analysis."},
                    limitations=["Missing values are reported as missing, never as zero.", "Stale values are labelled stale with their age."])


@router.get("/environment/blackout-terrain")
def blackout_terrain(_: A.Principal = Depends(READ)):
    from app.competition.blackout import data as D
    if not D.raw_present():
        raise HTTPException(status_code=404, detail="Competition data not available")
    t, rep = D.load_terrain()
    num = lambda c: {"min": float(t[c].min()), "median": float(t[c].median()), "max": float(t[c].max())}  # noqa: E731
    data = {"grid": {"size": D.GRID, "cell_m": D.CELL_M, "crs": "local metres (unreferenced)"},
            "elevation_m": num("elevation_m"), "slope_deg": num("slope_deg"), "fuel_density": num("fuel_density"), "fuel_moisture": num("fuel_moisture"),
            "land_cover_cells": {k: int(v) for k, v in t["land_cover"].value_counts().items()}, "burnable_cells": int(t["burnable"].sum()),
            "cleaning": rep}
    return envelope("environment", "blackout_terrain_summary", data, freshness="static", provenance={"source": "blackout_terrain"},
                    limitations=["Competition data; imputed fuel values are flagged in the engine (fuel_*_missing)."])


# ---------------------------------------------------------------- Nilgiris engine -------------------------------------------------
def _nilgiris_registry(db: Session) -> ModelRegistryEntry | None:
    return db.query(ModelRegistryEntry).filter_by(engine="nilgiris", runtime_loaded=1).first()


@router.get("/nilgiris/status")
def nilgiris_status(_: A.Principal = Depends(READ), db: Session = Depends(get_db)):
    from app.ml.inference_service import get_ml_service
    registry.sync(db)
    db.commit()
    reg = _nilgiris_registry(db)
    st = get_ml_service().get_model_status()
    last = db.query(PredictionRecord).filter_by(engine="nilgiris").order_by(PredictionRecord.id.desc()).first()
    inv = {s["id"]: s["status"] for s in inventory(db) if s["id"] in ("open_meteo_current", "nasa_firms_nrt")}
    return envelope("registry", "nilgiris_model_status", {"model": st, "registry": registry.as_dict(reg) if reg else None,
                                                         "last_run": record_as_dict(last) if last else None,
                                                         "data_availability": {"forecast_inputs": "open_meteo_forecast (fetched per run)", **inv}},
                    engine="nilgiris", model_version=st.get("model_version"), quantity=st.get("quantity"))


def _track_nilgiris(db: Session, request: Request, p: A.Principal, subject: str, fn, project):
    from app.ml.inference_service import QUANTITY, get_ml_service
    reg = _nilgiris_registry(db) or (registry.sync(db) and _nilgiris_registry(db))
    svc = get_ml_service()
    grid, err, ms = timed(svc.predict_grid)
    if err:
        out, missing, status = {"error": err}, [{"input": "engine", "reason": err}], "failed"
    else:
        out, missing, status = summarise_nilgiris_grid(grid)
    rec = None
    gen = (grid or {}).get("generated_at_utc")
    prev = db.query(PredictionRecord).filter_by(engine="nilgiris", subject="grid").order_by(PredictionRecord.id.desc()).first()
    if status == "failed" or not (prev and gen and json.loads(prev.output or "{}").get("engine_generated_at") == gen):
        rec = record_run(db, engine="nilgiris", quantity=QUANTITY, subject="grid", model_version=(grid or {}).get("model", {}).get("model_version"),
                         artifact_sha256=reg.artifact_sha256 if reg else None, registry_entry_id=reg.id if reg else None,
                         inputs={"region_bbox": settings.region_bbox, "weather": "open_meteo_forecast daily past 40 days + today",
                                 "engine_generated_at": gen}, output=out, status=status, duration_ms=round(ms, 1), error=err, missing=missing,
                         input_freshness={"open_meteo_forecast": gen}, request_id=request_id(request), actor_user_id=p.user.id)
        db.commit()
    else:
        rec = prev  # engine served its 30-min cache: same run, not a new prediction
    if err:
        raise HTTPException(status_code=503, detail=f"Nilgiris engine failed: {err}")
    data = project(grid)
    m = grid.get("model", {}) if grid else {}
    return envelope("prediction", subject, data, engine="nilgiris", model_version=m.get("model_version"), quantity=QUANTITY,
                    data_as_of=gen, freshness={"freshness": "on_demand", "engine_generated_at": gen, "engine_cache_minutes": 30},
                    provenance={"weather_source": grid.get("weather_source") if grid else None, "artifact_sha256": reg.artifact_sha256 if reg else None,
                                "registry_entry_id": reg.id if reg else None, "trained_at": m.get("trained_at_utc")},
                    uncertainty={"model": {"calibration": "Platt-calibrated probabilities", "test_metrics": m.get("test_metrics")},
                                 "inputs": {"source": "Open-Meteo forecasts/model analyses, not observations",
                                            "missing_predictions": out.get("missing") if isinstance(out, dict) else None}},
                    limitations=m.get("known_limitations", []) + ["Probability of a satellite detection, not of a confirmed wildfire."],
                    prediction_record_id=rec.id if rec else None)


@router.get("/ml/performance")
def ml_performance(_: A.Principal = Depends(READ), db: Session = Depends(get_db)):
    """ML Performance dashboard: stored, labelled evaluations of the served Nilgiris model plus live model health."""
    from app.intelligence.ml_performance import performance
    d = performance(db)
    return envelope("registry", "nilgiris_model_performance", d, engine="nilgiris", model_version=d["model"]["version"],
                    limitations=d["model"]["known_limitations"])


@router.get("/nilgiris/forecast")
def nilgiris_forecast(request: Request, p: A.Principal = Depends(READ), db: Session = Depends(get_db)):
    return _track_nilgiris(db, request, p, "nilgiris_grid_forecast", None, lambda g: g)


@router.get("/nilgiris/forecast/point")
def nilgiris_point(request: Request, lat: float = Query(..., ge=-90, le=90), lon: float = Query(..., ge=-180, le=180),
                   p: A.Principal = Depends(READ), db: Session = Depends(get_db)):
    from app.ml.inference_service import get_ml_service
    cell = geo.nilgiris_cell(lat, lon, settings.bbox_tuple)
    if cell is None:
        raise HTTPException(status_code=404, detail=f"Point is outside the modelled region {settings.region_bbox}")
    return _track_nilgiris(db, request, p, "nilgiris_point_forecast", None,
                           lambda g: {**get_ml_service().point_forecast(lat, lon), "cell_geometry": cell})


@router.get("/nilgiris/history")
def nilgiris_history(limit: int = Query(50, ge=1, le=500), include_values: bool = False, _: A.Principal = Depends(READ), db: Session = Depends(get_db)):
    rows = db.query(PredictionRecord).filter_by(engine="nilgiris").order_by(PredictionRecord.id.desc()).limit(limit).all()
    return envelope("monitoring", "nilgiris_forecast_history", [record_as_dict(r, include_values) for r in rows], engine="nilgiris")


# ---------------------------------------------------------------- BLACKOUT engine -------------------------------------------------
@router.get("/blackout/overview")
def blackout_overview(_: A.Principal = Depends(READ), db: Session = Depends(get_db)):
    from app.api.routes import blackout as B
    from app.competition.blackout import data as D
    if not D.raw_present():
        raise HTTPException(status_code=404, detail="Competition data not available")
    st = B.status()
    cmp = st.get("comparison") or {}
    scen = B.scenarios()["scenarios"]
    winds = {}
    for s in scen:
        for c in s["checkpoints"]:
            mp = D.OUTPUT_DIR / "meta" / f"{s['scenario_id']}_cutoff_{c['cutoff_step']:02d}.json"
            if mp.exists():
                wx = json.loads(mp.read_text())["weather"]
                winds.setdefault(s["scenario_id"], []).append({"cutoff": c["cutoff_step"], **{k: wx.get(k) for k in (
                    "wind_from_now", "wind_ms_now", "wind_shift_12", "wind_from_12_steps_earlier", "stations_reporting")}})
    analysis = B.analysis()
    rob = (analysis.get("robustness") or {}).get("by_sector")
    try:
        bench = B.resource_benchmark(None)
    except HTTPException:
        bench = None
    evaluation = {"CAL01": {"labelled": True, "method": "forward chaining on CAL01 checkpoints 30/42/54/66",
                            "v1_vs_v2": cmp.get("targets"), "decision": cmp.get("decision")},
                  "BLIND01": {"labelled": False, "evaluation": None, "reason": "No labels exist; performance is unknown and is never estimated."},
                  "BLIND02": {"labelled": False, "evaluation": None, "reason": "No labels exist; performance is unknown and is never estimated."}}
    registry.sync(db)
    db.commit()
    models = [registry.as_dict(e) for e in db.query(ModelRegistryEntry).filter_by(engine="blackout").all()]
    return envelope("simulation", "blackout_overview", {
        "primary_version": st.get("primary_version"), "version_labels": st.get("version_labels"), "scenarios": scen,
        "evaluation": evaluation, "directional_performance_cal01": rob, "wind_analysis": winds,
        "resource_policies": {"version": bench["version"], "results": bench["results"], "recommendations": bench["recommendations"]} if bench else None,
        "what_if": bench.get("what_if") if bench else None, "models": models,
        "detail_endpoints": {"checkpoint": "/api/blackout/{scenario}/{cutoff}?version=v1|v2", "benchmark": "/api/blackout/benchmark",
                             "analysis": "/api/blackout/analysis"}},
        engine="blackout", model_version=st.get("primary_version"), quantity="cell fire-state probabilities on the competition grid",
        freshness="static", provenance={"dataset": "PS1 THE BLACKOUT (local files)", "offline": True},
        uncertainty={"model": "v2 is a 400-run Monte-Carlo ensemble; PR-AUC varies by up to ~0.03 between seeds",
                     "sensor": "Thermal packets carry quality hints and latency; only packets available by the cutoff are used"},
        limitations=["Competition simulation data, not real fires.", "Only CAL01 is labelled; BLIND metrics do not exist.",
                     "What-if results depend on an ASSUMED unit effectiveness; containment is not measured."])


# ---------------------------------------------------------------- model registry -------------------------------------------------
@router.get("/models")
def models(engine: str | None = None, _: A.Principal = Depends(READ), db: Session = Depends(get_db)):
    registry.sync(db)
    db.commit()
    q = db.query(ModelRegistryEntry)
    if engine:
        q = q.filter_by(engine=engine)
    return envelope("registry", "model_registry", [registry.as_dict(e) for e in q.order_by(ModelRegistryEntry.engine, ModelRegistryEntry.id).all()],
                    limitations=["'deployed' is set only by runtime verification of the artifact the engine serves; never by a score."])


@router.get("/models/{entry_id}")
def model(entry_id: int, _: A.Principal = Depends(READ), db: Session = Depends(get_db)):
    e = db.get(ModelRegistryEntry, entry_id)
    if e is None:
        raise HTTPException(status_code=404, detail="Model not found")
    runs = db.query(PredictionRecord).filter_by(registry_entry_id=e.id).count()
    return envelope("registry", "model", {**registry.as_dict(e), "recorded_predictions": runs})


class DecisionIn(BaseModel):
    note: str = Field(min_length=10, max_length=2000)


@router.post("/models/{entry_id}/{action}")
def model_decision(entry_id: int, action: Literal["validate", "approve", "retire"], body: DecisionIn, request: Request,
                   p: A.Principal = Depends(A.require("models.manage")), db: Session = Depends(get_db)):
    e = db.get(ModelRegistryEntry, entry_id)
    if e is None:
        raise HTTPException(status_code=404, detail="Model not found")
    frm = e.status
    try:
        {"validate": lambda: registry.validate(e, p.user.id, body.note), "approve": lambda: registry.approve(e, p.user.id, body.note),
         "retire": lambda: registry.retire(e, body.note)}[action]()
    except registry.RegistryError as ex:
        audit(db, p.user, f"model.{action}", "model", e.id, {"reason": str(ex)}, **_ctx(request), outcome="denied")
        db.commit()
        raise HTTPException(status_code=409, detail=str(ex))
    audit(db, p.user, f"model.{action}", "model", e.id, {"from": frm, "to": e.status, "engine": e.engine, "version": e.version}, **_ctx(request))
    db.commit()
    return registry.as_dict(e)


@router.post("/models/sync")
def models_sync(request: Request, p: A.Principal = Depends(A.require("models.manage")), db: Session = Depends(get_db)):
    r = registry.full_sync(db)  # full re-hash of every artifact
    audit(db, p.user, "model.sync", "model", None, r, **_ctx(request))
    db.commit()
    return r


# ---------------------------------------------------------------- prediction monitoring -------------------------------------------
@router.get("/predictions")
def predictions(engine: str | None = None, status: str | None = None, limit: int = Query(100, ge=1, le=1000),
                _: A.Principal = Depends(READ), db: Session = Depends(get_db)):
    q = db.query(PredictionRecord)
    if engine:
        q = q.filter_by(engine=engine)
    if status:
        q = q.filter_by(status=status)
    return envelope("monitoring", "prediction_history", [record_as_dict(r) for r in q.order_by(PredictionRecord.id.desc()).limit(limit).all()])


@router.get("/predictions/{record_id}")
def prediction(record_id: int, _: A.Principal = Depends(READ), db: Session = Depends(get_db)):
    r = db.get(PredictionRecord, record_id)
    if r is None:
        raise HTTPException(status_code=404, detail="Prediction record not found")
    return envelope("monitoring", "prediction_record", record_as_dict(r, include_output=True))


@router.get("/monitoring")
def monitoring(hours: int = Query(168, ge=1, le=24 * 90), _: A.Principal = Depends(READ), db: Session = Depends(get_db)):
    inv = inventory(db)
    stale = [{"source": s["id"], **s["status"]} for s in inv if s["status"].get("freshness") in ("stale", "no_data", "not_configured")]
    return envelope("monitoring", "prediction_monitoring", {**monitoring_summary(db, hours), "source_alerts": stale},
                    uncertainty={"model": "see each run's model version and registry metrics",
                                 "sensor": "see source_alerts (stale / missing / unconfigured inputs)"})


# ---------------------------------------------------------------- geospatial ------------------------------------------------------
@router.get("/geo/layers")
def layers(_: A.Principal = Depends(READ)):
    return envelope("geo", "map_layers", geo.LAYERS, provenance={"nilgiris_region_bbox": settings.region_bbox})


@router.get("/geo/search")
def geo_search(q: str = Query(..., min_length=2, max_length=120), _: A.Principal = Depends(READ)):
    """Place search for the location selector: coordinates, built-in gazetteer, then OpenStreetMap (server-side)."""
    from app.intelligence import geocode
    return envelope("geo", "place_search", geocode.search(q), provenance={"nilgiris_region_bbox": settings.region_bbox,
                    "sources": ["coordinates", "built-in gazetteer", "OpenStreetMap Nominatim (if enabled)"]})


@router.get("/geo/nilgiris-cell")
def nilgiris_cell(lat: float = Query(..., ge=-90, le=90), lon: float = Query(..., ge=-180, le=180), _: A.Principal = Depends(READ)):
    c = geo.nilgiris_cell(lat, lon, settings.bbox_tuple)
    if c is None:
        raise HTTPException(status_code=404, detail=f"Point is outside the modelled region {settings.region_bbox}")
    return envelope("geo", "nilgiris_cell", c)


@router.get("/geo/blackout-cell/{cell_id}")
def blackout_cell(cell_id: str, _: A.Principal = Depends(READ)):
    try:
        return envelope("geo", "blackout_cell", geo.blackout_cell(cell_id))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/geo/blackout-cell-at")
def blackout_cell_at(x_m: float, y_m: float, _: A.Principal = Depends(READ)):
    try:
        return envelope("geo", "blackout_cell", geo.blackout_cell(geo.blackout_cell_at(x_m, y_m)))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ---------------------------------------------------------------- environment time series ---------------------------------------
WEATHER_COLUMNS = {"temperature": ("temperature", "degC"), "relative_humidity": ("humidity", "percent"), "wind_speed": ("wind_speed", "m/s"),
                   "wind_direction": ("wind_direction", "deg_from"), "precipitation": ("precipitation", "mm")}


@router.get("/environment/series")
def environment_series(variable: str = Query(..., max_length=40), source: Literal["weather", "sensor"] = "weather", station_id: str | None = None,
                       days: int = Query(7, ge=1, le=365), p: A.Principal = Depends(READ), db: Session = Depends(get_db)):
    """Stored values only, in time order. Missing values stay null; no interpolation or gap filling."""
    from app.models.weather import WeatherObservation
    since = utcnow() - timedelta(days=days)
    if source == "weather":
        if variable not in WEATHER_COLUMNS:
            raise HTTPException(status_code=400, detail=f"variable must be one of {sorted(WEATHER_COLUMNS)}")
        col, unit = WEATHER_COLUMNS[variable]
        rows = db.query(WeatherObservation).filter(WeatherObservation.timestamp >= since).order_by(WeatherObservation.timestamp).all()
        conv = (lambda v: None if v is None else round(v / 3.6, 2)) if variable == "wind_speed" else (lambda v: v)  # stored km/h -> m/s
        pts = [{"t": iso_z(r.timestamp), "value": conv(getattr(r, col)), "status": "valid" if getattr(r, col) is not None else "missing",
                "location": f"{r.latitude},{r.longitude}"} for r in rows]
        prov = {"source": "open_meteo_current", "nature": "NWP model analysis snapshots"}
    else:
        q = db.query(SensorObservation).filter(SensorObservation.variable == variable, SensorObservation.observed_at >= since)
        if station_id:
            q = q.filter(SensorObservation.station_id == station_id)
        if p.user.role != rbac.SUPER_ADMIN:
            q = q.filter((SensorObservation.organisation_id == p.user.organisation_id) | SensorObservation.organisation_id.is_(None))
        rows = q.order_by(SensorObservation.observed_at).limit(20000).all()
        unit = rows[0].unit if rows else None
        pts = [{"t": iso_z(r.observed_at), "value": r.value, "status": r.status, "station_id": r.station_id, "quality": r.quality} for r in rows]
        prov = {"source": "station/IoT observations", "station_id": station_id}
    latest = pts[-1]["t"] if pts else None
    return envelope("environment", "environment_series", {"variable": variable, "unit": unit, "points": pts}, data_as_of=latest,
                    provenance=prov, limitations=["Gaps are shown as gaps; values are not interpolated."])


# ---------------------------------------------------------------- NASA FIRMS API Monitor ----------------------------------------
@router.get("/firms/health")
def firms_health(_: A.Principal = Depends(READ)):
    """NASA FIRMS API health and configuration status."""
    from app.intelligence.firms_monitor import api_health
    return envelope("monitoring", "firms_api_health", api_health(),
                    freshness="static", provenance={"source": "backend configuration"})


@router.post("/firms/fetch")
def firms_fetch(request: Request, body: FirmsMonitorRequest, p: A.Principal = Depends(READ), db: Session = Depends(get_db)):
    """Fetch live data from NASA FIRMS API with sanitised diagnostics."""
    from app.intelligence.firms_monitor import fetch_live_data
    from datetime import datetime
    
    start_date = None
    if body.start_date:
        try:
            start_date = datetime.strptime(body.start_date, "%Y-%m-%d").date()
        except ValueError:
            raise HTTPException(status_code=400, detail="start_date must be YYYY-MM-DD")
    
    # Validate bbox format if provided
    if body.bbox:
        try:
            geo.parse_bbox(body.bbox)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
    
    result = fetch_live_data(
        source=body.source,
        bbox=body.bbox,
        day_range=body.day_range,
        start_date=start_date,
        use_cache=False,  # Monitor should always fetch fresh data
    )
    
    audit(db, p.user, "firms.api_fetch", "firms", body.source,
          {"ok": result.ok, "detections": result.detections_count, "from_cache": result.from_cache},
          **_ctx(request))
    
    return envelope("monitoring", "firms_api_fetch", result.model_dump(),
                    freshness="live", provenance={"provider": "NASA FIRMS", "endpoint": "area CSV API"},
                    limitations=["Direct NASA FIRMS API call; data is not stored in the database."])
