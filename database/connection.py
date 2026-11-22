"""
Database Connection Management
Handles SQLite connection pooling, WAL mode, foreign keys, and dictionary-like row access.
"""

import os
import sqlite3
from pathlib import Path
from typing import Generator
from contextlib import contextmanager

from config import DB_PATH

def ensure_db_dir():
    """Ensure the directory for the database exists."""
    db_file = Path(DB_PATH)
    db_file.parent.mkdir(parents=True, exist_ok=True)

def get_db_connection(db_path: str = DB_PATH) -> sqlite3.Connection:
    """
    Returns an open SQLite connection with WAL mode and foreign keys enabled.
    Row factory is set to sqlite3.Row for dict-like access.
    """
    ensure_db_dir()
    conn = sqlite3.connect(db_path, timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    return conn

@contextmanager
def get_db_session(db_path: str = DB_PATH) -> Generator[sqlite3.Connection, None, None]:
    """Context manager for atomic transaction management."""
    conn = get_db_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

def init_db(db_path: str = DB_PATH):
    """Initialize database schema and run migrations."""
    from database.migrations.runner import run_migrations
    ensure_db_dir()
    run_migrations(db_path)
