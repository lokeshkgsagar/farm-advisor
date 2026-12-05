"""Database configuration and session management."""
from datetime import datetime, timezone
import hashlib
import logging
import os
from pathlib import Path
import secrets
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent
DEFAULT_SQLITE_PATH = BACKEND_DIR / "farm_advisor.db"
DEFAULT_DATABASE_URL = f"sqlite:///{DEFAULT_SQLITE_PATH.as_posix()}"

try:
    from dotenv import load_dotenv
    load_dotenv(BACKEND_DIR / ".env")
except ImportError:
    pass

logger = logging.getLogger("database")


def normalize_database_url(raw_url: str | None) -> str:
    """Normalize DATABASE_URL, anchoring local SQLite under backend/ and upgrading postgres://."""
    url = (raw_url or "").strip()
    if not url or url in {"sqlite:///./farm_advisor.db", "sqlite:///farm_advisor.db"}:
        return DEFAULT_DATABASE_URL
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)
    return url


def build_engine_kwargs(database_url: str) -> dict:
    """Return SQLAlchemy create_engine kwargs tailored to SQLite or PostgreSQL."""
    if database_url.startswith("sqlite"):
        return {"connect_args": {"check_same_thread": False}}
    if database_url.startswith("postgresql"):
        return {
            "pool_pre_ping": True,
            "pool_recycle": 280,
            "pool_size": 5,
            "max_overflow": 10,
        }
    return {}


DATABASE_URL = normalize_database_url(os.getenv("DATABASE_URL"))
SQLALCHEMY_DATABASE_URL = DATABASE_URL

engine = create_engine(DATABASE_URL, **build_engine_kwargs(DATABASE_URL))

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def utc_now() -> datetime:
    """Return a timezone-naive UTC datetime compatible with SQLite DateTime columns."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def hash_pin_salted(pin: str, salt: str | None = None) -> str:
    """Hash a 4-digit PIN using salted SHA-256."""
    actual_salt = salt or secrets.token_hex(16)
    digest = hashlib.sha256(f"{actual_salt}:{pin}".encode("utf-8")).hexdigest()
    return f"{actual_salt}${digest}"


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
