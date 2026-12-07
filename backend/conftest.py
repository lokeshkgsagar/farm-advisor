"""Pytest configuration ensuring backend sys.path, isolated SQLite DB, and Alembic head schema before app imports."""
import os
from pathlib import Path
import sys

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Prevent pytest collection/seed() from hitting remote Neon PostgreSQL configured in backend/.env
os.environ.setdefault("DATABASE_URL", f"sqlite:///{(BACKEND_DIR / 'farm_advisor.db').as_posix()}")

import database  # noqa: E402


def _ensure_sqlite_migrated_to_head() -> None:
    if not database.DATABASE_URL.startswith("sqlite") or database.DATABASE_URL == "sqlite:///:memory:":
        return

    alembic_cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", database.DATABASE_URL.replace("%", "%%"))
    head_rev = ScriptDirectory.from_config(alembic_cfg).get_current_head()

    inspector = inspect(database.engine)
    if "alembic_version" in inspector.get_table_names():
        with database.engine.connect() as conn:
            current_rev = conn.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar()
        if current_rev == head_rev and "users" in inspector.get_table_names():
            return

    command.upgrade(alembic_cfg, "head")


_ensure_sqlite_migrated_to_head()
