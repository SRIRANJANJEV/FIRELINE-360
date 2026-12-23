"""Measure API latency, ingestion, alert generation, BLACKOUT simulation time and memory on a COPY of the database.

Usage (from backend/):  venv\\Scripts\\python.exe tools/perf_measure.py
The live database is only read (online backup API); all writes go to a temporary copy that is deleted afterwards.
"""
import json
import os
import secrets
import sqlite3
import statistics
import sys
import tempfile
import time
import tracemalloc
from contextlib import closing
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
tmp = Path(tempfile.mkdtemp(prefix="fireline_perf_"))
copy = tmp / "perf.db"
with closing(sqlite3.connect(BACKEND / "data" / "fireline_360.db")) as s, closing(sqlite3.connect(copy)) as d:
    s.backup(d)
os.environ.update({"DATABASE_URL": f"sqlite:///{copy.as_posix()}", "RATE_LIMIT_ENABLED": "false", "LOG_LEVEL": "WARNING",
                   "OLLAMA_BASE_URL": "http://127.0.0.1:9"})
sys.path.insert(0, str(BACKEND))
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

out: dict = {"database_copy_rows": {}, "endpoints_ms": {}}
with closing(sqlite3.connect(copy)) as c:
    for t in ("fire_events", "weather_observations", "audit_log"):
        out["database_copy_rows"][t] = c.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
with TestClient(app) as client:
    from app.core.database import SessionLocal
    from app.platform.models import User
    from app.platform.security import hash_password
    from app.platform.services import default_org
    pw = "Perf-" + secrets.token_urlsafe(12) + "9!"
    with SessionLocal() as db:
        t0 = time.perf_counter()
        ph = hash_password(pw)
        out["password_hash_ms_at_production_cost"] = round((time.perf_counter() - t0) * 1000, 1)
        db.add(User(organisation_id=default_org(db).id, email="perf@measure.test", display_name="perf", role="super_admin", status="active",
                    is_active=1, password_hash=ph))
        db.commit()
    t0 = time.perf_counter()
    tok = client.post("/api/auth/login", json={"email": "perf@measure.test", "password": pw}).json()["access_token"]
    out["login_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    H = {"Authorization": f"Bearer {tok}"}
    eps = ["/api/health", "/api/health/ready", "/api/incidents", "/api/intel/observations/thermal?hours=72",
           "/api/intel/observations/thermal?hours=8760&limit=10000", "/api/fires?limit=1000", "/api/intel/observations/history",
           "/api/intel/sources", "/api/intel/models", "/api/alerts", "/api/blackout/status", "/api/blackout/BLIND01/42",
           "/api/reports/generate/historical", "/api/intel/environment"]
    for ep in eps:
        times, size, code = [], 0, None
        for i in range(12):
            t0 = time.perf_counter()
            r = client.get(ep, headers=H)
            times.append((time.perf_counter() - t0) * 1000)
            size, code = len(r.content), r.status_code
        times = times[2:]  # drop warm-up
        out["endpoints_ms"][ep] = {"status": code, "p50": round(statistics.median(times), 1), "p95": round(sorted(times)[int(0.95 * (len(times) - 1))], 1),
                                   "bytes": size}
    recs = [{"station_id": f"S{i % 50}", "variable": "temperature", "value": 20 + (i % 7), "unit": "C",
             "observed_at": f"2026-12-{1 + i // 1000:02d}T{(i // 50) % 24:02d}:{i % 60:02d}:00Z", "latitude": 11.4, "longitude": 76.7} for i in range(5000)]
    t0 = time.perf_counter()
    r = client.post("/api/intel/observations/sensors", headers=H, json={"source_id": "station_perf", "records": recs})
    out["ingest_5000_sensor_records"] = {"ms": round((time.perf_counter() - t0) * 1000, 1), "result": {k: r.json()[k] for k in ("stored", "duplicates", "rejected")}}
    t0 = time.perf_counter()
    client.post("/api/alerts/refresh", headers=H)
    out["alerts_refresh_ms"] = round((time.perf_counter() - t0) * 1000, 1)

import joblib  # noqa: E402

from app.competition.blackout import data as D  # noqa: E402
from app.competition.blackout.pipeline_v2 import ensemble_probs  # noqa: E402
tmodel = joblib.load(D.ARTIFACT_DIR / "transition_model.joblib")
ter = D.load_terrain()[0]
tracemalloc.start()
t0 = time.perf_counter()
ensemble_probs("BLIND01", 42, tmodel, ter)
out["blackout_v2_ensemble_one_checkpoint"] = {"seconds": round(time.perf_counter() - t0, 2),
                                              "python_peak_mib": round(tracemalloc.get_traced_memory()[1] / 2 ** 20, 1), "runs": 400, "cutoff": 42}
tracemalloc.stop()
try:
    import psutil  # optional
    out["process_rss_mib"] = round(psutil.Process().memory_info().rss / 2 ** 20, 1)
except ImportError:
    out["process_rss_mib"] = "psutil not installed"
print(json.dumps(out, indent=1))
import shutil  # noqa: E402
from app.core.database import engine  # noqa: E402
engine.dispose()
shutil.rmtree(tmp, ignore_errors=True)
