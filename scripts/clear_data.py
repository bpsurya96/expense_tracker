import sqlite3
import os
import sys
from pathlib import Path

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from config import DB_PATH
from database.connection import init_db, get_db_connection

def clear_all_data():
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

    print(f"Clearing tables in {DB_PATH}:")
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
    print("\nDatabase cleared and reset successfully!")

if __name__ == "__main__":
    clear_all_data()
