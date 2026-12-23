"""Every ORM table must keep compiling to PostgreSQL DDL (no server needed). Guards the planned PostgreSQL migration;
it does NOT mean PostgreSQL is supported at runtime (see docs/REAL_WORLD_READINESS_AUDIT.md)."""


def test_all_tables_compile_for_postgresql():
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("pgr", Path(__file__).resolve().parents[1] / "tools" / "postgres_readiness.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    r = mod.ddl_check()
    assert r["tables"] >= 20 and r["failed"] == {}
