"""
Database Migration Runner
Applies sequential SQL or Python migrations in an ordered, idempotent fashion.
"""

import sqlite3
from datetime import datetime, timezone
from database.schema import SCHEMA_SQL

def migration_002_monthly_history_details(conn: sqlite3.Connection):
    """Adds sqlite_backup_path, pending_copied_count, error_details, is_active to monthly_sheet_history safely."""
    cur = conn.cursor()
    cur.execute("PRAGMA table_info(monthly_sheet_history);")
    existing_cols = {row[1] for row in cur.fetchall()}

    columns_to_add = [
        ("sqlite_backup_path", "TEXT"),
        ("pending_copied_count", "INTEGER DEFAULT 0"),
        ("error_details", "TEXT"),
        ("is_active", "INTEGER DEFAULT 0"),
    ]

    for col_name, col_type in columns_to_add:
        if col_name not in existing_cols:
            cur.execute(f"ALTER TABLE monthly_sheet_history ADD COLUMN {col_name} {col_type};")
    conn.commit()

def migration_003_backup_drive_and_bills(conn: sqlite3.Connection):
    """Adds bills_backup_path, bills_backup_drive_id, sqlite_backup_drive_id, backup_manifest to monthly_sheet_history safely."""
    cur = conn.cursor()
    cur.execute("PRAGMA table_info(monthly_sheet_history);")
    existing_cols = {row[1] for row in cur.fetchall()}

    columns_to_add = [
        ("bills_backup_path", "TEXT"),
        ("bills_backup_drive_id", "TEXT"),
        ("sqlite_backup_drive_id", "TEXT"),
        ("backup_manifest", "TEXT"),
    ]

    for col_name, col_type in columns_to_add:
        if col_name not in existing_cols:
            cur.execute(f"ALTER TABLE monthly_sheet_history ADD COLUMN {col_name} {col_type};")
    conn.commit()

def migration_004_budgets_and_app_settings(conn: sqlite3.Connection):
    """Non-destructively ensures budgets and app_settings tables exist."""
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS budgets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            month_key TEXT NOT NULL,
            category TEXT NOT NULL,
            amount_limit REAL NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
    """)
    cur.execute("CREATE INDEX IF NOT EXISTS idx_budgets_month ON budgets(month_key);")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_budgets_category ON budgets(category);")
    cur.execute("""
        CREATE TABLE IF NOT EXISTS app_settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
    """)
    conn.commit()


MIGRATIONS = [
    (1, "001_initial_schema", SCHEMA_SQL),
    (2, "002_monthly_history_details", migration_002_monthly_history_details),
    (3, "003_backup_drive_and_bills", migration_003_backup_drive_and_bills),
    (4, "004_budgets_and_app_settings", migration_004_budgets_and_app_settings),
]

def run_migrations(db_path: str):
    """Executes all pending migrations in order."""
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        cursor = conn.cursor()

        # Ensure schema_migrations exists
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                applied_at TEXT NOT NULL
            );
        """)
        conn.commit()

        # Get list of applied migrations
        cursor.execute("SELECT version FROM schema_migrations ORDER BY version ASC;")
        applied_versions = {row[0] for row in cursor.fetchall()}

        for version, name, script in MIGRATIONS:
            if version not in applied_versions:
                print(f"Applying migration {version}: {name}...")
                if callable(script):
                    script(conn)
                else:
                    cursor.executescript(script)
                cursor.execute(
                    "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?);",
                    (version, name, datetime.now(timezone.utc).isoformat())
                )
                conn.commit()
                print(f"Migration {version} applied successfully.")
    finally:
        conn.close()
