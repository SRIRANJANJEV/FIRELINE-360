"""Database maintenance: backup (+ manifest), verification, restore, integrity checks, backup pruning, data retention.

All operations are SQLite-specific (the supported database). For PostgreSQL use pg_dump/pg_restore (DEPLOYMENT.md).
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import timedelta
from pathlib import Path

from app.platform.timeutil import iso_z, utcnow

PROTECTED_TABLES = {"audit_log", "incidents", "incident_events", "incident_evidence", "users", "organisations", "schema_migrations",
                    "model_registry", "fire_events", "weather_observations", "resources", "resource_assignments"}


def db_path() -> Path:
    from app.core.config import settings
    url = settings.resolved_database_url
    if not url.startswith("sqlite:///"):
        raise RuntimeError("These maintenance commands support SQLite; use pg_dump/pg_restore for PostgreSQL")
    return Path(url.replace("sqlite:///", "", 1))


def backup_dir() -> Path:
    from app.core.config import settings
    d = Path(settings.backup_dir) if settings.backup_dir else db_path().parent / "backups"
    d.mkdir(parents=True, exist_ok=True)
    from app.core.filesecurity import restrict_owner_only
    restrict_owner_only(d, directory=True)  # POSIX: backups contain password hashes and the audit log
    return d


def _manifest_hmac(manifest: dict) -> str | None:
    """HMAC-SHA256 over the manifest's identity fields with BACKUP_SIGNING_KEY (None if no key configured). Detects an
    attacker who alters a backup and recomputes its checksum without knowing the key."""
    from app.core.config import settings
    if not settings.backup_signing_key:
        return None
    import hashlib
    import hmac
    msg = json.dumps({k: manifest.get(k) for k in ("file", "created_at", "sha256", "size_bytes", "schema_version", "row_counts")},
                     sort_keys=True).encode()
    return hmac.new(settings.backup_signing_key.encode(), msg, hashlib.sha256).hexdigest()


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _inspect(p: Path) -> dict:
    """Integrity, schema version, table row counts and audit-chain validity of a database file (read-only)."""
    con = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True)
    try:  # closed in finally
        integrity = con.execute("PRAGMA integrity_check").fetchone()[0]
        fk = con.execute("PRAGMA foreign_key_check").fetchall()
        tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        counts = {t: con.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0] for t in tables}  # names from sqlite_master
        schema = max([r[0] for r in con.execute("SELECT version FROM schema_migrations")] or [0]) if "schema_migrations" in tables else 0
    finally:
        con.close()
    chain = None
    if "audit_log" in tables:
        from sqlalchemy import create_engine
        from sqlalchemy.orm import Session

        from app.platform.services import verify_audit_chain
        eng = create_engine("sqlite://", creator=lambda: sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True))
        try:
            with Session(eng) as s:
                chain = verify_audit_chain(s)
        finally:
            eng.dispose()
    return {"integrity": integrity, "foreign_key_violations": len(fk), "schema_version": schema, "row_counts": counts, "audit_chain": chain}


def backup(label: str = "manual", dest: Path | None = None) -> dict:
    """Consistent online backup (SQLite backup API; safe while the server runs), then verify the copy and write a
    manifest next to it."""
    from app.version import VERSION
    src = db_path()
    if not src.exists():
        raise FileNotFoundError(f"database not found: {src}")
    dest_dir = dest or backup_dir()
    out = dest_dir / f"{src.stem}.{utcnow().strftime('%Y%m%dT%H%M%SZ')}.{label}.db"
    with closing(sqlite3.connect(src)) as s, closing(sqlite3.connect(out)) as d:
        s.backup(d)
        d.execute("PRAGMA journal_mode=DELETE")  # self-contained single file: no -wal side file outside the checksum
    info = _inspect(out)
    manifest = {"file": out.name, "created_at": iso_z(utcnow()), "source": str(src), "app_version": VERSION, "label": label,
                "size_bytes": out.stat().st_size, "sha256": _sha256(out), **info}
    manifest["verified"] = info["integrity"] == "ok" and info["foreign_key_violations"] == 0 and (info["audit_chain"] or {"valid": True})["valid"]
    sig = _manifest_hmac(manifest)
    if sig:
        manifest["hmac_sha256"] = sig
    out.with_suffix(".db.json").write_text(json.dumps(manifest, indent=1))
    from app.core.filesecurity import restrict_owner_only
    restrict_owner_only(out)
    restrict_owner_only(out.with_suffix(".db.json"))
    return manifest


def backup_status(max_age_hours: float = 26.0) -> dict:
    """Operational backup status from the manifests in the backup directory (cheap: never opens a database).
    `ok` is true when a verified backup newer than `max_age_hours` exists. Backups without a manifest (automatic
    pre-migration copies) are counted but cannot prove verification."""
    d = backup_dir()
    files = sorted(d.glob("*.db")) if d.exists() else []
    manifests = []
    for f in files:
        m = f.with_suffix(".db.json")
        if m.exists():
            try:
                manifests.append(json.loads(m.read_text()))
            except (ValueError, OSError):
                pass
    verified = [m for m in manifests if m.get("verified")]
    latest = max(verified, key=lambda m: m.get("created_at", ""), default=None)
    age_h = None
    if latest:
        from datetime import datetime, timezone
        created = datetime.fromisoformat(latest["created_at"].replace("Z", "+00:00"))
        age_h = round((datetime.now(timezone.utc) - created).total_seconds() / 3600, 1)
    return {
        "backup_dir": str(d), "files": len(files), "with_manifest": len(manifests), "verified": len(verified),
        "latest_verified": None if not latest else {"file": latest["file"], "created_at": latest["created_at"], "label": latest.get("label"),
                                                    "size_bytes": latest.get("size_bytes"), "schema_version": latest.get("schema_version"), "age_hours": age_h},
        "max_age_hours": max_age_hours, "ok": age_h is not None and age_h <= max_age_hours,
        "note": "A verified backup is a copy whose integrity, foreign keys and audit chain were checked when it was written. "
                "Copies on the same disk do not protect against disk loss; keep off-host copies.",
    }


def verify_backup(path: Path) -> dict:
    """Re-check a backup against its manifest: checksum, integrity, foreign keys, audit chain."""
    path = Path(path)
    man_p = path.with_suffix(".db.json")
    problems = []
    if not path.exists():
        return {"ok": False, "problems": [f"missing file {path}"]}
    man = json.loads(man_p.read_text()) if man_p.exists() else None
    if man is None:
        problems.append("no manifest (checksum cannot be compared)")
    elif man["sha256"] != _sha256(path):
        problems.append("checksum mismatch: the file changed after the backup was taken")
    if man is not None:
        import hmac as _hmac
        expected = _manifest_hmac(man)
        if expected and not man.get("hmac_sha256"):
            problems.append("manifest is not signed although BACKUP_SIGNING_KEY is configured")
        elif expected and not _hmac.compare_digest(expected, man["hmac_sha256"]):
            problems.append("manifest signature invalid: the backup or its manifest was altered")
    info = _inspect(path)
    if info["integrity"] != "ok":
        problems.append(f"integrity_check: {info['integrity']}")
    if info["foreign_key_violations"]:
        problems.append(f"{info['foreign_key_violations']} foreign-key violations")
    if info["audit_chain"] and not info["audit_chain"]["valid"]:
        problems.append(f"audit chain broken at entry {info['audit_chain']['first_invalid_id']}")
    if man and info["row_counts"] != man.get("row_counts"):
        problems.append("row counts differ from the manifest")
    return {"ok": not problems, "problems": problems, "schema_version": info["schema_version"], "row_counts": info["row_counts"],
            "audit_chain": info["audit_chain"]}


def server_running(port: int = 8000) -> bool:
    import socket
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def restore(path: Path, port: int = 8000) -> dict:
    """Restore a verified backup over the live database. Refuses while the API listens on `port`. A safety backup of
    the current database is taken first; migrations run afterwards so an older backup is brought up to date."""
    path = Path(path)
    v = verify_backup(path)
    if not v["ok"]:
        raise RuntimeError(f"backup failed verification: {v['problems']}")
    if server_running(port):
        raise RuntimeError(f"the API is still running on port {port}; stop it before restoring")
    live = db_path()
    safety = backup(label="pre-restore") if live.exists() else None
    with closing(sqlite3.connect(path)) as s, closing(sqlite3.connect(live)) as d:
        s.backup(d)  # the backup API rewrites the destination consistently, including its WAL state
    from sqlalchemy import create_engine

    from app.platform.migrations import run_migrations
    eng = create_engine(f"sqlite:///{live.as_posix()}")
    try:
        mig = run_migrations(eng)
    finally:
        eng.dispose()
    after = _inspect(live)
    return {"restored_from": str(path), "safety_backup": safety["file"] if safety else None, "migrations_applied": mig["applied"],
            "integrity": after["integrity"], "schema_version": after["schema_version"], "row_counts": after["row_counts"]}


def integrity() -> dict:
    info = _inspect(db_path())
    from app.platform.migrations import LATEST
    info["schema_expected"] = LATEST
    info["ok"] = info["integrity"] == "ok" and info["foreign_key_violations"] == 0 and info["schema_version"] == LATEST \
        and (info["audit_chain"] or {"valid": True})["valid"]
    return info


def prune_backups(keep_days: int, keep_min: int) -> dict:
    files = sorted(backup_dir().glob("*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
    cutoff = utcnow().timestamp() - keep_days * 86400
    removed = []
    for i, f in enumerate(files):
        if i >= keep_min and f.stat().st_mtime < cutoff:
            f.unlink()
            j = f.with_suffix(".db.json")
            if j.exists():
                j.unlink()
            removed.append(f.name)
    return {"kept": len(files) - len(removed), "removed": removed}


# (table, timestamp column, extra condition, default days). Operational records (incidents, audit, users, resources,
# observations of fires/weather) are never removed automatically.
RETENTION = [
    ("auth_sessions", "created_at", "(revoked_at IS NOT NULL OR refresh_expires_at < :now)", 30),
    ("auth_tokens", "created_at", "(used_at IS NOT NULL OR expires_at < :now)", 30),
    ("alert_receipts", None, "alert_id IN (SELECT id FROM alerts WHERE type IN ('thermal_detection','data_staleness','model_failure') AND last_seen_at < :cut)", 180),
    ("alerts", "last_seen_at", "type IN ('thermal_detection','data_staleness','model_failure')", 180),
    ("prediction_records", "created_at", "1=1", 365),
    ("ingestion_runs", "started_at", "1=1", 365),
    ("sensor_observations", "observed_at", "1=1", 730),
]


def retention(apply: bool = False) -> dict:
    """Count (dry run) or delete records past their retention period, in one transaction."""
    now = utcnow()
    con = sqlite3.connect(db_path())
    out = {"applied": apply, "tables": {}}
    try:
        con.execute("BEGIN IMMEDIATE")
        for table, col, cond, days in RETENTION:
            assert table not in PROTECTED_TABLES
            cut = (now - timedelta(days=days)).isoformat(sep=" ")
            where = f"{cond}" + (f" AND {col} < :cut" if col else "")
            params = {"now": now.isoformat(sep=" "), "cut": cut}
            n = con.execute(f"SELECT count(*) FROM {table} WHERE {where}", params).fetchone()[0]  # fixed table/condition list
            if apply and n:
                con.execute(f"DELETE FROM {table} WHERE {where}", params)
            out["tables"][table] = {"older_than_days": days, "matching": n}
        con.execute("COMMIT" if apply else "ROLLBACK")
    except Exception:
        con.execute("ROLLBACK")
        raise
    finally:
        con.close()
    return out


def copy_for_upgrade() -> Path:
    """Copy used by the update procedure before replacing application files."""
    m = backup(label="pre-update")
    return backup_dir() / m["file"]

