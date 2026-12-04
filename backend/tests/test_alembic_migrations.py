"""Verification tests for Alembic configuration, baseline migration, and schema drift checks."""
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import database  # noqa: E402
import models  # noqa: E402


def test_alembic_single_head_and_baseline_upgrade_and_check(tmp_path, monkeypatch):
    """Running alembic upgrade head on an empty SQLite DB creates all ORM tables and passes alembic check."""
    db_path = tmp_path / "alembic_test.db"
    db_url = f"sqlite:///{db_path.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    script = ScriptDirectory.from_config(cfg)
    heads = script.get_heads()
    assert len(heads) == 1

    command.upgrade(cfg, "head")
    command.check(cfg)

    engine = create_engine(db_url)
    try:
        table_names = set(inspect(engine).get_table_names())
    finally:
        engine.dispose()

    assert "alembic_version" in table_names
    for expected_table in (
        "processed_whatsapp_messages",
        "whatsapp_user_sessions",
        "alternative_crop_benchmarks",
        "users",
        "user_locations",
        "notifications",
        "farmer_scheme_checklists",
    ):
        assert expected_table in table_names
    assert set(models.Base.metadata.tables.keys()).issubset(table_names)


def test_alembic_database_url_normalization():
    """postgres:// URLs normalize to postgresql:// for Alembic and SQLAlchemy."""
    assert (
        database.normalize_database_url("postgres://user:pass@ep-demo.neon.tech/neondb?sslmode=require")
        == "postgresql://user:pass@ep-demo.neon.tech/neondb?sslmode=require"
    )
