"""
SQLAlchemy 2.0 Database Session and Engine Management
Enforces SQLite WAL mode, foreign keys, and dictionary-friendly access.
"""

from pathlib import Path
from typing import Generator
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, declarative_base, Session

from backend.core.config import settings

# Base class for all SQLAlchemy declarative models
Base = declarative_base()

def _enable_sqlite_pragmas(dbapi_con, con_record):
    """Enforce WAL mode and foreign keys for SQLite connections."""
    cursor = dbapi_con.cursor()
    cursor.execute("PRAGMA foreign_keys = ON;")
    cursor.execute("PRAGMA journal_mode = WAL;")
    cursor.execute("PRAGMA synchronous = NORMAL;")
    cursor.close()

# Ensure data directory exists for file-backed SQLite
if settings.DATABASE_URL.startswith("sqlite") and settings.DB_PATH != ":memory:":
    db_file = Path(settings.DB_PATH)
    db_file.parent.mkdir(parents=True, exist_ok=True)

# Build engine
connect_args = {}
if settings.DATABASE_URL.startswith("sqlite"):
    connect_args["check_same_thread"] = False
    connect_args["timeout"] = 30.0

engine = create_engine(
    settings.DATABASE_URL,
    connect_args=connect_args,
    echo=False,
    pool_pre_ping=True
)

if settings.DATABASE_URL.startswith("sqlite"):
    event.listen(engine, "connect", _enable_sqlite_pragmas)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
    expire_on_commit=False
)


def initialize_database() -> None:
    """Safely initialize schema and run idempotent migrations without altering existing data."""
    if settings.DATABASE_URL.startswith("sqlite") and settings.DB_PATH != ":memory:":
        from database.connection import init_db
        init_db(settings.DB_PATH)
    Base.metadata.create_all(bind=engine)
    from backend.core.config import sync_settings_from_db
    sync_settings_from_db(settings.DB_PATH)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding an isolated database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
