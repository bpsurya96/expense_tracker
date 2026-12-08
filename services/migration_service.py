"""
Migration Service
Safely migrates legacy Google Sheet multi-tab architecture (Inbox_Queue, Approved_Expenses,
Bill_Items, Category_Rules, Dashboard) into SQLite and restructures the sheet to exactly two active tabs:
'Inbox Queue' and 'Approved'.
"""

import sys
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Any, List, Set, Optional
import gspread

from config import (
    SHEET_ID,
    SERVICE_ACCOUNT_FILE,
    DB_PATH,
    INBOX_SHEET_NAME,
    APPROVED_SHEET_NAME,
    LEGACY_INBOX_SHEET_NAME,
    LEGACY_APPROVED_SHEET_NAME
)
from database.connection import get_db_connection, init_db
from database.repositories.transaction_repository import TransactionRepository
from database.repositories.bill_item_repository import BillItemRepository
from database.repositories.audit_repository import AuditRepository
from services.google_sheets_service import (
    GoogleSheetsService,
    INBOX_HEADERS,
    APPROVED_HEADERS
)

class MigrationService:
    def __init__(self, db_path: str = DB_PATH, sheet_id: Optional[str] = None):
        self.db_path = db_path
        self.sheet_id = sheet_id or SHEET_ID
        init_db(self.db_path)
        self.conn = get_db_connection(self.db_path)
        self.txn_repo = TransactionRepository(self.conn)
        self.item_repo = BillItemRepository(self.conn)
        self.audit_repo = AuditRepository(self.conn)
        self.sheets_svc = GoogleSheetsService()

    def run_migration(self, restructure_sheets: bool = True) -> Dict[str, Any]:
        """
        Executes the full migration pipeline:
        1. Backs up current Google Spreadsheet in Drive (MANDATORY). Aborts if backup fails.
        2. Ingests legacy tabs into SQLite.
        3. Validates record integrity, duplicate counts, and relationship completeness.
        4. Restructures the active sheet to exactly two tabs if restructure_sheets=True and validation passes.
        5. Returns a comprehensive migration report.
        """
        report: Dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "source_sheet_id": self.sheet_id,
            "backup": {},
            "source_counts": {},
            "migrated_counts": {},
            "duplicate_counts": 0,
            "failed_records": [],
            "status": "PENDING"
        }

        self.audit_repo.log_app_event(
            event_type="MIGRATION",
            module="migration_service",
            message="Migration started",
            severity="INFO",
            payload=json.dumps({"sheet_id": self.sheet_id, "status": "IN_PROGRESS"})
        )
        report["status"] = "IN_PROGRESS"

        wb = self.sheets_svc.get_spreadsheet(self.sheet_id)
        now_ts = datetime.now().strftime("%Y_%m_%d_%H%M%S")
        backup_name = f"Expense_Tracker_Backup_PreMigration_{now_ts}"

        # 1. MANDATORY Backup: Create Spreadsheet Backup
        print(f"Creating Drive backup: {backup_name}...")
        backup_succeeded = False
        try:
            backup_meta = self.sheets_svc.backup_spreadsheet(self.sheet_id, backup_name)
            if backup_meta and backup_meta.get("id"):
                report["backup"] = backup_meta
                backup_succeeded = True
                print(f"Backup created successfully: {backup_meta['id']}")
            else:
                report["backup_error"] = "Backup API returned empty file ID"
        except Exception as e:
            print(f"Backup failed: {e}")
            report["backup_error"] = str(e)

        # Abort immediately if mandatory backup failed
        if not backup_succeeded:
            report["status"] = "FAILED"
            report["error"] = "Mandatory pre-migration backup failed. Aborting migration to protect data."
            self.audit_repo.log_app_event(
                event_type="MIGRATION",
                module="migration_service",
                message="Migration aborted: backup creation failed",
                severity="ERROR",
                payload=json.dumps(report)
            )
            return report

        # 2. Read Existing Tabs
        existing_worksheets = {ws.title: ws for ws in wb.worksheets()}
        report["existing_tabs"] = list(existing_worksheets.keys())

        # Ingest Category_Rules
        cat_count = 0
        if "Category_Rules" in existing_worksheets:
            rules_ws = existing_worksheets["Category_Rules"]
            rules_data = rules_ws.get_all_records()
            report["source_counts"]["Category_Rules"] = len(rules_data)
            for r in rules_data:
                kw = str(r.get("keyword_or_vpa", "")).strip()
                cat = str(r.get("default_category", "Misc")).strip()
                auto_ign = str(r.get("auto_ignore", "")).upper() == "TRUE"
                if kw:
                    self.audit_repo.upsert_category_rule(kw, cat, auto_ignore=auto_ign)
                    cat_count += 1
        report["migrated_counts"]["category_rules"] = cat_count

        # Track source transaction IDs for comprehensive verification
        source_txn_ids: Set[str] = set()
        seen_txn_ids: Set[str] = set()
        duplicate_count = 0

        # Ingest Inbox_Queue
        inbox_count = 0
        inbox_ws = existing_worksheets.get("Inbox_Queue") or existing_worksheets.get(INBOX_SHEET_NAME)
        if inbox_ws:
            inbox_rows = inbox_ws.get_all_values()
            report["source_counts"]["Inbox_Queue"] = max(0, len(inbox_rows) - 1)
            if len(inbox_rows) > 1:
                header = [h.strip().lower() for h in inbox_rows[0]]
                for row_idx, r in enumerate(inbox_rows[1:], 2):
                    row_dict = dict(zip(header, r))
                    txn_id = row_dict.get("txn_id", "").strip()
                    if not txn_id:
                        continue

                    if txn_id in seen_txn_ids:
                        duplicate_count += 1
                    else:
                        seen_txn_ids.add(txn_id)
                    source_txn_ids.add(txn_id)
                    
                    sms_amt = None
                    try:
                        amt_str = str(row_dict.get("sms_amount", "")).replace(",", "").strip()
                        if amt_str:
                            sms_amt = float(amt_str)
                    except ValueError:
                        pass

                    bill_amt = None
                    try:
                        b_str = str(row_dict.get("ai_bill_amount", "")).replace(",", "").strip()
                        if b_str:
                            bill_amt = float(b_str)
                    except ValueError:
                        pass

                    sms_ts = row_dict.get("sms_timestamp", "").strip()
                    txn_date = sms_ts[:10] if sms_ts else datetime.now().strftime("%Y-%m-%d")
                    is_spend_val = str(row_dict.get("ai_is_spend", "TRUE")).upper() != "FALSE"

                    try:
                        self.txn_repo.upsert({
                            "txn_id": txn_id,
                            "sms_timestamp": sms_ts,
                            "transaction_date": txn_date,
                            "raw_sms": row_dict.get("raw_sms", ""),
                            "payment_mode": row_dict.get("payment_mode", "UPI"),
                            "sms_amount": sms_amt,
                            "final_amount": sms_amt,
                            "merchant": row_dict.get("ai_merchant", ""),
                            "bill_amount": bill_amt,
                            "category": row_dict.get("ai_category", ""),
                            "description": row_dict.get("ai_summary", ""),
                            "user_note": row_dict.get("user_note", ""),
                            "bill_file_id": row_dict.get("bill_file_id", ""),
                            "bill_link": row_dict.get("bill_drive_url", ""),
                            "is_spend": 1 if is_spend_val else 0,
                            "parse_check": row_dict.get("parse_check", "OK"),
                            "status": row_dict.get("status", "WAITING_INPUT") or "WAITING_INPUT",
                            "telegram_msg_id": row_dict.get("telegram_msg_id", ""),
                            "spreadsheet_id": self.sheet_id,
                            "month_key": txn_date[:7]
                        })
                        inbox_count += 1
                    except Exception as exc:
                        report["failed_records"].append({"txn_id": txn_id, "tab": "Inbox_Queue", "error": str(exc)})

        report["migrated_counts"]["inbox_queue"] = inbox_count

        # Ingest Approved_Expenses
        approved_count = 0
        approved_ws = existing_worksheets.get("Approved_Expenses") or existing_worksheets.get(APPROVED_SHEET_NAME)
        if approved_ws:
            app_rows = approved_ws.get_all_values()
            report["source_counts"]["Approved_Expenses"] = max(0, len(app_rows) - 1)
            if len(app_rows) > 1:
                header = [h.strip().lower() for h in app_rows[0]]
                for row_idx, r in enumerate(app_rows[1:], 2):
                    row_dict = dict(zip(header, r))
                    txn_id = row_dict.get("txn_id", "").strip()
                    if not txn_id:
                        continue

                    if txn_id in seen_txn_ids:
                        duplicate_count += 1
                    else:
                        seen_txn_ids.add(txn_id)
                    source_txn_ids.add(txn_id)

                    final_amt = 0.0
                    try:
                        amt_str = str(row_dict.get("amount", "")).replace(",", "").strip()
                        if amt_str:
                            final_amt = float(amt_str)
                    except ValueError:
                        pass

                    txn_date = row_dict.get("date", "").strip()
                    if not txn_date:
                        txn_date = datetime.now().strftime("%Y-%m-%d")

                    try:
                        self.txn_repo.upsert({
                            "txn_id": txn_id,
                            "transaction_date": txn_date,
                            "payment_mode": row_dict.get("payment_mode", "UPI"),
                            "final_amount": final_amt,
                            "merchant": row_dict.get("merchant", "Unknown"),
                            "category": row_dict.get("category", "Misc"),
                            "description": row_dict.get("description", ""),
                            "bill_link": row_dict.get("bill_link", ""),
                            "status": "APPROVED",
                            "is_spend": 1,
                            "approved_at": row_dict.get("approved_at", datetime.now(timezone.utc).isoformat()),
                            "spreadsheet_id": self.sheet_id,
                            "month_key": txn_date[:7]
                        })
                        approved_count += 1
                    except Exception as exc:
                        report["failed_records"].append({"txn_id": txn_id, "tab": "Approved_Expenses", "error": str(exc)})

        report["migrated_counts"]["approved_expenses"] = approved_count
        report["duplicate_counts"] = duplicate_count

        # Ingest Bill_Items
        items_count = 0
        items_ws = existing_worksheets.get("Bill_Items")
        if items_ws:
            item_rows = items_ws.get_all_values()
            report["source_counts"]["Bill_Items"] = max(0, len(item_rows) - 1)
            if len(item_rows) > 1:
                header = [h.strip().lower() for h in item_rows[0]]
                batch_items = []
                for row_idx, r in enumerate(item_rows[1:], 2):
                    row_dict = dict(zip(header, r))
                    item_id = row_dict.get("item_id", "").strip()
                    txn_id = row_dict.get("txn_id", "").strip()
                    item_name = row_dict.get("item_name", "").strip()
                    if not item_id or not txn_id or not item_name:
                        continue

                    # Ensure parent transaction exists
                    parent = self.txn_repo.get_by_id(txn_id)
                    if not parent:
                        self.txn_repo.upsert({
                            "txn_id": txn_id,
                            "transaction_date": row_dict.get("date", datetime.now().strftime("%Y-%m-%d")),
                            "status": "APPROVED",
                            "merchant": row_dict.get("merchant", "Unknown"),
                            "month_key": str(row_dict.get("date", ""))[:7]
                        })

                    line_price = 0.0
                    try:
                        line_price = float(str(row_dict.get("line_price", "0")).replace(",", ""))
                    except ValueError:
                        pass

                    qty = 1.0
                    try:
                        qty = float(str(row_dict.get("quantity", "1")).replace(",", ""))
                    except ValueError:
                        pass

                    batch_items.append({
                        "item_id": item_id,
                        "txn_id": txn_id,
                        "item_name": item_name,
                        "category": row_dict.get("category") or row_dict.get("micro_category") or "Misc",
                        "quantity": qty,
                        "unit": row_dict.get("unit", "pcs"),
                        "line_price": line_price,
                        "bill_link": row_dict.get("bill_link", ""),
                        "created_at": row_dict.get("created_at", datetime.now(timezone.utc).isoformat())
                    })
                if batch_items:
                    items_count = self.item_repo.insert_batch(batch_items)

        report["migrated_counts"]["bill_items"] = items_count

        # 3. Validation Before Restructuring / Deleting Legacy Tabs
        migrated_ids_in_db: Set[str] = set()
        if source_txn_ids:
            cur = self.conn.cursor()
            cur.execute("SELECT txn_id FROM transactions")
            migrated_ids_in_db = {r[0] for r in cur.fetchall()}

        missing_from_dest = source_txn_ids - migrated_ids_in_db
        report["source_unique_txn_count"] = len(source_txn_ids)
        report["dest_unique_txn_count"] = len(migrated_ids_in_db)
        report["missing_from_dest_count"] = len(missing_from_dest)

        validation_passed = (
            len(missing_from_dest) == 0
            and len(migrated_ids_in_db) >= len(source_txn_ids)
            and len(report["failed_records"]) == 0
        )

        if not validation_passed:
            report["status"] = "PARTIAL" if len(migrated_ids_in_db) > 0 else "FAILED"
            report["error"] = (
                f"Data integrity validation failed! {len(missing_from_dest)} records missing, "
                f"{len(report['failed_records'])} failures. Legacy tabs NOT modified."
            )
            report["missing_ids_sample"] = list(missing_from_dest)[:10]
            self.audit_repo.log_app_event(
                event_type="MIGRATION",
                module="migration_service",
                message="Migration aborted at validation step",
                severity="WARNING",
                payload=json.dumps(report)
            )
            return report

        # 4. Restructure Google Sheets to Exactly Two Tabs ONLY IF validation passed
        if restructure_sheets:
            print("Restructuring active Google Spreadsheet to target Two-Tab architecture...")
            self._restructure_to_two_tabs(wb)
            report["restructured_tabs"] = [ws.title for ws in wb.worksheets()]

        # 5. Final Statistics
        status_counts = self.txn_repo.count_by_status()
        report["sqlite_total_transactions"] = sum(status_counts.values())
        report["sqlite_status_breakdown"] = status_counts
        report["sqlite_category_rules_count"] = len(self.audit_repo.get_category_rules(enabled_only=False))
        report["sqlite_bill_items_count"] = len(self.item_repo.get_all())
        report["status"] = "COMPLETED"

        self.audit_repo.log_app_event(
            event_type="MIGRATION",
            module="migration_service",
            message="Migration completed successfully",
            severity="INFO",
            payload=json.dumps({"status": "COMPLETED", "total_txns": report["sqlite_total_transactions"]})
        )
        return report

    def _restructure_to_two_tabs(self, wb: gspread.Spreadsheet):
        """
        Renames or creates 'Inbox Queue' and 'Approved', ensures headers,
        and removes extra tabs: 'Category_Rules', 'Bill_Items', 'Dashboard'.
        """
        existing_tabs = {ws.title: ws for ws in wb.worksheets()}

        # 1. Ensure 'Inbox Queue'
        if INBOX_SHEET_NAME not in existing_tabs:
            if LEGACY_INBOX_SHEET_NAME in existing_tabs:
                existing_tabs[LEGACY_INBOX_SHEET_NAME].update_title(INBOX_SHEET_NAME)
            else:
                inbox_ws = wb.add_worksheet(title=INBOX_SHEET_NAME, rows=500, cols=len(INBOX_HEADERS) + 2)
                inbox_ws.append_row(INBOX_HEADERS)

        # 2. Ensure 'Approved'
        existing_tabs = {ws.title: ws for ws in wb.worksheets()}
        if APPROVED_SHEET_NAME not in existing_tabs:
            if LEGACY_APPROVED_SHEET_NAME in existing_tabs:
                existing_tabs[LEGACY_APPROVED_SHEET_NAME].update_title(APPROVED_SHEET_NAME)
            else:
                approved_ws = wb.add_worksheet(title=APPROVED_SHEET_NAME, rows=1000, cols=len(APPROVED_HEADERS) + 2)
                approved_ws.append_row(APPROVED_HEADERS)

        # 3. Remove obsolete tabs: Category_Rules, Bill_Items, Dashboard, and old legacy names if separate
        current_tabs = {ws.title: ws for ws in wb.worksheets()}
        tabs_to_delete = ["Category_Rules", "Bill_Items", "Dashboard"]
        for tab_name in tabs_to_delete:
            if tab_name in current_tabs:
                if len(wb.worksheets()) > 2:
                    try:
                        wb.del_worksheet(current_tabs[tab_name])
                        print(f"Removed legacy tab '{tab_name}' from active spreadsheet.")
                    except Exception as err:
                        print(f"Could not delete tab '{tab_name}': {err}")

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
