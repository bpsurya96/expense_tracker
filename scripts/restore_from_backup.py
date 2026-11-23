#!/usr/bin/env python3
"""
Expense Tracker Disaster Recovery & Restore Utility
Restores application data from verified monthly backups:
1. SQLite Database: Restores permanent database from WAL-safe backup with pre-flight quick_check and SHA-256 verification.
2. Google Sheets: Restores 'Approved' and/or 'Inbox Queue' operational rows from local JSON snapshots.
3. Monthly Bills: Unpacks and verifies receipt image archives with manifest.json audit trail.

Usage Examples:
    # 1. Restore SQLite database from a monthly backup:
    python3 scripts/restore_from_backup.py --month 2026-11 --target db

    # 2. Restore Google Sheets 'Approved' ledger from JSON snapshot:
    python3 scripts/restore_from_backup.py --month 2026-11 --target sheets

    # 3. Unpack and restore monthly receipt images:
    python3 scripts/restore_from_backup.py --month 2026-11 --target bills

    # 4. Dry-run inspection (validates backup integrity without mutating state):
    python3 scripts/restore_from_backup.py --month 2026-11 --target all --dry-run
"""

import os
import sys
import json
import shutil
import sqlite3
import zipfile
import argparse
from pathlib import Path
from datetime import datetime, timezone
from typing import Dict, Any, Optional

# Add project root to sys.path
repo_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(repo_root))

from config import DB_PATH, REPO_ROOT, SERVICE_ACCOUNT_FILE
from database.connection import get_db_connection
from services.google_sheets_service import GoogleSheetsService, APPROVED_HEADERS, INBOX_HEADERS
from services.active_sheet_manager import ActiveSpreadsheetManager
from services.monthly_backup_service import compute_sha256


class BackupRestorer:
    def __init__(
        self,
        db_path: str = DB_PATH,
        service_account_file: str = SERVICE_ACCOUNT_FILE
    ):
        self.db_path = Path(db_path)
        self.service_account_file = service_account_file
        self.backups_dir = REPO_ROOT / "data" / "backups"
        self.sheets_svc = GoogleSheetsService(self.service_account_file)
        self.active_sheet_mgr = ActiveSpreadsheetManager(str(self.db_path))

    # ── 1. Restore SQLite Database ──────────────────────────────────────────
    def restore_sqlite_database(
        self,
        month_key: str,
        backup_file: Optional[Path] = None,
        dry_run: bool = False
    ) -> Dict[str, Any]:
        """
        Restores the permanent SQLite database from a monthly WAL-safe backup:
        1. Verifies integrity of the backup database with PRAGMA quick_check.
        2. Validates SHA-256 checksum if a companion .sha256 file exists.
        3. Creates a pre-restore safety copy of the current active database.
        4. Restores database cleanly using online conn.backup() or atomic file copy.
        """
        fn = f"Expense_Tracker_DB_Backup_{month_key.replace('-', '_')}.db"
        source_backup = backup_file or (self.backups_dir / fn)

        if not source_backup.exists():
            return {
                "ok": False,
                "error": f"Backup file not found: {source_backup}",
                "target": "db"
            }

        # 1. Integrity check on backup file
        quick_check_res = "error"
        chk_conn = sqlite3.connect(str(source_backup))
        table_counts: Dict[str, int] = {}
        try:
            cur = chk_conn.cursor()
            cur.execute("PRAGMA quick_check;")
            quick_check_res = cur.fetchone()[0]

            cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';")
            tables = [r[0] for r in cur.fetchall()]
            for t in tables:
                cur.execute(f"SELECT COUNT(*) FROM {t};")
                table_counts[t] = cur.fetchone()[0]
        finally:
            chk_conn.close()

        if quick_check_res != "ok":
            return {
                "ok": False,
                "error": f"Backup file failed PRAGMA quick_check: {quick_check_res}",
                "target": "db"
            }

        # 2. Checksum validation
        sha256_val = compute_sha256(source_backup)
        companion_sha = self.backups_dir / f"{source_backup.name}.sha256"
        checksum_verified = True
        if companion_sha.exists():
            expected_sha = companion_sha.read_text(encoding="utf-8").split()[0].strip()
            if sha256_val.lower() != expected_sha.lower():
                return {
                    "ok": False,
                    "error": f"SHA-256 checksum mismatch: computed {sha256_val} vs expected {expected_sha}",
                    "target": "db"
                }

        if dry_run:
            return {
                "ok": True,
                "dry_run": True,
                "backup_file": str(source_backup),
                "file_size_bytes": source_backup.stat().st_size,
                "sha256": sha256_val,
                "quick_check": quick_check_res,
                "table_counts": table_counts,
                "target": "db"
            }

        # 3. Create pre-restore safety copy of current active database
        now_ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        safety_copy = self.db_path.parent / f"{self.db_path.name}.pre_restore_{now_ts}"
        if self.db_path.exists():
            shutil.copy2(self.db_path, safety_copy)

        # 4. Perform atomic restore using WAL-safe connection backup
        target_conn = sqlite3.connect(str(self.db_path))
        src_conn = sqlite3.connect(str(source_backup))
        try:
            src_conn.backup(target_conn, pages=100)
        finally:
            src_conn.close()
            target_conn.close()

        # 5. Verify restored database
        post_check = "error"
        post_conn = sqlite3.connect(str(self.db_path))
        try:
            cur = post_conn.cursor()
            cur.execute("PRAGMA quick_check;")
            post_check = cur.fetchone()[0]
        finally:
            post_conn.close()

        return {
            "ok": post_check == "ok",
            "dry_run": False,
            "backup_file": str(source_backup),
            "safety_copy": str(safety_copy),
            "sha256": sha256_val,
            "quick_check": post_check,
            "table_counts": table_counts,
            "target": "db"
        }

    # ── 2. Restore Google Sheets ────────────────────────────────────────────
    def restore_spreadsheet(
        self,
        month_key: str,
        sheet_id: Optional[str] = None,
        snapshot_file: Optional[Path] = None,
        restore_approved: bool = True,
        restore_inbox: bool = False,
        dry_run: bool = False
    ) -> Dict[str, Any]:
        """
        Restores operational Google Sheets data from local JSON snapshot:
        1. Reads Expense_Tracker_Backup_YYYY_MM.json.
        2. Validates structure and row counts.
        3. Appends/repopulates Approved ledger rows and/or Inbox Queue rows.
        """
        fn = f"Expense_Tracker_Spreadsheet_Backup_{month_key.replace('-', '_')}.json"
        source_snapshot = snapshot_file or (self.backups_dir / fn)

        if not source_snapshot.exists():
            # Try legacy naming
            legacy_fn = f"Expense_Tracker_Backup_{month_key.replace('-', '_')}.json"
            source_snapshot = self.backups_dir / legacy_fn

        if not source_snapshot.exists():
            return {
                "ok": False,
                "error": f"Snapshot file not found: {source_snapshot}",
                "target": "sheets"
            }

        with open(source_snapshot, "r", encoding="utf-8") as f:
            data = json.load(f)

        approved_rows = data.get("approved", [])
        inbox_rows = data.get("inbox_queue", [])

        if dry_run:
            return {
                "ok": True,
                "dry_run": True,
                "snapshot_file": str(source_snapshot),
                "month_key": data.get("month_key", month_key),
                "approved_data_rows": max(0, len(approved_rows) - 1),
                "inbox_data_rows": max(0, len(inbox_rows) - 1),
                "target": "sheets"
            }

        target_sheet_id = sheet_id or self.active_sheet_mgr.get_active_sheet_id()
        wb = self.sheets_svc.get_spreadsheet(target_sheet_id)

        approved_restored = 0
        inbox_restored = 0

        # 1. Restore Approved rows
        if restore_approved and len(approved_rows) > 1:
            app_ws = self.sheets_svc.get_approved_sheet(wb)
            existing_vals = app_ws.get_all_values()
            existing_ids = {r[0] for r in existing_vals[1:] if len(r) > 0 and r[0]}

            rows_to_insert = []
            for r in approved_rows[1:]:
                if len(r) > 0 and r[0] and r[0] not in existing_ids:
                    rows_to_insert.append(r)

            if rows_to_insert:
                app_ws.append_rows(rows_to_insert, value_input_option="USER_ENTERED")
                approved_restored = len(rows_to_insert)

        # 2. Restore Inbox Queue rows
        if restore_inbox and len(inbox_rows) > 1:
            inbox_ws = self.sheets_svc.get_inbox_sheet(wb)
            existing_vals = inbox_ws.get_all_values()
            existing_ids = {r[0] for r in existing_vals[1:] if len(r) > 0 and r[0]}

            inbox_to_insert = []
            for r in inbox_rows[1:]:
                if len(r) > 0 and r[0] and r[0] not in existing_ids:
                    inbox_to_insert.append(r)

            if inbox_to_insert:
                inbox_ws.append_rows(inbox_to_insert, value_input_option="USER_ENTERED")
                inbox_restored = len(inbox_to_insert)

        return {
            "ok": True,
            "dry_run": False,
            "sheet_id": target_sheet_id,
            "snapshot_file": str(source_snapshot),
            "approved_rows_restored": approved_restored,
            "inbox_rows_restored": inbox_restored,
            "target": "sheets"
        }

    # ── 3. Restore Monthly Bills ZIP ────────────────────────────────────────
    def restore_monthly_bills(
        self,
        month_key: str,
        zip_file: Optional[Path] = None,
        extract_to: Optional[Path] = None,
        dry_run: bool = False
    ) -> Dict[str, Any]:
        """
        Unpacks and verifies monthly bills from ZIP archive:
        1. Verifies CRC32 integrity with testzip().
        2. Inspects internal manifest.json.
        3. Extracts receipt images into data/restored_bills/YYYY_MM/.
        """
        fn = f"Expense_Tracker_Bills_Backup_{month_key.replace('-', '_')}.zip"
        source_zip = zip_file or (self.backups_dir / fn)

        if not source_zip.exists():
            return {
                "ok": False,
                "error": f"Bill archive not found: {source_zip}",
                "target": "bills"
            }

        # 1. Test ZIP integrity
        with zipfile.ZipFile(source_zip, "r") as zf:
            bad_file = zf.testzip()
            members = zf.namelist()
            manifest_data = {}
            if "manifest.json" in members:
                manifest_data = json.loads(zf.read("manifest.json").decode("utf-8"))

        if bad_file is not None:
            return {
                "ok": False,
                "error": f"Corrupted ZIP archive member: {bad_file}",
                "target": "bills"
            }

        dest_dir = extract_to or (REPO_ROOT / "data" / "restored_bills" / month_key.replace("-", "_"))

        if dry_run:
            return {
                "ok": True,
                "dry_run": True,
                "zip_file": str(source_zip),
                "member_count": len(members),
                "receipt_files": [m for m in members if m != "manifest.json"],
                "manifest": manifest_data,
                "target": "bills"
            }

        # Extract
        dest_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(source_zip, "r") as zf:
            zf.extractall(dest_dir)

        return {
            "ok": True,
            "dry_run": False,
            "zip_file": str(source_zip),
            "extracted_to": str(dest_dir),
            "member_count": len(members),
            "receipt_count": len([m for m in members if m != "manifest.json"]),
            "manifest": manifest_data,
            "target": "bills"
        }


def main():
    parser = argparse.ArgumentParser(description="Expense Tracker Disaster Recovery & Restore Utility")
    parser.add_argument(
        "--month",
        type=str,
        required=True,
        help="Target backup month in YYYY-MM format (e.g. 2026-11)"
    )
    parser.add_argument(
        "--target",
        choices=["db", "sheets", "bills", "all"],
        default="all",
        help="Which component to restore: 'db', 'sheets', 'bills', or 'all'"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Inspect and validate backup integrity without modifying database or sheets"
    )
    parser.add_argument(
        "--yes", "-y",
        action="store_true",
        help="Skip interactive confirmation prompt"
    )
    parser.add_argument(
        "--restore-inbox",
        action="store_true",
        help="When restoring sheets, also restore Inbox Queue rows (default: Approved rows only)"
    )

    args = parser.parse_args()

    print("\n" + "=" * 65)
    print(f"🛠️  EXPENSE TRACKER DISASTER RECOVERY & RESTORE")
    print(f"   • Month Key: {args.month}")
    print(f"   • Target:    {args.target.upper()}")
    print(f"   • Mode:      {'DRY RUN (Read-Only)' if args.dry_run else 'LIVE RESTORE'}")
    print("=" * 65)

    if not args.dry_run and not args.yes:
        print("\n⚠️  WARNING: You are about to perform a LIVE restore operation.")
        if args.target in ["db", "all"]:
            print("  • SQLite database will be restored from backup (a safety copy of current DB will be made).")
        if args.target in ["sheets", "all"]:
            print("  • Google Sheets Approved ledger will be repopulated from backup snapshot.")
        resp = input("\nDo you want to proceed with restore? [y/N]: ").strip()
        if resp.lower() not in ["y", "yes"]:
            print("Restore cancelled by user.")
            sys.exit(0)

    restorer = BackupRestorer()

    # 1. Restore Database
    if args.target in ["db", "all"]:
        print(f"\n[1/3] Restoring SQLite Database for {args.month}...")
        db_res = restorer.restore_sqlite_database(args.month, dry_run=args.dry_run)
        if db_res["ok"]:
            print(f"  ✅ SQLite DB {'validated' if args.dry_run else 'restored'} successfully!")
            print(f"     • quick_check: {db_res.get('quick_check')}")
            print(f"     • SHA-256:     {db_res.get('sha256')}")
            if not args.dry_run:
                print(f"     • Safety Copy: {db_res.get('safety_copy')}")
            print(f"     • Row Counts:  {db_res.get('table_counts')}")
        else:
            print(f"  ❌ SQLite restore failed: {db_res.get('error')}")

    # 2. Restore Google Sheets
    if args.target in ["sheets", "all"]:
        print(f"\n[2/3] Restoring Google Sheets for {args.month}...")
        sheet_res = restorer.restore_spreadsheet(
            args.month,
            restore_approved=True,
            restore_inbox=args.restore_inbox,
            dry_run=args.dry_run
        )
        if sheet_res["ok"]:
            print(f"  ✅ Google Sheets {'validated' if args.dry_run else 'restored'} successfully!")
            if not args.dry_run:
                print(f"     • Approved rows restored: {sheet_res.get('approved_rows_restored')}")
                print(f"     • Inbox rows restored:    {sheet_res.get('inbox_rows_restored')}")
            else:
                print(f"     • Approved rows in backup: {sheet_res.get('approved_data_rows')}")
                print(f"     • Inbox rows in backup:    {sheet_res.get('inbox_data_rows')}")
        else:
            print(f"  ❌ Sheets restore failed: {sheet_res.get('error')}")

    # 3. Restore Monthly Bills
    if args.target in ["bills", "all"]:
        print(f"\n[3/3] Restoring Monthly Bills ZIP for {args.month}...")
        bills_res = restorer.restore_monthly_bills(args.month, dry_run=args.dry_run)
        if bills_res["ok"]:
            print(f"  ✅ Monthly bills {'validated' if args.dry_run else 'unpacked'} successfully!")
            print(f"     • Member count: {bills_res.get('member_count')}")
            if not args.dry_run:
                print(f"     • Extracted to: {bills_res.get('extracted_to')}")
        else:
            print(f"  ❌ Bills restore failed: {bills_res.get('error')}")

    print("\n" + "=" * 65)
    print("Recovery procedure complete.")
    print("=" * 65 + "\n")


if __name__ == "__main__":
    main()
