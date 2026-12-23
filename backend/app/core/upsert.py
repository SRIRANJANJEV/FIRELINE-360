"""Atomic "insert unless it already exists" for SQLite and PostgreSQL (INSERT ... ON CONFLICT DO NOTHING).

Replaces check-then-insert patterns that race under concurrent requests (found by the 1.1.0-rc.1 concurrency test)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session


def insert_ignore(db: Session, table, values: dict[str, Any], conflict_columns: list[str], where=None) -> bool:
    """Insert one row; if it conflicts with the unique constraint/index on `conflict_columns` (optionally a partial index
    with predicate `where`), do nothing. Returns True when a row was inserted."""
    name = db.get_bind().dialect.name
    if name == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
    elif name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    else:  # pragma: no cover
        raise NotImplementedError(f"insert_ignore not implemented for {name}")
    stmt = insert(table).values(**values).on_conflict_do_nothing(index_elements=conflict_columns, index_where=where)
    return db.execute(stmt).rowcount == 1
