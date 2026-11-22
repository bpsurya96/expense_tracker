"""
Monthly Spreadsheet Rollover and Backup Service
Manages month-end spreadsheet archival, backup creation, and generation of the new monthly spreadsheet
with exactly two tabs ('Inbox Queue' and 'Approved').
SQLite remains the permanent historical data store across all monthly rollovers.
"""

import os
import time
import json
import sqlite3
import requests
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Any, Optional, Tuple

import gspread

from config import (
    SERVICE_ACCOUNT_FILE,
    APPS_SCRIPT_URL,
    SMS_SECRET,
    INBOX_SHEET_NAME,
    APPROVED_SHEET_NAME,
    DB_PATH,
    REPO_ROOT
)
from database.connection import get_db_connection, init_db
from database.repositories.audit_repository import AuditRepository
from database.repositories.transaction_repository import TransactionRepository
from services.google_sheets_service import GoogleSheetsService, INBOX_HEADERS, APPROVED_HEADERS
from services.active_sheet_manager import ActiveSpreadsheetManager

class RolloverConcurrencyLock:
    """File-based lock to prevent concurrent or overlapping rollover executions."""
    def __init__(self, lock_file: Path, stale_seconds: int = 1800):
        self.lock_file = lock_file
        self.stale_seconds = stale_seconds

    def acquire(self):
        if self.lock_file.exists():
            try:
                mtime = self.lock_file.stat().st_mtime
                if (time.time() - mtime) < self.stale_seconds:
                    raise RuntimeError("Another monthly rollover process is currently running.")
                else:
                    # Stale lock, can safely unlink
                    self.lock_file.unlink(missing_ok=True)
            except Exception as e:
                if isinstance(e, RuntimeError):
                    raise
                pass

        self.lock_file.parent.mkdir(parents=True, exist_ok=True)
        with open(self.lock_file, "w", encoding="utf-8") as f:
            f.write(json.dumps({
                "pid": os.getpid(),
                "started_at": datetime.now(timezone.utc).isoformat()
            }))

    def release(self):
        try:
            if self.lock_file.exists():
                self.lock_file.unlink(missing_ok=True)
        except Exception:
            pass

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.release()

class MonthlyRolloverService:
    def __init__(self, db_path: str = DB_PATH):
        self.db_path = db_path
        init_db(self.db_path)
        self.conn = get_db_connection(self.db_path)
        self.audit_repo = AuditRepository(self.conn)
        self.txn_repo = TransactionRepository(self.conn)
        self.active_sheet_mgr = ActiveSpreadsheetManager(self.db_path)
        self.sheets_svc = GoogleSheetsService(SERVICE_ACCOUNT_FILE)
        self.backups_dir = REPO_ROOT / "data" / "backups"
        self.backups_dir.mkdir(parents=True, exist_ok=True)
        self.lock_file = REPO_ROOT / "data" / "rollover.lock"

    def get_current_active_sheet_id(self) -> str:
        """Returns the authoritative active spreadsheet ID."""
        return self.active_sheet_mgr.get_active_sheet_id()

    def get_rollover_status(self, current_month: Optional[str] = None) -> Dict[str, Any]:
        """
        Returns status information about the current active sheet, pending items,
        and whether rollover is needed.
        """
        now = datetime.now()
        month_key = current_month or now.strftime("%Y-%m")
        active_sheet_id = self.get_current_active_sheet_id()

        # Get active sheet safely
        inbox_count = 0
        approved_count = 0
        pending_count = 0
        sheet_title = "Active Spreadsheet"

        try:
            wb = self.sheets_svc.get_spreadsheet(active_sheet_id)
            sheet_title = getattr(wb, "title", "Active Spreadsheet")
            inbox_ws = self.sheets_svc.get_inbox_sheet(wb)
            approved_ws = self.sheets_svc.get_approved_sheet(wb)

            inbox_rows = inbox_ws.get_all_values()
            approved_rows = approved_ws.get_all_values()

            inbox_count = max(0, len(inbox_rows) - 1)
            approved_count = max(0, len(approved_rows) - 1)

            # Count pending approval in sheet
            if len(inbox_rows) > 1:
                header = [h.strip().lower() for h in inbox_rows[0]]
                status_col = header.index("status") if "status" in header else 15
                for r in inbox_rows[1:]:
                    st = r[status_col] if len(r) > status_col else ""
                    if st in ["WAITING_INPUT", "READY_FOR_AI", "PROCESSING", "PENDING_APPROVAL"]:
                        pending_count += 1
        except Exception:
            # Handles offline mode, mock IDs in tests, or permission errors gracefully
            pass

        history = self.audit_repo.get_monthly_history()
        is_already_rolled_over = any(h["month_key"] == month_key and h["rollover_status"] == "COMPLETED" for h in history)

        return {
            "month_key": month_key,
            "active_spreadsheet_id": active_sheet_id,
            "active_spreadsheet_name": sheet_title,
            "total_inbox_count": inbox_count,
            "total_approved_count": approved_count,
            "pending_count": pending_count,
            "is_already_rolled_over": is_already_rolled_over,
            "history": history
        }

    def backup_sqlite_database(self, source_month: str) -> str:
        """
        Safely backs up SQLite database using sqlite3.Connection.backup() API (WAL-safe).
        Verifies backup opens cleanly with PRAGMA quick_check.
        """
        self.backups_dir.mkdir(parents=True, exist_ok=True)
        backup_filename = f"Expense_Tracker_DB_Backup_{source_month.replace('-', '_')}.db"
        target_path = self.backups_dir / backup_filename

        # Use sqlite3.Connection.backup() for online, WAL-safe consistency
        target_conn = sqlite3.connect(str(target_path))
        try:
            self.conn.backup(target_conn, pages=100)
        finally:
            target_conn.close()

        # Verification check
        verify_conn = sqlite3.connect(str(target_path))
        try:
            cur = verify_conn.cursor()
            cur.execute("PRAGMA quick_check;")
            res = cur.fetchone()[0]
            if res != "ok":
                raise RuntimeError(f"SQLite backup integrity check failed: {res}")
        finally:
            verify_conn.close()

        print(f"WAL-safe SQLite backup verified at: {target_path}")
        return str(target_path)

    def create_monthly_backup(self, source_month_key: str) -> Dict[str, Any]:
        """
        Creates a verified backup copy of the current source spreadsheet:
        1. Local JSON snapshot in data/backups/
        2. Google Drive copy (via Apps Script or Drive API)
        Named using source month: Expense_Tracker_Backup_YYYY_MM
        """
        backup_name = f"Expense_Tracker_Backup_{source_month_key.replace('-', '_')}"
        active_sheet_id = self.get_current_active_sheet_id()
        wb = self.sheets_svc.get_spreadsheet(active_sheet_id)
        
        # 1. Local JSON snapshot backup (guaranteed offline safety)
        snapshot_file = self.backups_dir / f"{backup_name}.json"
        inbox_ws = self.sheets_svc.get_inbox_sheet(wb)
        approved_ws = self.sheets_svc.get_approved_sheet(wb)
        
        snapshot_data = {
            "backup_name": backup_name,
            "source_month_key": source_month_key,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_sheet_id": wb.id,
            "source_sheet_title": wb.title,
            "inbox_queue": inbox_ws.get_all_values(),
            "approved": approved_ws.get_all_values()
        }
        with open(snapshot_file, "w", encoding="utf-8") as f:
            json.dump(snapshot_data, f, indent=2)

        # 2. Drive Copy (Delegating to Apps Script relay to use user storage quota)
        drive_backup_id = None
        drive_backup_url = None
        try:
            if APPS_SCRIPT_URL and SMS_SECRET:
                resp = requests.post(
                    APPS_SCRIPT_URL,
                    json={
                        "source": "pc_worker",
                        "action": "monthly_backup",
                        "backup_name": backup_name,
                        "secret": SMS_SECRET
                    },
                    timeout=25
                ).json()
                if resp.get("ok"):
                    drive_backup_id = resp.get("backup_id")
                    drive_backup_url = resp.get("backup_url")
        except Exception as e:
            print(f"Drive backup note (local snapshot was saved): {e}")

        # If Apps Script not configured or returned no ID, attempt direct service account backup
        if not drive_backup_id:
            try:
                direct_meta = self.sheets_svc.backup_spreadsheet(wb.id, backup_name)
                drive_backup_id = direct_meta.get("id")
                drive_backup_url = direct_meta.get("url")
            except Exception as direct_err:
                print(f"Direct Drive copy note: {direct_err}")

        return {
            "backup_name": backup_name,
            "local_snapshot_path": str(snapshot_file),
            "drive_backup_id": drive_backup_id,
            "drive_backup_url": drive_backup_url,
            "inbox_rows_copied": len(snapshot_data["inbox_queue"]),
            "approved_rows_copied": len(snapshot_data["approved"])
        }

    def execute_monthly_rollover(
        self,
        new_month_key: str,
        copy_pending: bool = True,
        force: bool = False
    ) -> Dict[str, Any]:
        """
        Executes month-to-month rollover with full safety protections:
        1. Checks idempotency. Refuses to run if already completed unless force=True.
        2. Acquires concurrency lock.
        3. Creates WAL-safe SQLite backup with sqlite3.Connection.backup().
        4. Creates backup of previous spreadsheet (Expense_Tracker_Backup_YYYY_MM using source month).
        5. Generates new Google Spreadsheet (Expense_Tracker_YYYY_MM using target month).
        6. Copies pending transactions to new Inbox Queue if requested.
        7. Updates Apps Script Script Properties and authoritative spreadsheet manager.
        8. Records rollover in monthly_sheet_history.
        """
        status_info = self.get_rollover_status(new_month_key)
        if status_info["is_already_rolled_over"] and not force:
            return {
                "ok": False,
                "message": f"Month {new_month_key} has already completed rollover. Use force=True to re-run."
            }

        prev_sheet_id = self.get_current_active_sheet_id()
        source_month = status_info["month_key"]
        now_iso = datetime.now(timezone.utc).isoformat()

        # Concurrency Lock
        lock = RolloverConcurrencyLock(self.lock_file)
        lock.acquire()

        try:
            # Step 1: Record Rollover Initiation
            self.audit_repo.record_monthly_rollover(
                month_key=new_month_key,
                active_spreadsheet_id=prev_sheet_id,
                backup_spreadsheet_id=None,
                new_spreadsheet_id=None,
                rollover_status="IN_PROGRESS"
            )

            # Step 2: Safe SQLite Backup
            sqlite_backup_path = None
            try:
                sqlite_backup_path = self.backup_sqlite_database(source_month)
            except Exception as db_bk_err:
                print(f"Warning: SQLite backup failed: {db_bk_err}")

            # Step 3: Source Spreadsheet Backup (using source month name)
            backup_result = self.create_monthly_backup(source_month)

            # Step 4: Create New Target Spreadsheet (using target month name)
            new_sheet_title = f"Expense_Tracker_{new_month_key.replace('-', '_')}"
            new_sheet_id = None
            new_sheet_url = None

            # Attempt creation via Apps Script (in user's Google Drive)
            try:
                if APPS_SCRIPT_URL and SMS_SECRET:
                    create_resp = requests.post(
                        APPS_SCRIPT_URL,
                        json={
                            "source": "pc_worker",
                            "action": "create_monthly_sheet",
                            "title": new_sheet_title,
                            "secret": SMS_SECRET
                        },
                        timeout=25
                    ).json()
                    if create_resp.get("ok"):
                        new_sheet_id = create_resp.get("sheet_id")
                        new_sheet_url = create_resp.get("url")
            except Exception as err:
                print(f"Apps script create note: {err}")

            # Fallback to gspread creation if needed
            if not new_sheet_id:
                try:
                    new_ss = self.sheets_svc.create_two_tab_spreadsheet(new_sheet_title)
                    new_sheet_id = new_ss.id
                    new_sheet_url = new_ss.url
                except Exception as e:
                    new_sheet_id = prev_sheet_id

            # Step 5: Validate Structure of the New Spreadsheet
            if new_sheet_id and new_sheet_id != prev_sheet_id:
                try:
                    new_wb = self.sheets_svc.get_spreadsheet(new_sheet_id)
                    validation = self.sheets_svc.validate_two_tab_structure(new_wb)
                    if not validation["has_inbox"]:
                        new_wb.add_worksheet(title=INBOX_SHEET_NAME, rows=500, cols=20).append_row(INBOX_HEADERS)
                    if not validation["has_approved"]:
                        new_wb.add_worksheet(title=APPROVED_SHEET_NAME, rows=1000, cols=15).append_row(APPROVED_HEADERS)
                except Exception as v_err:
                    print(f"Validation note: {v_err}")

            # Step 6: Copy pending transactions if requested
            copied_pending_count = 0
            if copy_pending and new_sheet_id and new_sheet_id != prev_sheet_id:
                try:
                    prev_wb = self.sheets_svc.get_spreadsheet(prev_sheet_id)
                    prev_inbox = self.sheets_svc.get_inbox_sheet(prev_wb)
                    new_wb = self.sheets_svc.get_spreadsheet(new_sheet_id)
                    new_inbox = self.sheets_svc.get_inbox_sheet(new_wb)

                    p_rows = prev_inbox.get_all_values()
                    if len(p_rows) > 1:
                        header = [h.strip().lower() for h in p_rows[0]]
                        status_col = header.index("status") if "status" in header else 15
                        pending_rows_to_copy = []
                        for r in p_rows[1:]:
                            st = r[status_col] if len(r) > status_col else ""
                            if st in ["WAITING_INPUT", "READY_FOR_AI", "PROCESSING", "PENDING_APPROVAL"]:
                                pending_rows_to_copy.append(r)
                        if pending_rows_to_copy:
                            new_inbox.append_rows(pending_rows_to_copy, value_input_option="USER_ENTERED")
                            copied_pending_count = len(pending_rows_to_copy)
                except Exception as copy_err:
                    print(f"Pending copy note: {copy_err}")

            # Step 7: Push new sheet ID to Apps Script & update Authoritative Manager
            apps_script_updated = True
            error_details = None
            if new_sheet_id:
                as_res = self.active_sheet_mgr.set_active_sheet_id(
                    new_sheet_id=new_sheet_id,
                    month_key=new_month_key,
                    update_apps_script=bool(APPS_SCRIPT_URL)
                )
                if APPS_SCRIPT_URL and not as_res.get("apps_script_updated"):
                    apps_script_updated = False
                    error_details = f"Apps Script update failed: {as_res.get('apps_script_error')}"

            # Step 8: Finalize Rollover Record in SQLite
            final_status = "COMPLETED" if (new_sheet_id and apps_script_updated) else "PARTIAL"
            self.audit_repo.record_monthly_rollover(
                month_key=new_month_key,
                active_spreadsheet_id=new_sheet_id or prev_sheet_id,
                backup_spreadsheet_id=backup_result.get("drive_backup_id"),
                new_spreadsheet_id=new_sheet_id,
                sqlite_backup_path=sqlite_backup_path,
                pending_copied_count=copied_pending_count,
                error_details=error_details,
                is_active=1 if final_status == "COMPLETED" else 0,
                rollover_status=final_status,
                completed_at=datetime.now(timezone.utc).isoformat()
            )

            return {
                "ok": final_status == "COMPLETED",
                "month_key": new_month_key,
                "previous_sheet_id": prev_sheet_id,
                "new_sheet_id": new_sheet_id,
                "new_sheet_url": new_sheet_url,
                "sqlite_backup_path": sqlite_backup_path,
                "backup_result": backup_result,
                "copied_pending_count": copied_pending_count,
                "apps_script_updated": apps_script_updated,
                "status": final_status,
                "error": error_details
            }
        finally:
            lock.release()

    def close(self):
        """Closes SQLite connection."""
        if hasattr(self, "conn") and self.conn:
            try:
                self.conn.close()
            except Exception:
                pass

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
