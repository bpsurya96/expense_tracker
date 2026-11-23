#!/usr/bin/env python3
"""
Monthly Backup CLI Runner
Provides a command-line interface for manual and automated monthly backups.

Usage Examples:
    # 1. Manual backup (creates backups, leaves sheets untouched):
    python3 scripts/monthly_backup_cli.py

    # 2. Manual backup with operational sheet clearance (prompts for confirmation):
    python3 scripts/monthly_backup_cli.py --clear

    # 3. Automated mode (scheduled cron/systemd job: detects month, backs up, verifies, clears, notifies Telegram):
    python3 scripts/monthly_backup_cli.py --auto

    # 4. Specific month with local-only backup (no Drive upload):
    python3 scripts/monthly_backup_cli.py --month 2026-11 --no-drive
"""

import sys
import argparse
from pathlib import Path

# Add project root to sys.path
repo_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(repo_root))

from services.monthly_backup_orchestrator import MonthlyBackupOrchestrator


def main():
    parser = argparse.ArgumentParser(description="Expense Tracker Monthly Backup CLI")
    parser.add_argument(
        "--month",
        type=str,
        default=None,
        help="Target month in YYYY-MM format (defaults to auto-detected period)"
    )
    parser.add_argument(
        "--clear",
        action="store_true",
        help="Clear operational Google Sheets (Approved tab + completed Inbox rows) after successful backup"
    )
    parser.add_argument(
        "--yes", "-y",
        action="store_true",
        help="Skip interactive confirmation prompt when --clear is specified"
    )
    parser.add_argument(
        "--auto",
        action="store_true",
        help="Automated mode: detects month, uploads to Drive, validates, clears sheets, and sends Telegram alert"
    )
    parser.add_argument(
        "--no-drive",
        action="store_true",
        help="Disable uploading backups to Google Drive (local snapshots only)"
    )
    parser.add_argument(
        "--no-telegram",
        action="store_true",
        help="Disable Telegram alerts"
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Force backup execution even if already completed"
    )

    args = parser.parse_args()

    orchestrator = MonthlyBackupOrchestrator()

    month_key = args.month or orchestrator.get_default_backup_month()
    clear_sheets = False
    upload_to_drive = not args.no_drive
    notify_telegram = not args.no_telegram

    if args.auto:
        clear_sheets = True
        upload_to_drive = True
        notify_telegram = True
    elif args.clear:
        if args.yes:
            clear_sheets = True
        else:
            print("\n" + "=" * 65)
            print("⚠️  OPERATIONAL SHEET CLEARING REQUESTED")
            print("=" * 65)
            print(f"Target Month: {month_key}")
            print("This will:")
            print("  1. Create full backups of Google Sheets, SQLite DB, and Bill Images.")
            print("  2. Verify all backups pass integrity checks.")
            print("  3. Clear all expense rows from the 'Approved' tab (preserving headers).")
            print("  4. Clear completed rows from 'Inbox Queue' (preserving in-flight items).")
            print("=" * 65)
            try:
                resp = input("Are you sure you want to proceed with clearing operational sheets? [y/N]: ").strip()
                if resp.lower() in ["y", "yes"]:
                    clear_sheets = True
                else:
                    print("Operational sheet clearing cancelled by user. Backups will proceed safely without clearing.")
                    clear_sheets = False
            except (KeyboardInterrupt, EOFError):
                print("\nAborted.")
                sys.exit(0)

    print("\n" + "=" * 65)
    print(f"🚀 Starting Monthly Backup for: {month_key}")
    print(f"   • Clear operational sheets: {clear_sheets}")
    print(f"   • Upload to Google Drive:   {upload_to_drive}")
    print(f"   • Notify Telegram:          {notify_telegram}")
    print("=" * 65 + "\n")

    try:
        report = orchestrator.run_backup(
            month_key=month_key,
            clear_sheets=clear_sheets,
            upload_to_drive=upload_to_drive,
            force=args.force,
            notify_telegram=notify_telegram
        )

        print("\n" + "=" * 65)
        if report.get("ok"):
            print("🎉 MONTHLY BACKUP COMPLETED SUCCESSFULLY")
        else:
            print("❌ MONTHLY BACKUP FAILED")
        print("=" * 65)

        sheet = report.get("spreadsheet_backup", {})
        db = report.get("sqlite_backup", {})
        bills = report.get("bills_backup", {})

        print(f"\n1. Google Spreadsheet Backup:")
        print(f"   • Status:      {'✅ OK' if sheet.get('ok') else '❌ FAILED'}")
        print(f"   • Local JSON:  {sheet.get('local_snapshot_path')}")
        print(f"   • Drive ID:    {sheet.get('drive_backup_id') or 'N/A'}")
        print(f"   • Rows Copied: Approved ({sheet.get('approved_rows_copied', 0)}), Inbox ({sheet.get('inbox_rows_copied', 0)})")

        print(f"\n2. SQLite Database Backup:")
        print(f"   • Status:      {'✅ OK' if db.get('ok') else '❌ FAILED'}")
        print(f"   • Local DB:    {db.get('backup_path')}")
        print(f"   • Size:        {round(db.get('file_size_bytes', 0) / 1024, 1)} KB")
        print(f"   • SHA-256:     {db.get('sha256')}")
        print(f"   • quick_check: {db.get('quick_check')}")
        print(f"   • Drive ID:    {db.get('drive_file_id') or 'N/A'}")

        print(f"\n3. Monthly Bills Archive:")
        print(f"   • Status:      {'✅ OK' if bills.get('ok') else '❌ FAILED'}")
        print(f"   • Local ZIP:   {bills.get('archive_path')}")
        print(f"   • Member Count:{bills.get('member_count', 0)}")
        print(f"   • Archived:    {bills.get('archived_bill_count', 0)} of {bills.get('expected_bill_count', 0)} bills")
        print(f"   • CRC32 Check: {bills.get('testzip_result')}")
        print(f"   • Drive ID:    {bills.get('drive_file_id') or 'N/A'}")

        clear = report.get("clear_result")
        if clear:
            print(f"\n4. Operational Sheet Cleansing:")
            print(f"   • Approved Rows Cleared:  {clear.get('approved_rows_cleared', 0)}")
            print(f"   • Inbox Completed Cleared:{clear.get('inbox_completed_cleared', 0)}")
            print(f"   • Inbox Pending Retained: {clear.get('inbox_pending_retained', 0)}")
        else:
            print(f"\n4. Operational Sheet Cleansing: Untouched (not cleared)")

        if report.get("validation_errors"):
            print(f"\n⚠️  Validation Errors:")
            for err in report["validation_errors"]:
                print(f"   • {err}")

        print("=" * 65 + "\n")
        sys.exit(0 if report.get("ok") else 1)

    finally:
        orchestrator.close()


if __name__ == "__main__":
    main()
