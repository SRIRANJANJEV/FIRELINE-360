"""Timestamp convention: every platform timestamp is UTC.

Stored as naive UTC in SQLite (SQLAlchemy DateTime without tz, matching the existing tables) and always serialised
as ISO-8601 with a trailing 'Z'. Use utcnow() instead of the deprecated datetime.utcnow().
"""
from datetime import UTC, datetime


def utcnow() -> datetime:
    """Current UTC time as a naive datetime (storage convention)."""
    return datetime.now(UTC).replace(tzinfo=None)


def iso_z(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(UTC).replace(tzinfo=None)
    return dt.isoformat(timespec="seconds") + "Z"
