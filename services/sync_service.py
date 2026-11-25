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
from services.google_sheets_service import (
    GoogleSheetsService,
    INBOX_HEADERS,
    APPROVED_HEADERS,
    RECEIPT_ITEMS_HEADERS,
    PRODUCT_SUMMARY_HEADERS,
)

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
            raw_is_spend = str(row.get("ai_is_spend", "TRUE")).upper() != "FALSE"
            # If status is APPROVED, it has been confirmed as a spend. If IGNORED, not a spend.
            if status == "APPROVED":
                is_spend_val = 1
            elif status == "IGNORED":
                is_spend_val = 0
            else:
                is_spend_val = 1 if raw_is_spend else 0

            # Check existing SQLite state
            existing = self.txn_repo.get_by_id(txn_id)

            # Reconcile status changes monotonically: SQLite APPROVED / IGNORED are authoritative
            final_amount_to_save = sms_amount
            if existing:
                prev_status = existing.get("status")
                if prev_status == "APPROVED":
                    status = "APPROVED"
                    is_spend_val = 1
                    # Preserve authoritative approved amount
                    if existing.get("final_amount") is not None and existing.get("final_amount") > 0:
                        final_amount_to_save = existing.get("final_amount")
                elif prev_status == "IGNORED":
                    status = "IGNORED"
                    is_spend_val = 0
                elif status in ["APPROVED", "IGNORED"] and prev_status != status:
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
                else:
                    # Preserve forward progress for non-terminal states against stale sheet rows
                    stage_order = {
                        "WAITING_INPUT": 1,
                        "READY_FOR_AI": 2,
                        "PROCESSING": 3,
                        "PENDING_APPROVAL": 4,
                    }
                    if stage_order.get(prev_status, 0) > stage_order.get(status, 0):
                        status = prev_status
            elif status == "APPROVED" and bill_amount:
                final_amount_to_save = bill_amount

            # Ingest / Upsert into SQLite
            upsert_payload = {
                "txn_id": txn_id,
                "sms_timestamp": sms_ts,
                "transaction_date": txn_date,
                "raw_sms": row.get("raw_sms", ""),
                "payment_mode": row.get("payment_mode", "UPI"),
                "sms_amount": sms_amount,
                "final_amount": final_amount_to_save,
                "merchant": row.get("ai_merchant", ""),
                "bill_amount": bill_amount,
                "category": row.get("ai_category", ""),
                "description": row.get("ai_summary", ""),
                "user_note": row.get("user_note", ""),
                "bill_file_id": row.get("bill_file_id", ""),
                "bill_link": row.get("bill_drive_url", ""),
                "is_spend": is_spend_val,
                "parse_check": row.get("parse_check", "OK"),
                "status": status,
                "telegram_msg_id": row.get("telegram_msg_id", ""),
                "spreadsheet_id": wb.id,
                "month_key": txn_date[:7]
            }
            if existing and existing.get("status") in ("APPROVED", "IGNORED"):
                # Do not overwrite edited merchant/category/description/is_spend from stale sheet values
                for protected_key in ("merchant", "category", "description", "is_spend", "final_amount", "status"):
                    if protected_key in ("merchant", "category", "description") and existing.get(protected_key):
                        upsert_payload.pop(protected_key, None)
                upsert_payload["status"] = existing.get("status")
                upsert_payload["is_spend"] = 1 if existing.get("status") == "APPROVED" else 0
            self.txn_repo.upsert(upsert_payload)

            # Check if this row needs AI extraction (never queue already terminal rows)
            should_process = False
            if status in ("APPROVED", "IGNORED"):
                should_process = False
            elif status == "READY_FOR_AI":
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

    def sync_approved_from_sheet(self, wb: gspread.Spreadsheet) -> int:
        """
        Synchronizes the authoritative 'Approved' ledger sheet with SQLite.
        Preserves user-approved amounts as final_amount without allowing
        overwrites from SMS amounts.
        """
        ws = self.sheets_svc.get_approved_sheet(wb)
        all_vals = ws.get_all_values()
        if len(all_vals) <= 1:
            return 0

        header = [h.strip().lower() for h in all_vals[0]]
        approved_count = 0

        for r in all_vals[1:]:
            if len(r) < len(header):
                r += [""] * (len(header) - len(r))
            row = dict(zip(header, r))
            txn_id = row.get("txn_id", "").strip()
            if not txn_id:
                continue

            final_amt = 0.0
            try:
                amt_str = str(row.get("amount", "")).replace(",", "").strip()
                if amt_str:
                    final_amt = float(amt_str)
            except ValueError:
                pass

            txn_date = row.get("date", "").strip()
            if not txn_date:
                txn_date = datetime.now().strftime("%Y-%m-%d")

            self.txn_repo.upsert({
                "txn_id": txn_id,
                "transaction_date": txn_date,
                "payment_mode": row.get("payment_mode", "UPI"),
                "final_amount": final_amt,
                "merchant": row.get("merchant", "Unknown"),
                "category": row.get("category", "Misc"),
                "description": row.get("description", ""),
                "bill_link": row.get("bill_link", ""),
                "status": "APPROVED",
                "is_spend": 1,
                "approved_at": row.get("approved_at", datetime.now(timezone.utc).isoformat()),
                "spreadsheet_id": wb.id,
                "month_key": txn_date[:7]
            })
            approved_count += 1

        return approved_count

    def sync_all(self, wb: Optional[gspread.Spreadsheet] = None) -> Dict[str, Any]:
        """
        Full synchronization routine:
        1. Syncs 'Approved' ledger first so approvals and final amounts are locked.
        2. Syncs 'Inbox Queue' and identifies items needing AI extraction.
        """
        if wb is None:
            wb = self.sheets_svc.get_spreadsheet()

        approved_count = self.sync_approved_from_sheet(wb)
        items_needing_ai = self.sync_inbox_from_sheet(wb)

        return {
            "spreadsheet_id": wb.id,
            "approved_synced": approved_count,
            "items_needing_ai_count": len(items_needing_ai),
            "items_needing_ai": items_needing_ai
        }

    def sync_receipt_items_to_sheet(self, wb: gspread.Spreadsheet, txn_id: Optional[str] = None) -> int:
        """
        Idempotently exports approved receipt line items to the 'Receipt Items' tab
        without duplicating transaction totals in the 'Approved' tab.
        """
        ws = self.sheets_svc.get_receipt_items_sheet(wb)
        existing_vals = ws.get_all_values()
        if not existing_vals:
            ws.append_row(RECEIPT_ITEMS_HEADERS)
            existing_ids = set()
        else:
            existing_ids = {str(r[0]).strip() for r in existing_vals[1:] if r and r[0]}

        cur = self.conn.cursor()
        query = """
            SELECT
                bi.item_id, bi.txn_id,
                COALESCE(t.transaction_date, SUBSTR(t.sms_timestamp, 1, 10), '') AS txn_date,
                COALESCE(t.merchant, 'Unknown') AS merchant,
                COALESCE(t.category, 'Misc') AS txn_category,
                COALESCE(bi.original_description, bi.item_name) AS original_description,
                COALESCE(bi.normalized_name, bi.item_name) AS normalized_name,
                COALESCE(bi.brand, '') AS brand,
                COALESCE(bi.variant, '') AS variant,
                COALESCE(bi.micro_category, 'Misc') AS micro_category,
                COALESCE(bi.quantity, 1.0) AS quantity,
                COALESCE(bi.unit, 'pcs') AS unit,
                COALESCE(bi.unit_price, bi.line_price) AS unit_price,
                bi.line_price,
                COALESCE(bi.item_type, 'PRODUCT') AS item_type,
                COALESCE(bi.verified_by_user, 0) AS verified
            FROM bill_items bi
            JOIN transactions t ON bi.txn_id = t.txn_id
            WHERE t.status = 'APPROVED' AND t.is_spend = 1
        """
        params: List[Any] = []
        if txn_id:
            query += " AND bi.txn_id = ?"
            params.append(txn_id)
        query += " ORDER BY txn_date DESC, bi.item_id ASC"

        cur.execute(query, params)
        rows = [dict(r) for r in cur.fetchall()]
        appended = 0
        for r in rows:
            if r["item_id"] in existing_ids:
                continue
            ws.append_row([
                r["item_id"],
                r["txn_id"],
                r["txn_date"],
                r["merchant"],
                r["txn_category"],
                r["original_description"],
                r["normalized_name"],
                r["brand"],
                r["variant"],
                r["micro_category"],
                r["quantity"],
                r["unit"],
                r["unit_price"],
                r["line_price"],
                r["item_type"],
                "TRUE" if r["verified"] else "FALSE",
            ])
            existing_ids.add(r["item_id"])
            appended += 1
        return appended

    def sync_product_summary_to_sheet(self, wb: gspread.Spreadsheet) -> int:
        """Refreshes the 'Product Summary' tab with aggregated product spending from SQLite."""
        ws = self.sheets_svc.get_product_summary_sheet(wb)
        cur = self.conn.cursor()
        cur.execute("""
            SELECT
                COALESCE(bi.product_id, bi.item_name) AS product_id,
                COALESCE(p.canonical_name, bi.normalized_name, bi.item_name) AS product_name,
                COALESCE(p.variant, bi.variant, '') AS variant,
                COALESCE(p.brand, bi.brand, '') AS brand,
                COALESCE(p.micro_category, bi.micro_category, 'Misc') AS micro_category,
                COALESCE(p.default_unit, bi.normalized_unit, bi.unit, 'pcs') AS default_unit,
                ROUND(SUM(COALESCE(bi.normalized_quantity, bi.quantity, 1.0)), 3) AS total_quantity,
                ROUND(SUM(bi.line_price), 2) AS total_spent,
                COUNT(*) AS purchase_count,
                ROUND(AVG(bi.line_price), 2) AS avg_purchase_price,
                MAX(COALESCE(t.transaction_date, SUBSTR(t.sms_timestamp, 1, 10), '')) AS last_purchased_at
            FROM bill_items bi
            JOIN transactions t ON bi.txn_id = t.txn_id
            LEFT JOIN products p ON bi.product_id = p.product_id
            WHERE t.status = 'APPROVED' AND t.is_spend = 1 AND COALESCE(bi.item_type, 'PRODUCT') = 'PRODUCT'
            GROUP BY COALESCE(bi.product_id, LOWER(COALESCE(bi.normalized_name, bi.item_name)))
            ORDER BY total_spent DESC
        """)
        rows = [dict(r) for r in cur.fetchall()]
        ws.clear()
        payload = [PRODUCT_SUMMARY_HEADERS] + [
            [
                r["product_id"],
                r["product_name"],
                r["variant"],
                r["brand"],
                r["micro_category"],
                r["default_unit"],
                r["total_quantity"],
                r["total_spent"],
                r["purchase_count"],
                r["avg_purchase_price"],
                r["last_purchased_at"],
            ]
            for r in rows
        ]
        ws.update(range_name="A1", values=payload)
        return len(rows)

    def close(self):
        """Closes underlying SQLite connection."""
        if hasattr(self, "conn") and self.conn:
            try:
                self.conn.close()
            except Exception:
                pass

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
