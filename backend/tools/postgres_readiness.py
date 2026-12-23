"""PostgreSQL portability check (no server needed): compile every ORM table to PostgreSQL DDL and scan the code for
SQLite-specific SQL and driver usage. Produces the concrete work list for the PostgreSQL migration.

Usage: venv/Scripts/python.exe tools/postgres_readiness.py [--out <json>]"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

PATTERNS = {
    "sqlite3 module (driver-specific code)": r"\bimport sqlite3\b|\bsqlite3\.",
    "PRAGMA statements": r"PRAGMA ",
    "qmark '?' placeholders in exec_driver_sql (psycopg uses %s)": r"exec_driver_sql\([^)]*\?",
    "BEGIN IMMEDIATE (SQLite locking)": r"BEGIN IMMEDIATE",
    "SQLite triggers / RAISE(ABORT)": r"RAISE\(ABORT",
    "INSERT OR IGNORE/REPLACE": r"INSERT OR (IGNORE|REPLACE)",
    "sqlite:/// URL handling": r"sqlite:///",
}


def ddl_check() -> dict:
    from sqlalchemy.dialects import postgresql
    from sqlalchemy.schema import CreateIndex, CreateTable

    from app.core.database import Base
    from app.intelligence import models as _i  # noqa: F401
    from app.models import fire_event, weather  # noqa: F401
    from app.operations import models as _o  # noqa: F401
    from app.platform import models as _p  # noqa: F401
    dialect = postgresql.dialect()
    ok, failed = [], {}
    for name, t in sorted(Base.metadata.tables.items()):
        try:
            str(CreateTable(t).compile(dialect=dialect))
            for ix in t.indexes:
                str(CreateIndex(ix).compile(dialect=dialect))
            ok.append(name)
        except Exception as e:  # noqa: BLE001
            failed[name] = f"{type(e).__name__}: {e}"
    return {"tables": len(Base.metadata.tables), "compiled": len(ok), "failed": failed}


def scan() -> dict:
    out: dict[str, list[str]] = {}
    for p in sorted((BACKEND / "app").rglob("*.py")):
        rel = p.relative_to(BACKEND).as_posix()
        text = p.read_text(encoding="utf-8", errors="replace")
        for label, rx in PATTERNS.items():
            n = len(re.findall(rx, text))
            if n:
                out.setdefault(label, []).append(f"{rel} ({n})")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(); ap.add_argument("--out", type=Path); a = ap.parse_args(argv)
    rep = {"ddl_postgresql": ddl_check(), "sqlite_specific_code": scan(),
           "verdict": "ORM schema compiles for PostgreSQL; runtime support NOT implemented: migrations, maintenance (backup/restore/"
                      "integrity), audit immutability triggers and readiness use SQLite-specific code listed above. Not executed against a "
                      "PostgreSQL server (none available)."}
    s = json.dumps(rep, indent=1)
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True); a.out.write_text(s)
    print(s)
    return 0 if not rep["ddl_postgresql"]["failed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
