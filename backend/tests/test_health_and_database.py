"""Unit tests for GET /health and database.py engine initialization."""
import importlib.util
import sys
from pathlib import Path
from unittest.mock import MagicMock

import sqlalchemy
from fastapi.testclient import TestClient
from sqlalchemy import text

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import database  # noqa: E402
from main import app  # noqa: E402


def _load_isolated_database_module(module_name: str):
    """Load database.py into a fresh module namespace without mutating sys.modules['database']."""
    spec = importlib.util.spec_from_file_location(module_name, BACKEND_DIR / "database.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_health_endpoint_returns_ok_without_hitting_database(monkeypatch):
    """GET /health returns HTTP 200 {'status': 'ok'} without touching the database."""
    def fail_db(*args, **kwargs):
        raise AssertionError("GET /health must not touch the database")

    monkeypatch.setattr(database, "SessionLocal", fail_db)
    monkeypatch.setattr(database.engine, "connect", fail_db)
    monkeypatch.setattr(database.engine, "begin", fail_db)

    client = TestClient(app)
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_normalize_database_url():
    """postgres:// URLs normalize to postgresql://; empty values fall back to SQLite."""
    assert (
        database.normalize_database_url("postgres://user:pass@ep-test.neon.tech/neondb?sslmode=require")
        == "postgresql://user:pass@ep-test.neon.tech/neondb?sslmode=require"
    )
    assert (
        database.normalize_database_url("postgresql://user:pass@localhost:5432/farm")
        == "postgresql://user:pass@localhost:5432/farm"
    )
    assert database.normalize_database_url(None) == database.DEFAULT_DATABASE_URL
    assert database.normalize_database_url("   ") == database.DEFAULT_DATABASE_URL
    assert database.normalize_database_url("sqlite:///./farm_advisor.db") == database.DEFAULT_DATABASE_URL
    assert database.DEFAULT_DATABASE_URL.endswith("/backend/farm_advisor.db")


def test_build_engine_kwargs_for_postgres_and_sqlite():
    """Pool settings are applied only for PostgreSQL and omitted for SQLite."""
    pg_kwargs = database.build_engine_kwargs("postgresql://user:pass@localhost/db")
    assert pg_kwargs == {
        "pool_pre_ping": True,
        "pool_recycle": 280,
        "pool_size": 5,
        "max_overflow": 10,
    }

    sqlite_kwargs = database.build_engine_kwargs(database.DEFAULT_DATABASE_URL)
    assert sqlite_kwargs == {"connect_args": {"check_same_thread": False}}
    for pool_key in ("pool_pre_ping", "pool_recycle", "pool_size", "max_overflow"):
        assert pool_key not in sqlite_kwargs


def test_database_initializes_cleanly_for_sqlite(monkeypatch):
    """database.py initializes cleanly with SQLite fallback and executes queries."""
    monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")
    mod = _load_isolated_database_module("database_isolated_sqlite")
    try:
        assert mod.DATABASE_URL == "sqlite:///:memory:"
        assert mod.SQLALCHEMY_DATABASE_URL == "sqlite:///:memory:"
        assert mod.engine.dialect.name == "sqlite"

        db_gen = mod.get_db()
        session = next(db_gen)
        try:
            assert session.execute(text("SELECT 1")).scalar() == 1
        finally:
            db_gen.close()
    finally:
        mod.engine.dispose()


def test_database_initializes_cleanly_for_postgres_url(monkeypatch):
    """database.py normalizes postgres:// and passes Neon pool kwargs to create_engine."""
    fake_engine = MagicMock()
    captured = {}

    def fake_create_engine(url, **kwargs):
        captured["url"] = url
        captured["kwargs"] = kwargs
        return fake_engine

    monkeypatch.setenv("DATABASE_URL", "postgres://neon_user:secret@ep-demo.neon.tech/neondb?sslmode=require")
    monkeypatch.setattr(sqlalchemy, "create_engine", fake_create_engine)

    mod = _load_isolated_database_module("database_isolated_pg")

    assert mod.DATABASE_URL == "postgresql://neon_user:secret@ep-demo.neon.tech/neondb?sslmode=require"
    assert captured["url"] == "postgresql://neon_user:secret@ep-demo.neon.tech/neondb?sslmode=require"
    assert captured["kwargs"] == {
        "pool_pre_ping": True,
        "pool_recycle": 280,
        "pool_size": 5,
        "max_overflow": 10,
    }
    assert mod.engine is fake_engine
