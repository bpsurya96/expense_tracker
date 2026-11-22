#!/usr/bin/env python3
"""
Lightweight SQLite CLI & Inspector
Use this if the 'sqlite3' Linux package is not installed.
Usage:
    python3 scripts/db_cli.py                        # Drops into interactive SQL shell
    python3 scripts/db_cli.py "SELECT * FROM ... "   # Runs query and displays formatted table
    python3 scripts/db_cli.py summary                # Shows table row counts
"""

import sys
import sqlite3
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(repo_root))

from config import DB_PATH

def print_table(columns, rows):
    if not rows:
        print("(0 rows returned)")
        return
    col_widths = [len(c) for c in columns]
    for r in rows:
        for i, val in enumerate(r):
            col_widths[i] = max(col_widths[i], len(str(val)))
    
    header = " | ".join(c.ljust(col_widths[i]) for i, c in enumerate(columns))
    sep = "-+-".join("-" * col_widths[i] for i in range(len(columns)))
    print(header)
    print(sep)
    for r in rows:
        print(" | ".join(str(val if val is not None else "NULL").ljust(col_widths[i]) for i, val in enumerate(r)))
    print(f"({len(rows)} row{'s' if len(rows) != 1 else ''})")

def show_summary(conn):
    cur = conn.cursor()
    cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")
    tables = [r[0] for r in cur.fetchall()]
    print(f"\nDatabase: {DB_PATH}\n")
    print("Table Name".ljust(25) + " | " + "Row Count")
    print("-" * 25 + "-+-" + "-" * 10)
    for t in tables:
        cur.execute(f"SELECT COUNT(*) FROM {t}")
        cnt = cur.fetchone()[0]
        print(t.ljust(25) + f" | {cnt}")
    print()

def main():
    conn = sqlite3.connect(DB_PATH)
    
    if len(sys.argv) > 1:
        arg = sys.argv[1].strip()
        if arg.lower() in ("summary", "status", "stats"):
            show_summary(conn)
            return
        
        # Execute query passed as CLI argument
        cur = conn.cursor()
        try:
            cur.execute(arg)
            if cur.description:
                cols = [d[0] for d in cur.description]
                rows = cur.fetchall()
                print_table(cols, rows)
            else:
                conn.commit()
                print(f"Executed successfully. Rows affected: {cur.rowcount}")
        except Exception as e:
            print(f"SQL Error: {e}")
        return

    # Interactive Prompt
    print(f"Connected to Expense Tracker SQLite DB: {DB_PATH}")
    print("Commands: '.tables', '.schema [table]', 'summary', or any SQL statement. Type 'exit' to quit.\n")
    cur = conn.cursor()

    while True:
        try:
            query = input("sqlite> ").strip()
            if not query:
                continue
            if query.lower() in ("exit", "quit", ".exit", ".quit", "q"):
                break
            if query.lower() == "summary":
                show_summary(conn)
                continue
            if query.lower() == ".tables":
                cur.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
                print("  ".join(r[0] for r in cur.fetchall()))
                continue
            if query.lower().startswith(".schema"):
                parts = query.split()
                if len(parts) > 1:
                    cur.execute("SELECT sql FROM sqlite_master WHERE name = ?", (parts[1],))
                else:
                    cur.execute("SELECT sql FROM sqlite_master WHERE sql IS NOT NULL")
                for r in cur.fetchall():
                    if r[0]:
                        print(r[0] + ";\n")
                continue

            cur.execute(query)
            if cur.description:
                cols = [d[0] for d in cur.description]
                rows = cur.fetchall()
                print_table(cols, rows)
            else:
                conn.commit()
                print(f"Query OK, {cur.rowcount} row(s) affected")
        except KeyboardInterrupt:
            print()
            break
        except Exception as err:
            print(f"Error: {err}")

    conn.close()

if __name__ == "__main__":
    main()
