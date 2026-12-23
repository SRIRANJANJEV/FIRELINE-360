import platform as _platform
import time
from datetime import datetime

import httpx
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.ml.inference_service import get_ml_service
from app.platform import auth as A
from app.services.ingestion_service import last_runs

router = APIRouter(tags=["health"])

_STARTED = time.monotonic()
_STARTED_AT = datetime.utcnow().isoformat() + "Z"


@router.get("/health")
def health(db: Session = Depends(get_db)):
    """Liveness: the API process can serve requests and reach its database. 503 otherwise."""
    from app.version import VERSION
    db_ok = True
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        db_ok = False
    body = {"status": "healthy" if db_ok else "unhealthy", "version": VERSION, "database": db_ok,
            "timestamp": datetime.utcnow().isoformat() + "Z"}
    return body if db_ok else JSONResponse(status_code=503, content=body)


# Checks that would reveal a weakness to anonymous callers are reported only in the authenticated /api/system/status.
PRIVATE_CHECKS = {"file_permissions"}


def readiness_checks() -> dict[str, dict]:
    """Run every readiness check. Each result: status ok|warn|fail, critical flag and a human-readable detail.
    'fail' only on critical checks; non-critical degradations (e.g. ML model missing -> heuristic only) are 'warn'."""
    import shutil
    from pathlib import Path

    from app.core.database import engine
    from app.platform.migrations import LATEST, applied_versions
    checks: dict[str, dict] = {}

    def check(name: str, critical: bool, fn):
        try:
            ok, detail = fn()
        except Exception as e:  # report, never raise
            ok, detail = False, f"{type(e).__name__}"
        checks[name] = {"status": "ok" if ok else ("fail" if critical else "warn"), "critical": critical, "detail": detail}

    def db_write():
        with engine.connect() as c:
            c.exec_driver_sql("BEGIN IMMEDIATE" if engine.url.get_backend_name() == "sqlite" else "SELECT 1")
            c.exec_driver_sql("ROLLBACK" if engine.url.get_backend_name() == "sqlite" else "SELECT 1")
        return True, "read/write transaction possible"

    def schema():
        done = applied_versions(engine)
        return LATEST in done, f"schema v{max(done) if done else 0}, expected v{LATEST}"

    def disk():
        path = settings.resolved_database_url.replace("sqlite:///", "") if settings.resolved_database_url.startswith("sqlite") else "."
        free = shutil.disk_usage(Path(path).resolve().parent).free / 2 ** 20
        return free > 500, f"{free:.0f} MiB free"

    def ml():
        st = get_ml_service().get_model_status()
        return bool(st.get("model_loaded")), "model loaded" if st.get("model_loaded") else "ML model unavailable; heuristic indicator only"

    def blackout():
        from app.competition.blackout import data as D
        return D.raw_present() and (D.OUTPUT_DIR / "evaluation.json").exists(), "competition data and outputs present"

    check("database", True, db_write)
    check("schema", True, schema)
    check("disk", True, disk)
    check("nilgiris_model", False, ml)
    check("blackout_outputs", False, blackout)
    check("firms_key", False, lambda: (settings.firms_configured, "configured" if settings.firms_configured else "not configured"))

    def file_perms():
        from app.core.filesecurity import check as fcheck
        r = fcheck()
        broad = sorted({b["principal"] for i in r["items"] for b in i.get("broad_access", [])})
        return r["ok"], "database, backups and .env restricted to the service account" if r["ok"] else \
            f"broad access to database/backups/.env: {', '.join(broad)}; see System status for remediation"
    check("file_permissions", False, file_perms)
    return checks


@router.get("/health/ready")
def ready():
    """Readiness for load balancers and orchestrators: 200 when every critical check passes, 503 otherwise.
    Public, so it returns only check names and states; details (disk space, configuration) are in the authenticated
    /api/system/status."""
    from app.version import VERSION
    checks = {k: v for k, v in readiness_checks().items() if k not in PRIVATE_CHECKS}
    ready_ = all(c["status"] != "fail" for c in checks.values())
    body = {"ready": ready_, "version": VERSION, "timestamp": datetime.utcnow().isoformat() + "Z",
            "checks": {k: {"status": v["status"], "critical": v["critical"]} for k, v in checks.items()}}
    return body if ready_ else JSONResponse(status_code=503, content=body)


def _backup_summary(admin: bool) -> dict:
    """Backup status for operators. File names and the directory are shown to platform administrators only."""
    from app.platform.maintenance import backup_status
    try:
        st = backup_status()
    except Exception as e:  # never break the status page
        return {"ok": False, "error": type(e).__name__}
    latest = st["latest_verified"]
    out = {"ok": st["ok"], "max_age_hours": st["max_age_hours"], "files": st["files"], "verified": st["verified"],
           "latest_verified": None if not latest else {k: latest[k] for k in ("created_at", "age_hours", "schema_version", "label")}, "note": st["note"]}
    if admin:
        out["backup_dir"] = st["backup_dir"]
        if latest:
            out["latest_verified"]["file"] = latest["file"]
    return out


@router.get("/system/status")
def system_status(p: A.Principal = Depends(A.require("engine.read")), db: Session = Depends(get_db)):
    """Operational status for signed-in users: readiness details, versions, schema, uptime and the last ingestion of
    each live feed. Security configuration is included only for platform administrators. Never returns secrets."""
    from app.core.database import engine
    from app.platform.migrations import LATEST, applied_versions
    from app.version import RELEASE_CHANNEL, VERSION
    checks = readiness_checks()
    done = applied_versions(engine)
    body = {
        "ready": all(c["status"] != "fail" for c in checks.values()),
        "version": VERSION,
        "release_channel": RELEASE_CHANNEL,
        "started_at": _STARTED_AT,
        "uptime_seconds": round(time.monotonic() - _STARTED),
        "runtime": {"python": _platform.python_version(), "os": _platform.system(), "database_backend": engine.url.get_backend_name(), "workers": 1},
        "schema": {"applied": max(done) if done else 0, "latest": LATEST},
        "checks": checks,
        "ingestion": last_runs(db),
        "backups": _backup_summary(p.has("platform.admin")),
        "timestamp": datetime.utcnow().isoformat() + "Z",
    }
    if p.has("platform.admin"):
        body["security"] = {
            "api_docs_exposed": settings.expose_api_docs,
            "hsts_enabled": settings.hsts_enabled,
            "auth_cookie_secure": settings.auth_cookie_secure,
            "self_registration": settings.auth_self_registration,
            "engine_reads_public": settings.auth_engine_reads_public,
            "rate_limit_per_minute": settings.rate_limit_per_minute,
            "password_hash_cost_n": settings.auth_scrypt_n,
            "log_format": settings.log_format,
            "allowed_origins": [o.strip() for o in settings.allowed_origins.split(",") if o.strip()] if isinstance(settings.allowed_origins, str) else settings.allowed_origins,
            "backup_signing": bool(settings.backup_signing_key),
            "file_permissions": __import__("app.core.filesecurity", fromlist=["check"]).check(),
        }
    return body


@router.get("/system/health-dashboard")
def health_dashboard(refresh: bool = False, _: A.Principal = Depends(A.require("engine.read")), db: Session = Depends(get_db)):
    """System Health dashboard: every component checked for real (HEALTHY / DEGRADED / UNAVAILABLE / UNKNOWN).
    External probes are cached; refresh=true re-probes at most every 30 s. Never returns secrets."""
    from app.operations.system_health import dashboard
    return dashboard(db, force=refresh)


@router.get("/status/sources")
async def source_status(_: A.Principal = Depends(A.current_principal), db: Session = Depends(get_db)):
    """Configuration and last-known state of every data source (signed-in users). Never returns secret values."""
    ollama = {"base_url": settings.ollama_base_url, "model": settings.ollama_model_name, "reachable": False, "model_installed": False}
    try:
        async with httpx.AsyncClient(timeout=3) as client:
            r = await client.get(f"{settings.ollama_base_url}/api/tags")
        if r.status_code == 200:
            ollama["reachable"] = True
            names = [m.get("name") for m in r.json().get("models", [])]
            ollama["model_installed"] = settings.ollama_model_name in names
    except (httpx.HTTPError, ValueError):
        pass
    return {
        "firms": {"configured": settings.firms_configured, "live_sources": settings.firms_live_sources.split(","), **last_runs(db)["firms"]},
        "weather": {"provider": "Open-Meteo", **last_runs(db)["weather"]},
        "ollama": ollama,
        "cloud_fallback": {"enabled": settings.ai_fallback_usable, "provider": settings.ai_fallback_provider},
        "ml": get_ml_service().get_model_status(),
    }
