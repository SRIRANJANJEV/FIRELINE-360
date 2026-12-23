"""System Health dashboard: is the platform, and is each integration, actually working?

Rules
- A component is HEALTHY only when a real check succeeded: a query ran, a probe got a valid answer, a model produced
  output. A configuration value alone never makes anything HEALTHY.
- DEGRADED: working with a problem (slow, stale, partial, warning). UNAVAILABLE: the check failed. UNKNOWN: nothing
  could be checked (e.g. never run, not configured).
- Live probes to external services are cached (PROBE_TTL_S) so the page cannot hammer providers or spend FIRMS quota.
- No secret is ever returned: the FIRMS key is sent only to NASA and errors are reported by type, never by text that
  could contain the request URL.
- History is a small in-memory ring buffer (statuses only), lost on restart by design.
"""
from __future__ import annotations

import os
import threading
import time
from collections import deque
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable

import httpx
from sqlalchemy import func, text
from sqlalchemy.orm import Session

from app.core.config import settings

HEALTHY, DEGRADED, UNAVAILABLE, UNKNOWN = "HEALTHY", "DEGRADED", "UNAVAILABLE", "UNKNOWN"
PROBE_TTL_S = 300.0
MIN_REFRESH_S = 30.0
QUICK_CHECK_TTL_S = 1800.0
FIRMS_STATUS_URL = "https://firms.modaps.eosdis.nasa.gov/mapserver/mapkey_status/"

_lock = threading.Lock()
_probe_cache: dict[str, tuple[float, dict]] = {}
_history: deque = deque(maxlen=96)
_last_history_at = 0.0


def _now() -> str:
    return datetime.utcnow().isoformat() + "Z"


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() + "Z" if dt else None


def _cached(name: str, ttl: float, fn: Callable[[], dict], force: bool) -> dict:
    with _lock:
        hit = _probe_cache.get(name)
        if hit and (time.time() - hit[0] < (MIN_REFRESH_S if force else ttl)):
            return {**hit[1], "cached": True, "probe_age_s": round(time.time() - hit[0])}
    res = fn()
    res["probed_at"] = _now()
    with _lock:
        _probe_cache[name] = (time.time(), res)
    return {**res, "cached": False, "probe_age_s": 0}


def _timed_get(url: str, params: dict | None = None, timeout: float = 8.0) -> tuple[httpx.Response | None, float, str | None]:
    t0 = time.perf_counter()
    try:
        r = httpx.get(url, params=params, timeout=httpx.Timeout(timeout, connect=4.0))
        return r, round((time.perf_counter() - t0) * 1000, 1), None
    except httpx.HTTPError as e:
        return None, round((time.perf_counter() - t0) * 1000, 1), type(e).__name__


# ------------------------------------------------------------------------------------------------ probes (external)
def probe_firms() -> dict:
    """Asks NASA for this MAP_KEY's transaction status: proves reachability and that the key is accepted, without
    downloading detections or spending area-API transactions."""
    key = settings.nasa_firms_map_key
    if not key:
        return {"ok": False, "status_code": None, "duration_ms": None, "error": "NASA_FIRMS_MAP_KEY is not configured"}
    r, ms, err = _timed_get(FIRMS_STATUS_URL, {"MAP_KEY": key})
    if r is None:
        return {"ok": False, "status_code": None, "duration_ms": ms, "error": f"NASA FIRMS unreachable ({err})"}
    out: dict[str, Any] = {"status_code": r.status_code, "duration_ms": ms}
    try:
        body = r.json()
    except ValueError:
        body = None
    if r.status_code == 200 and isinstance(body, dict) and "transaction_limit" in body:
        out.update(ok=True, error=None, quota={"limit": body.get("transaction_limit"), "used": body.get("current_transactions"),
                                               "interval": body.get("transaction_interval")})
    else:
        reason = "key rejected" if r.status_code in (400, 401, 403) or (isinstance(body, dict) and "invalid" in str(body).lower()) else "unexpected answer"
        out.update(ok=False, error=f"NASA FIRMS status check: {reason} (HTTP {r.status_code})")
    return out


def probe_open_meteo() -> dict:
    west, south, east, north = settings.bbox_tuple
    r, ms, err = _timed_get("https://api.open-meteo.com/v1/forecast",
                            {"latitude": round((south + north) / 2, 3), "longitude": round((west + east) / 2, 3), "current": "temperature_2m", "timezone": "UTC"})
    if r is None:
        return {"ok": False, "status_code": None, "duration_ms": ms, "error": f"Open-Meteo unreachable ({err})"}
    try:
        cur = r.json().get("current", {})
    except ValueError:
        cur = {}
    ok = r.status_code == 200 and cur.get("temperature_2m") is not None
    return {"ok": ok, "status_code": r.status_code, "duration_ms": ms, "error": None if ok else f"Open-Meteo returned HTTP {r.status_code} without data",
            "sample": {"time_utc": cur.get("time"), "temperature_c": cur.get("temperature_2m")} if ok else None}


def probe_ollama() -> dict:
    r, ms, err = _timed_get(f"{settings.ollama_base_url.rstrip('/')}/api/tags", timeout=4.0)
    if r is None:
        return {"ok": False, "status_code": None, "duration_ms": ms, "error": f"Ollama not reachable at {settings.ollama_base_url} ({err})", "models": []}
    try:
        names = [m.get("name") for m in r.json().get("models", [])]
    except ValueError:
        names = []
    # Get selected model from discovery service
    from app.services.ollama_discovery_service import get_discovery_service
    discovery = get_discovery_service()
    wanted = discovery._selected_model or settings.ollama_model_name
    installed = wanted in names or f"{wanted}:latest" in names if wanted else False
    return {"ok": r.status_code == 200, "status_code": r.status_code, "duration_ms": ms, "models_installed": len(names),
            "model_installed": installed, "selected_model": wanted, "error": None if r.status_code == 200 else f"Ollama returned HTTP {r.status_code}"}


# ------------------------------------------------------------------------------------------------ local components
def _db_component(db: Session) -> dict:
    from app.core.database import engine
    from app.platform.migrations import LATEST, applied_versions
    t0 = time.perf_counter()
    try:
        db.execute(text("SELECT 1"))
        ms = round((time.perf_counter() - t0) * 1000, 1)
    except Exception as e:
        return {"status": UNAVAILABLE, "detail": f"query failed ({type(e).__name__})"}
    done = applied_versions(engine)
    info: dict[str, Any] = {"backend": engine.url.get_backend_name(), "query_ms": ms, "schema_version": max(done) if done else 0, "schema_expected": LATEST}
    problems = []
    if info["schema_version"] != LATEST:
        problems.append(f"schema v{info['schema_version']}, expected v{LATEST}")
    if engine.url.get_backend_name() == "sqlite":
        path = Path(engine.url.database or "")
        try:
            info["size_bytes"] = path.stat().st_size
            wal = Path(str(path) + "-wal")
            info["wal_bytes"] = wal.stat().st_size if wal.exists() else 0
        except OSError:
            pass
        info["journal_mode"] = db.execute(text("PRAGMA journal_mode")).scalar()

        def quick_check() -> dict:
            # Read-only consistency check (never repairs anything); cached because it reads the whole file.
            t = time.perf_counter()
            res = db.execute(text("PRAGMA quick_check")).scalar()
            return {"result": res, "duration_ms": round((time.perf_counter() - t) * 1000, 1)}
        qc = _cached("sqlite_quick_check", QUICK_CHECK_TTL_S, quick_check, False)
        info["integrity"] = {"check": "PRAGMA quick_check (read-only)", "result": qc["result"], "checked_at": qc.get("probed_at"), "duration_ms": qc["duration_ms"]}
        if qc["result"] != "ok":
            return {"status": UNAVAILABLE, "detail": f"integrity check reported: {qc['result']}", **info}
    st = DEGRADED if problems else HEALTHY
    return {"status": st, "detail": "; ".join(problems) or f"queries answer in {ms} ms; schema v{info['schema_version']}", **info}


def _auth_component(db: Session) -> dict:
    from app.platform.models import AuthSession, User
    now = datetime.utcnow()
    try:
        users = db.query(func.count(User.id)).scalar()
        active = db.query(func.count(AuthSession.id)).filter(AuthSession.revoked_at.is_(None), AuthSession.refresh_expires_at > now).scalar()
    except Exception as e:
        return {"status": UNAVAILABLE, "detail": f"identity tables unreadable ({type(e).__name__})"}
    return {"status": HEALTHY, "detail": "this request was authenticated with a server-side session; identity tables readable",
            "users": users, "active_sessions": active}


def _ml_component(db: Session) -> dict:
    from app.intelligence.ml_performance import performance
    try:
        h = performance(db)["health"]
    except Exception as e:
        return {"status": UNAVAILABLE, "detail": f"model status unavailable ({type(e).__name__})"}
    chk = h["inference_check"]
    if not h["model_loaded"]:
        return {"status": UNAVAILABLE, "detail": h.get("load_error") or "model not loaded; heuristic indicator only", **h}
    if not chk.get("ok"):
        return {"status": UNAVAILABLE, "detail": chk.get("detail"), **h}
    st = HEALTHY if h["feature_schema_compatible"] and h["acceptance_gate_passed"] else DEGRADED
    return {"status": st, "detail": f"model loaded and produced output in {chk.get('duration_ms')} ms", **h}


def _blackout_component() -> dict:
    import json
    try:
        from app.competition.blackout import data as D
        raw = D.raw_present()
        ev_path = D.OUTPUT_DIR / "evaluation.json"
        ev = json.loads(ev_path.read_text()) if ev_path.exists() else None
    except Exception as e:
        return {"status": UNAVAILABLE, "detail": f"engine data unreadable ({type(e).__name__})"}
    if not raw:
        return {"status": UNAVAILABLE, "detail": "competition input data missing"}
    if ev is None:
        return {"status": DEGRADED, "detail": "inputs present but no stored evaluation outputs"}
    return {"status": HEALTHY, "detail": "competition inputs readable and stored evaluation outputs parse", "evaluation_file_utc":
            datetime.utcfromtimestamp(ev_path.stat().st_mtime).isoformat() + "Z"}


def _feed(db: Session, dataset: str) -> dict:
    from app.models.weather import IngestionRun
    q = db.query(IngestionRun).filter(IngestionRun.dataset == dataset)
    last = q.order_by(IngestionRun.started_at.desc()).first()
    last_ok = q.filter(IngestionRun.ok == 1).order_by(IngestionRun.started_at.desc()).first()
    last_fail = db.query(IngestionRun).filter(IngestionRun.dataset == dataset, IngestionRun.ok == 0).order_by(IngestionRun.started_at.desc()).first()
    since = datetime.utcnow() - timedelta(hours=24)
    fails_24h = db.query(func.count(IngestionRun.id)).filter(IngestionRun.dataset == dataset, IngestionRun.ok == 0, IngestionRun.started_at >= since).scalar()
    runs_24h = db.query(func.count(IngestionRun.id)).filter(IngestionRun.dataset == dataset, IngestionRun.started_at >= since).scalar()
    return {"last_run_utc": _iso(last.started_at) if last else None, "last_run_ok": bool(last.ok) if last else None,
            "last_success_utc": _iso(last_ok.started_at) if last_ok else None,
            "last_success": None if not last_ok else {"source": last_ok.source, "fetched": last_ok.fetched, "inserted": last_ok.inserted, "duplicates": last_ok.duplicates},
            "last_failure_utc": _iso(last_fail.started_at) if last_fail else None, "last_error": last_fail.error if last_fail else None,
            "runs_24h": runs_24h, "failures_24h": fails_24h}


def _age_min(iso: str | None) -> float | None:
    if not iso:
        return None
    return round((datetime.utcnow() - datetime.fromisoformat(iso.rstrip("Z"))).total_seconds() / 60, 1)


def _external_status(probe: dict, feed_age_min: float | None, stale_after_min: float | None) -> tuple[str, str]:
    if not probe.get("ok"):
        return UNAVAILABLE, probe.get("error") or "probe failed"
    slow = (probe.get("duration_ms") or 0) > 5000
    stale = stale_after_min is not None and (feed_age_min is None or feed_age_min > stale_after_min)
    if stale:
        return DEGRADED, "provider answers, but stored data is " + ("missing" if feed_age_min is None else f"{feed_age_min / 60:.1f} h old")
    if slow:
        return DEGRADED, f"provider answers slowly ({probe['duration_ms']} ms)"
    return HEALTHY, f"provider answered in {probe.get('duration_ms')} ms"


def _firms_component(db: Session, force: bool) -> dict:
    from app.models.fire_event import FireEvent
    probe = _cached("firms", PROBE_TTL_S, probe_firms, force)
    feed = _feed(db, "firms")
    latest = db.query(func.max(FireEvent.detection_time)).scalar()
    latest_ingest = db.query(func.max(FireEvent.ingested_at)).scalar()
    by_source = [{"source": s, "detections": n, "latest_acquisition_utc": _iso(t)} for s, n, t in
                 db.query(FireEvent.source, func.count(FireEvent.id), func.max(FireEvent.detection_time)).group_by(FireEvent.source).all()]
    recent = [{"acquired_utc": _iso(r.detection_time), "latitude": r.latitude, "longitude": r.longitude, "source": r.source, "satellite": r.satellite,
               "instrument": r.instrument, "confidence": r.confidence_level, "frp_mw": r.frp, "daynight": r.daynight}
              for r in db.query(FireEvent).order_by(FireEvent.detection_time.desc()).limit(10)]
    age = _age_min(feed["last_success_utc"])
    status, detail = _external_status(probe, age, 24 * 60)
    if not settings.firms_configured:
        status, detail = UNKNOWN, "NASA_FIRMS_MAP_KEY not configured: nothing to check"
    return {"status": status, "detail": detail, "probe": {k: v for k, v in probe.items() if k != "error"} | {"error": probe.get("error")},
            "configured_sources": [s.strip() for s in settings.firms_live_sources.split(",") if s.strip()],
            "feed": feed, "feed_age_minutes": age, "latest_acquisition_utc": _iso(latest), "latest_ingested_utc": _iso(latest_ingest),
            "observations_by_source": by_source, "recent_observations": recent,
            "note": "Detections are unverified satellite thermal anomalies. The probe checks the key's transaction status only."}


def _weather_component(db: Session, force: bool) -> dict:
    probe = _cached("open_meteo", PROBE_TTL_S, probe_open_meteo, force)
    feed = _feed(db, "weather")
    age = _age_min(feed["last_success_utc"])
    status, detail = _external_status(probe, age, 6 * 60)
    return {"status": status, "detail": detail, "probe": probe, "feed": feed, "feed_age_minutes": age}


def _ollama_component(force: bool) -> dict:
    from app.services.ai_assistant_service import ollama_stats
    from app.services.ollama_discovery_service import get_discovery_service
    probe = _cached("ollama", 60.0, probe_ollama, force)
    stats = ollama_stats()
    discovery = get_discovery_service()
    selected = discovery._selected_model or settings.ollama_model_name
    if not probe.get("ok"):
        st, detail = UNAVAILABLE, probe.get("error") or "not reachable"
    elif not probe.get("model_installed"):
        st, detail = DEGRADED, f"server answers but model '{selected}' is not installed"
    elif stats.get("last_failure_utc") and (not stats.get("last_success_utc") or stats["last_failure_utc"] > stats["last_success_utc"]):
        st, detail = DEGRADED, f"server and model present; last inference failed ({stats.get('last_failure_reason')})"
    else:
        st, detail = HEALTHY, f"server answered in {probe.get('duration_ms')} ms; model installed"
    return {"status": st, "detail": detail, "base_url_is_local": settings.ollama_base_url.startswith(("http://localhost", "http://127.0.0.1")),
            "model": selected, "selected_model": selected, "selection_reason": discovery._selection_reason,
            "models_installed": probe.get("models_installed", 0), "probe": probe, "inference": stats,
            "note": "No cloud model is used unless an operator configures one; the assistant answers with platform data only when Ollama is down."}


def _backup_component() -> dict:
    from app.platform.maintenance import backup_status
    try:
        b = backup_status()
    except Exception as e:
        return {"status": UNKNOWN, "detail": f"backup status unreadable ({type(e).__name__})"}
    lv = b["latest_verified"]
    if b["ok"]:
        st, detail = HEALTHY, f"verified backup {lv['age_hours']} h old"
    elif lv:
        st, detail = DEGRADED, f"latest verified backup is {lv['age_hours']} h old (limit {b['max_age_hours']} h)"
    elif b["files"]:
        st, detail = DEGRADED, f"{b['files']} backup file(s), none verified"
    else:
        st, detail = UNAVAILABLE, "no backups found"
    return {"status": st, "detail": detail, "files": b["files"], "verified": b["verified"],
            "latest_verified": None if not lv else {k: lv[k] for k in ("created_at", "age_hours", "schema_version", "label")}, "max_age_hours": b["max_age_hours"]}


def _tasks(db: Session, firms: dict, weather: dict, backup: dict) -> list[dict]:
    """Scheduled work runs outside the API process (Windows Task Scheduler / systemd timers), so the next run time is
    not known here; status is derived from the recorded runs."""
    def row(name, feed, expect_h):
        last = feed.get("last_run_utc")
        age = _age_min(last)
        if last is None:
            st = UNKNOWN
        elif not feed.get("last_run_ok"):
            st = UNAVAILABLE if feed.get("failures_24h", 0) >= 3 else DEGRADED
        elif age is not None and age > expect_h * 60:
            st = DEGRADED
        else:
            st = HEALTHY
        return {"task": name, "status": st, "last_execution_utc": last, "last_success_utc": feed.get("last_success_utc"),
                "failures_24h": feed.get("failures_24h"), "runs_24h": feed.get("runs_24h"), "expected_every_hours": expect_h,
                "next_scheduled_utc": None, "scheduler": "external (Task Scheduler / systemd timer)"}
    tasks = [row("NASA FIRMS ingestion", firms["feed"], 6), row("Open-Meteo ingestion", weather["feed"], 3)]
    lv = backup.get("latest_verified")
    tasks.append({"task": "Verified database backup", "status": backup["status"], "last_execution_utc": lv and lv["created_at"],
                  "last_success_utc": lv and lv["created_at"], "failures_24h": None, "runs_24h": None, "expected_every_hours": 24,
                  "next_scheduled_utc": None, "scheduler": "external (register_backup_task.ps1 / fireline-backup.timer)"})
    return tasks


def dashboard(db: Session, force: bool = False) -> dict:
    global _last_history_at
    from app.version import VERSION
    started = time.perf_counter()
    # Run the three external probes concurrently (each is cached; the components below read the cache).
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(lambda a: _cached(*a, force), [("firms", PROBE_TTL_S, probe_firms), ("open_meteo", PROBE_TTL_S, probe_open_meteo),
                                                       ("ollama", 60.0, probe_ollama)]))
    db_c = _db_component(db)
    comps = {
        "application": {"status": HEALTHY, "detail": f"API answered this request (version {VERSION}, pid {os.getpid()})", "version": VERSION},
        "database": db_c,
        "authentication": _auth_component(db),
        "ml_inference": _ml_component(db),
        "blackout": _blackout_component(),
        "nasa_firms": _firms_component(db, force),
        "open_meteo": _weather_component(db, force),
        "ollama": _ollama_component(force),
        "backups": _backup_component(),
    }
    order = {UNAVAILABLE: 3, DEGRADED: 2, UNKNOWN: 1, HEALTHY: 0}
    core = ("application", "database", "authentication")
    if any(comps[c]["status"] == UNAVAILABLE for c in core):
        overall = UNAVAILABLE
    elif any(order[c["status"]] >= 1 for c in comps.values()):
        overall = DEGRADED
    else:
        overall = HEALTHY
    snap = {"at": _now(), "overall": overall, "components": {k: v["status"] for k, v in comps.items()}}
    with _lock:
        if time.time() - _last_history_at >= 60:  # at most one history point per minute
            _history.append(snap)
            _last_history_at = time.time()
        history = list(_history)
    return {"overall": overall, "generated_at_utc": _now(), "duration_ms": round((time.perf_counter() - started) * 1000, 1),
            "components": comps, "tasks": _tasks(db, comps["nasa_firms"], comps["open_meteo"], comps["backups"]),
            "history": history, "history_note": "In-memory, last 96 checks at most one per minute; cleared on restart.",
            "rules": {"HEALTHY": "a real check succeeded", "DEGRADED": "working with a problem (slow, stale, partial)",
                      "UNAVAILABLE": "the check failed", "UNKNOWN": "nothing could be checked"},
            "probe_ttl_seconds": PROBE_TTL_S}
