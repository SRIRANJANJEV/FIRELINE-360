"""Versioned, additive, idempotent schema migrations (no external tool yet; see docs/architecture/DATABASE_MIGRATIONS.md).

Rules:
- A migration only ADDS tables/columns/rows; it never drops or rewrites existing data.
- Applied versions are recorded in schema_migrations; each runs once.
- Before applying any pending migration to an existing SQLite file, a consistent copy is written to
  <db dir>/backups/ with the SQLite online-backup API.
"""
from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable
from pathlib import Path

from sqlalchemy import inspect
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.platform.timeutil import utcnow

logger = logging.getLogger("fireline.migrations")
PLATFORM_TABLES = ["organisations", "users", "incidents", "incident_events", "audit_log", "prediction_records", "ollama_config"]
DEFAULT_ORG_SLUG = "local"


def _create_platform_tables(engine: Engine, _: Session) -> None:
    from app.core.database import Base
    from app.platform import models  # noqa: F401

    # Create ollama_config separately as it was added later
    tables_to_create = [Base.metadata.tables[t] for t in PLATFORM_TABLES if t != "ollama_config"]
    Base.metadata.create_all(bind=engine, tables=tables_to_create)


def _seed_default_org(_: Engine, db: Session) -> None:
    from app.platform.models import Organisation

    if not db.query(Organisation).filter_by(slug=DEFAULT_ORG_SLUG).first():
        db.add(Organisation(slug=DEFAULT_ORG_SLUG, name="Local development organisation", kind="other"))


V4_TABLES = ["organisations", "users", "incidents", "incident_events", "audit_log"]
V4_NEW_TABLES = ["auth_sessions", "auth_tokens", "incident_evidence"]
STATUS_MAP_V3_TO_V4 = {"verifying": "under_investigation", "active": "active_response", "contained": "monitoring", "closed": "resolved"}
ROLE_MAP_V3_TO_V4 = {"viewer": "observer", "admin": "org_admin", "commander": "org_admin"}


def _ddl_default(col) -> str:
    d = col.default.arg if col.default is not None and not callable(col.default.arg) else None
    if d is None:
        return ""
    return f" DEFAULT {d}" if isinstance(d, (int, float)) else f" DEFAULT '{d}'"


def _identity_access_incidents(engine: Engine, db: Session) -> None:
    """Identity, sessions, incident lifecycle v2, evidence, tamper-evident audit (additive + documented value mapping)."""
    from app.core.database import Base
    from app.platform import models  # noqa: F401
    from app.platform.services import audit_entry_hash

    insp = inspect(engine)
    with engine.begin() as c:
        for t in V4_TABLES:
            have = {col["name"] for col in insp.get_columns(t)}
            for col in Base.metadata.tables[t].columns:
                if col.name not in have:
                    c.exec_driver_sql(f"ALTER TABLE {t} ADD COLUMN {col.name} {col.type.compile(engine.dialect)}{_ddl_default(col)}")
    Base.metadata.create_all(bind=engine, tables=[Base.metadata.tables[t] for t in V4_NEW_TABLES])
    with engine.begin() as c:
        for old, new in STATUS_MAP_V3_TO_V4.items():
            c.exec_driver_sql("UPDATE incidents SET status = ? WHERE status = ?", (new, old))
        for old, new in ROLE_MAP_V3_TO_V4.items():
            c.exec_driver_sql("UPDATE users SET role = ? WHERE role = ?", (new, old))
        c.exec_driver_sql("UPDATE users SET email = lower(email)")
        c.exec_driver_sql("UPDATE users SET status = CASE WHEN password_hash IS NULL THEN 'pending' WHEN is_active = 1 THEN 'active' ELSE 'deactivated' END")
        c.exec_driver_sql("UPDATE organisations SET status = 'active' WHERE status IS NULL")
        for (iid, created) in c.exec_driver_sql("SELECT id, created_at FROM incidents WHERE public_id IS NULL").fetchall():
            year = str(created)[:4] if created else "0000"
            c.exec_driver_sql("UPDATE incidents SET public_id = ? WHERE id = ?", (f"INC-{year}-{iid:06d}", iid))
        prev = None  # seal pre-existing audit rows into the hash chain BEFORE the append-only triggers exist
        for row in c.exec_driver_sql("SELECT id, at, actor, action, entity, entity_id, detail, organisation_id, outcome "
                                     "FROM audit_log ORDER BY id").fetchall():
            h = audit_entry_hash(prev, *row[1:])
            c.exec_driver_sql("UPDATE audit_log SET prev_hash = ?, entry_hash = ? WHERE id = ?", (prev, h, row[0]))
            prev = h
        if engine.url.get_backend_name() == "sqlite":
            c.exec_driver_sql("CREATE TRIGGER IF NOT EXISTS audit_log_no_update BEFORE UPDATE ON audit_log "
                              "BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END")
            c.exec_driver_sql("CREATE TRIGGER IF NOT EXISTS audit_log_no_delete BEFORE DELETE ON audit_log "
                              "BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END")


def _intelligence(engine: Engine, db: Session) -> None:
    """Sensor observations, model registry, prediction-monitoring columns (additive)."""
    from app.core.database import Base
    from app.intelligence import models as intel_models  # noqa: F401
    from app.platform import models  # noqa: F401

    insp = inspect(engine)
    with engine.begin() as c:
        have = {col["name"] for col in insp.get_columns("prediction_records")}
        for col in Base.metadata.tables["prediction_records"].columns:
            if col.name not in have:
                c.exec_driver_sql(f"ALTER TABLE prediction_records ADD COLUMN {col.name} {col.type.compile(engine.dialect)}{_ddl_default(col)}")
    Base.metadata.create_all(bind=engine, tables=[Base.metadata.tables[t] for t in ("sensor_observations", "model_registry")])


def _operations(engine: Engine, db: Session) -> None:
    """Resources, assignments, alerts, notification preferences; incident_events.client_ref (additive)."""
    from app.core.database import Base
    from app.operations import models as ops_models  # noqa: F401
    from app.platform import models  # noqa: F401

    insp = inspect(engine)
    with engine.begin() as c:
        have = {col["name"] for col in insp.get_columns("incident_events")}
        if "client_ref" not in have:
            c.exec_driver_sql("ALTER TABLE incident_events ADD COLUMN client_ref VARCHAR(64)")
            c.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_incident_events_client_ref ON incident_events (client_ref)")
    Base.metadata.create_all(bind=engine, tables=[Base.metadata.tables[t] for t in
                                                  ("resources", "resource_assignments", "alerts", "alert_receipts", "notification_preferences")])


def _verification(engine: Engine, db: Session) -> None:
    """Incident field verification (additive): verification_status (default 'unreviewed' for every existing incident:
    a past confirmation is not evidence of field verification), reviewer, timestamp, basis."""
    from app.core.database import Base
    from app.platform import models  # noqa: F401

    insp = inspect(engine)
    have = {col["name"] for col in insp.get_columns("incidents")}
    with engine.begin() as c:
        for col in Base.metadata.tables["incidents"].columns:
            if col.name.startswith("verification_") and col.name not in have:
                c.exec_driver_sql(f"ALTER TABLE incidents ADD COLUMN {col.name} {col.type.compile(engine.dialect)}{_ddl_default(col)}")
        c.exec_driver_sql("UPDATE incidents SET verification_status = 'unreviewed' WHERE verification_status IS NULL")
        c.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_incidents_verification_status ON incidents (verification_status)")


def _client_ref_unique(engine: Engine, db: Session) -> None:
    """Unique (incident_id, client_ref) for offline idempotency (fixes a concurrent-retry race). Pre-existing duplicates are
    preserved, not deleted: the earliest keeps its key, later copies get '<ref>#dup<id>' so the index can be created."""
    with engine.begin() as c:
        dups = c.exec_driver_sql(
            "SELECT e.id, e.client_ref FROM incident_events e JOIN (SELECT incident_id, client_ref, MIN(id) AS keep FROM incident_events "
            "WHERE client_ref IS NOT NULL GROUP BY incident_id, client_ref HAVING COUNT(*) > 1) d "
            "ON e.incident_id = d.incident_id AND e.client_ref = d.client_ref AND e.id <> d.keep").fetchall()
        for eid, ref in dups:
            c.exec_driver_sql("UPDATE incident_events SET client_ref = ? WHERE id = ?", (f"{ref}#dup{eid}"[:64], eid))
        if dups:
            logger.warning("migration 8: %d duplicate client_ref timeline entries kept and re-keyed", len(dups))
        c.exec_driver_sql("CREATE UNIQUE INDEX IF NOT EXISTS ux_incident_events_client_ref ON incident_events (incident_id, client_ref) "
                          "WHERE client_ref IS NOT NULL")


def _ollama_config(engine: Engine, db: Session) -> None:
    """Ollama configuration persistence: selected model, selection reason (additive)."""
    from app.core.database import Base
    from app.platform import models  # noqa: F401

    Base.metadata.create_all(bind=engine, tables=[Base.metadata.tables["ollama_config"]])
    # Seed default config row if table is empty
    with engine.begin() as c:
        if c.exec_driver_sql("SELECT COUNT(*) FROM ollama_config").fetchone()[0] == 0:
            c.exec_driver_sql("INSERT INTO ollama_config (id, selected_model, selection_reason) VALUES (1, NULL, NULL)")


MIGRATIONS: list[tuple[int, str, Callable[[Engine, Session], None]]] = [
    (1, "baseline: legacy tables fire_events, weather_observations, ingestion_runs (created by init_db)", lambda e, d: None),
    (2, "platform tables: organisations, users, incidents, incident_events, audit_log, prediction_records", _create_platform_tables),
    (3, "seed default organisation 'local'", _seed_default_org),
    (4, "identity & access: user credentials/status, sessions, tokens; incident lifecycle v2 + evidence; hash-chained append-only audit",
     _identity_access_incidents),
    (5, "intelligence: sensor_observations, model_registry, prediction monitoring columns", _intelligence),
    (6, "operations: resources, resource_assignments, alerts, alert_receipts, notification_preferences; incident_events.client_ref",
     _operations),
    (7, "incident field verification: verification_status/by/at/basis (separate from lifecycle status)", _verification),
    (8, "unique (incident_id, client_ref) on incident_events: atomic offline idempotency", _client_ref_unique),
    (9, "ollama configuration: selected model persistence", _ollama_config),
]
LATEST = MIGRATIONS[-1][0]


def _sqlite_path(engine: Engine) -> Path | None:
    if engine.url.get_backend_name() != "sqlite" or not engine.url.database or engine.url.database == ":memory:":
        return None
    return Path(engine.url.database)


def backup_sqlite(engine: Engine, label: str) -> Path | None:
    src = _sqlite_path(engine)
    if src is None or not src.exists() or src.stat().st_size == 0:
        return None
    dest_dir = src.parent / "backups"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{src.stem}.{utcnow().strftime('%Y%m%dT%H%M%SZ')}.{label}.db"
    from contextlib import closing
    with closing(sqlite3.connect(src)) as s, closing(sqlite3.connect(dest)) as d:  # sqlite3's own context manager does not close
        s.backup(d)
        d.execute("PRAGMA journal_mode=DELETE")
    return dest


def applied_versions(engine: Engine) -> set[int]:
    if "schema_migrations" not in inspect(engine).get_table_names():
        return set()
    with engine.connect() as c:
        return {r[0] for r in c.exec_driver_sql("SELECT version FROM schema_migrations")}


def run_migrations(engine: Engine) -> dict:
    from app.core.database import Base
    from app.platform.models import SchemaMigration

    Base.metadata.create_all(bind=engine, tables=[Base.metadata.tables["schema_migrations"]])
    done = applied_versions(engine)
    pending = [m for m in MIGRATIONS if m[0] not in done]
    backup = None
    if pending and done:  # an existing, already-versioned database: back it up before changing it
        backup = backup_sqlite(engine, f"pre-m{pending[0][0]:03d}")
    elif pending and not done:
        backup = backup_sqlite(engine, "pre-platform")  # pre-platform database with legacy data (no-op if empty)
    with Session(engine) as db:
        for version, name, fn in pending:
            fn(engine, db)
            db.add(SchemaMigration(version=version, name=name))
            db.commit()
            logger.info("applied migration %03d: %s", version, name)
    return {"applied": [m[0] for m in pending], "current": max(done | {m[0] for m in pending}) if (done or pending) else 0,
            "backup": str(backup) if backup else None}
