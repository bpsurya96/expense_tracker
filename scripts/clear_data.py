#!/usr/bin/env python3
"""
Expense Tracker — Safe Database Reset Tool
Guarded by strict pre-clear automated verification and confirmation gates.

CRITICAL RULE:
Operational data is NEVER cleared unless an automated safety backup is
taken, verified with PRAGMA integrity_check, and confirmed.
"""

import os
import sys
import shutil
import hashlib
import sqlite3
import argparse
from datetime import datetime
from pathlib import Path

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from config import DB_PATH
from database.connection import init_db, get_db_connection

CONFIRMATION_PHRASE = "I UNDERSTAND THIS WILL WIPE ALL DATA"


def sha256_file(filepath: str) -> str:
    """Compute SHA-256 hash of a file."""
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def verify_sqlite_backup(backup_path: str) -> bool:
    """Run SQLite integrity check on backup file."""
    try:
        conn = sqlite3.connect(backup_path)
        cur = conn.cursor()
        res = cur.execute("PRAGMA integrity_check;").fetchone()
        conn.close()
        return bool(res and res[0] == "ok")
    except Exception as exc:
        print(f"Backup verification failed: {exc}")
        return False


def create_verified_pre_clear_backup(db_path: str) -> str:
    """Create a verified safety backup before clearing data."""
    if not os.path.exists(db_path):
        print(f"Database {db_path} does not exist yet. No backup needed.")
        return ""

    backups_dir = os.path.join(PROJECT_ROOT, "data", "backups")
    os.makedirs(backups_dir, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_filename = f"pre_clear_safety_backup_{timestamp}.db"
    backup_path = os.path.join(backups_dir, backup_filename)

    print(f"\n[1/3] Creating safety backup before clearing:")
    print(f"      Source: {db_path}")
    print(f"      Destination: {backup_path}")

    # Use SQLite online backup API to ensure consistent point-in-time snapshot
    src_conn = sqlite3.connect(db_path)
    dst_conn = sqlite3.connect(backup_path)
    with dst_conn:
        src_conn.backup(dst_conn)
    dst_conn.close()
    src_conn.close()

    # Verify backup
    print(f"[2/3] Verifying backup integrity...")
    if not verify_sqlite_backup(backup_path):
        raise RuntimeError(f"FATAL: Safety backup at {backup_path} failed integrity check! Aborting wipe.")

    checksum = sha256_file(backup_path)
    size_bytes = os.path.getsize(backup_path)
    print(f"      Integrity Check: PASSED")
    print(f"      Size: {size_bytes} bytes")
    print(f"      SHA-256: {checksum}")
    return backup_path


def clear_all_data(force: bool = False, skip_prompt: bool = False):
    """Safely clear operational tables only after verified backup."""
    if not os.path.exists(DB_PATH):
        print(f"Database {DB_PATH} does not exist. Nothing to clear.")
        return

    print("=" * 65)
    print("WARNING: YOU ARE ABOUT TO CLEAR OPERATIONAL DATA IN THE EXPENSE TRACKER")
    print(f"Target Database: {DB_PATH}")
    print("=" * 65)

    if not force:
        if not sys.stdin.isatty():
            print("\nError: Non-interactive environment detected without --force flag.")
            print("To clear data programmatically, use: python3 scripts/clear_data.py --force --confirmed-backup-verified")
            sys.exit(1)

        print(f"\nTo proceed, please type the exact phrase below:\n  '{CONFIRMATION_PHRASE}'\n")
        user_input = input("Confirmation: ").strip()
        if user_input != CONFIRMATION_PHRASE:
            print("\nAborted: Confirmation phrase did not match. No data was modified.")
            sys.exit(1)

    # Pre-clear safety backup is mandatory, non-skippable
    backup_file = create_verified_pre_clear_backup(DB_PATH)

    print(f"\n[3/3] Clearing operational tables...")
    init_db(DB_PATH)
    conn = get_db_connection(DB_PATH)
    cursor = conn.cursor()

    tables = [
        "bill_items",
        "ai_extraction_logs",
        "ai_query_logs",
        "approval_history",
        "sync_logs",
        "application_logs",
        "monthly_sheet_history",
        "transactions"
    ]

    for tbl in tables:
        try:
            cursor.execute(f"DELETE FROM {tbl};")
            print(f"  - Cleared {tbl}")
        except sqlite3.OperationalError as e:
            print(f"  - Skipped {tbl}: {e}")

    conn.commit()
    cursor.execute("VACUUM;")
    conn.commit()

    print("\nVerification (Current row counts):")
    all_tables = [t[0] for t in cursor.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
    for tbl in all_tables:
        if tbl.startswith("sqlite_"):
            continue
        cnt = cursor.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
        print(f"  - {tbl}: {cnt} rows")

    conn.close()
    print("\n" + "=" * 65)
    print("SUCCESS: Database cleared safely!")
    if backup_file:
        print(f"A restore point is available at:\n  {backup_file}")
    print("=" * 65)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Safely reset expense tracker database tables with mandatory pre-backup.")
    parser.add_argument("--force", action="store_true", help="Bypass interactive prompt (requires verified backup)")
    parser.add_argument("--confirmed-backup-verified", action="store_true", help="Explicit confirmation of verified backup")
    args = parser.parse_args()

    if args.force and not args.confirmed_backup_verified:
        print("Error: --force must be accompanied by --confirmed-backup-verified.")
        sys.exit(1)

    clear_all_data(force=(args.force and args.confirmed_backup_verified))
