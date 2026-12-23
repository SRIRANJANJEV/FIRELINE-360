from sqlalchemy import create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker

from app.core.config import settings

_url = settings.resolved_database_url
_connect_args = {"check_same_thread": False} if _url.startswith("sqlite") else {}

engine = create_engine(_url, echo=settings.debug, connect_args=_connect_args)

if _url.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _):  # pragma: no cover - trivial
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA foreign_keys=ON")  # enforce relational integrity (verified: no existing violations)
        cur.execute("PRAGMA busy_timeout=5000")  # wait for a concurrent writer instead of failing immediately
        cur.close()

Base = declarative_base()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_db() -> None:
    # Import models so they register with Base before create_all.
    from app.models import fire_event, weather  # noqa: F401
    from app.platform import models as platform_models  # noqa: F401
    from app.intelligence import models as intelligence_models  # noqa: F401
    from app.operations import models as operations_models  # noqa: F401
    from app.platform.migrations import run_migrations

    # Ensure OllamaConfig is imported for migration table list
    _ = platform_models.OllamaConfig  # noqa: F401

    legacy = [t for n, t in Base.metadata.tables.items() if n in ("fire_events", "weather_observations", "ingestion_runs")]
    Base.metadata.create_all(bind=engine, tables=legacy)  # legacy tables, exactly as before
    run_migrations(engine)  # versioned, additive platform migrations (backs up an existing SQLite file first)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
