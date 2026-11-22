"""
Synchronization Service
Orchestrates bidirectional data flow and reconciliation between Google Sheets and SQLite.
Guarantees idempotency: SQLite always retains permanent records, and sync never duplicates rows.
"""

from datetime import datetime, timezone, timedelta
from typing import List, Dict, Any, Tuple, Optional
import gspread

from config import (
    SHEET_ID,
    INBOX_SHEET_NAME,
    APPROVED_SHEET_NAME,
    AUTO_TIMEOUT_HOURS,
    STUCK_LOCK_MINUTES,
    DB_PATH
)
from database.connection import get_db_connection
from database.repositories.transaction_repository import TransactionRepository
from database.repositories.audit_repository import AuditRepository
from services.google_sheets_service import GoogleSheetsService, INBOX_HEADERS, APPROVED_HEADERS

def parse_iso(ts_str: Optional[str]) -> Optional[datetime]:
    if not ts_str:
        return None
    try:
        dt = datetime.fromisoformat(str(ts_str).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None

class SyncService:
    def __init__(self, db_path: str = DB_PATH):
        self.conn = get_db_connection(db_path)
        self.txn_repo = TransactionRepository(self.conn)
        self.audit_repo = AuditRepository(self.conn)
        self.sheets_svc = GoogleSheetsService()

    def sync_inbox_from_sheet(self, wb: gspread.Spreadsheet) -> List[Tuple[int, Dict[str, Any]]]:
        """
        Polls 'Inbox Queue' worksheet, ingests any new/updated transactions into SQLite,
        reconciles approvals, and returns rows that need AI extraction.
        Returns: list of (sheet_row_number, row_dict)
        """
        ws = self.sheets_svc.get_inbox_sheet(wb)
        all_vals = ws.get_all_values()
        if len(all_vals) <= 1:
            return []

        header = [h.strip().lower() for h in all_vals[0]]
        now = datetime.now(timezone.utc)
        items_needing_ai = []

        for row_idx, raw_row in enumerate(all_vals[1:], 2):
            if len(raw_row) < len(header):
                raw_row += [""] * (len(header) - len(raw_row))

            row = dict(zip(header, raw_row))
            txn_id = row.get("txn_id", "").strip()
            if not txn_id:
                continue

            status = row.get("status", "WAITING_INPUT") or "WAITING_INPUT"
            sms_ts = row.get("sms_timestamp", "").strip()
            sms_dt = parse_iso(sms_ts)
            locked_at = parse_iso(row.get("locked_at", "").strip())

            sms_amount = None
            try:
                amt_str = str(row.get("sms_amount", "")).replace(",", "").strip()
                if amt_str:
                    sms_amount = float(amt_str)
            except ValueError:
                pass

            bill_amount = None
            try:
                b_str = str(row.get("ai_bill_amount", "")).replace(",", "").strip()
                if b_str:
                    bill_amount = float(b_str)
            except ValueError:
                pass

            txn_date = sms_ts[:10] if sms_ts else datetime.now().strftime("%Y-%m-%d")
            is_spend = str(row.get("ai_is_spend", "TRUE")).upper() != "FALSE"

            # Check existing SQLite state
            existing = self.txn_repo.get_by_id(txn_id)

            # Reconcile status changes (e.g. from Telegram approval)
            if existing:
                prev_status = existing.get("status")
                if status in ["APPROVED", "IGNORED"] and prev_status != status:
                    self.audit_repo.log_approval(
                        txn_id=txn_id,
                        previous_status=prev_status,
                        new_status=status,
                        approval_action="TELEGRAM_OR_SHEET_CALLBACK",
                        comments=f"Status transitioned from {prev_status} to {status}"
                    )
                    self.audit_repo.log_sync(
                        operation="RECONCILE_STATUS",
                        direction="SHEETS_TO_SQLITE",
                        status="SUCCESS",
                        txn_id=txn_id
                    )

            # Ingest / Upsert into SQLite
            self.txn_repo.upsert({
                "txn_id": txn_id,
                "sms_timestamp": sms_ts,
                "transaction_date": txn_date,
                "raw_sms": row.get("raw_sms", ""),
                "payment_mode": row.get("payment_mode", "UPI"),
                "sms_amount": sms_amount,
                "final_amount": bill_amount if (status == "APPROVED" and bill_amount) else sms_amount,
                "merchant": row.get("ai_merchant", ""),
                "bill_amount": bill_amount,
                "category": row.get("ai_category", ""),
                "description": row.get("ai_summary", ""),
                "user_note": row.get("user_note", ""),
                "bill_file_id": row.get("bill_file_id", ""),
                "bill_link": row.get("bill_drive_url", ""),
                "is_spend": 1 if is_spend else 0,
                "parse_check": row.get("parse_check", "OK"),
                "status": status,
                "telegram_msg_id": row.get("telegram_msg_id", ""),
                "spreadsheet_id": wb.id,
                "month_key": txn_date[:7]
            })

            # Check if this row needs AI extraction
            should_process = False
            if status == "READY_FOR_AI":
                should_process = True
            elif (
                status == "WAITING_INPUT"
                and sms_dt
                and (now - sms_dt) > timedelta(hours=AUTO_TIMEOUT_HOURS)
            ):
                should_process = True
            elif status == "PROCESSING" and (
                not locked_at
                or (now - locked_at) > timedelta(minutes=STUCK_LOCK_MINUTES)
            ):
                should_process = True

            if should_process:
                items_needing_ai.append((row_idx, row))

        return items_needing_ai

    def lock_row_for_processing(self, ws: gspread.Worksheet, sheet_row: int) -> str:
        """Sets status to PROCESSING and timestamps locked_at in Google Sheets."""
        now_iso = datetime.now(timezone.utc).isoformat()
        ws.update(range_name=f"P{sheet_row}:Q{sheet_row}", values=[["PROCESSING", now_iso]])
        return now_iso

    def write_ai_results_to_sheet(
        self,
        ws: gspread.Worksheet,
        sheet_row: int,
        merchant: str,
        bill_amount: Optional[float],
        category: str,
        summary: str,
        is_spend: bool,
        parse_check: str
    ):
        """Updates Google Sheets columns J through Q for the processed row."""
        now_iso = datetime.now(timezone.utc).isoformat()
        ws.update(
            range_name=f"J{sheet_row}:Q{sheet_row}",
            values=[[
                merchant,
                bill_amount if bill_amount is not None else "",
                category,
                summary,
                "TRUE" if is_spend else "FALSE",
                parse_check,
                "PENDING_APPROVAL",
                ""  # Clear locked_at
            ]]
        )
