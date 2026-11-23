"""
Approval & Inbox Domain Service
Manages pending transactions in the Inbox Queue and handles human-in-the-loop triage.
"""

from datetime import datetime, timezone
from typing import List, Dict, Any, Optional
from sqlalchemy.orm import Session

from backend.models.models import Transaction, ApprovalHistory
from backend.repositories.transaction_repository import TransactionRepository
from backend.repositories.bill_item_repository import BillItemRepository

class ApprovalService:
    def __init__(self, db: Session):
        self.db = db
        self.txn_repo = TransactionRepository(db)
        self.item_repo = BillItemRepository(db)

    def list_inbox_items(self) -> List[Dict[str, Any]]:
        """Returns all items in the Inbox awaiting input or approval."""
        items = self.txn_repo.get_inbox_queue()
        result = []
        for t in items:
            line_items = self.item_repo.get_by_txn_id(t.txn_id)
            result.append({
                "txn_id": t.txn_id,
                "date": t.transaction_date or (str(t.sms_timestamp)[:10] if t.sms_timestamp else None),
                "sms_timestamp": t.sms_timestamp,
                "sms_amount": float(t.sms_amount or 0.0),
                "bill_amount": float(t.bill_amount or 0.0) if t.bill_amount else None,
                "merchant": t.merchant or "Unknown Merchant",
                "category": t.category or "Misc",
                "payment_mode": t.payment_mode or "UPI",
                "raw_sms": t.raw_sms,
                "user_note": t.user_note,
                "description": t.description,
                "bill_link": t.bill_link,
                "has_receipt": bool(t.bill_file_id or t.bill_link),
                "status": t.status,
                "parse_check": t.parse_check or "OK",
                "line_items_count": len(line_items),
                "line_items": [
                    {
                        "name": itm.item_name,
                        "category": itm.micro_category,
                        "quantity": itm.quantity,
                        "unit": itm.unit,
                        "price": itm.line_price
                    }
                    for itm in line_items
                ]
            })
        return result

    def approve_transaction(
        self,
        txn_id: str,
        category: Optional[str] = None,
        merchant: Optional[str] = None,
        final_amount: Optional[float] = None,
        description: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        """Approves transaction, updates SQLite, logs audit history, and attempts cloud sync."""
        txn = self.txn_repo.get_by_txn_id(txn_id)
        if not txn:
            return None

        prev_status = txn.status
        now_iso = datetime.now(timezone.utc).isoformat()

        if category:
            txn.category = category
        if merchant:
            txn.merchant = merchant
        if final_amount is not None:
            txn.final_amount = final_amount
        elif not txn.final_amount:
            txn.final_amount = txn.bill_amount or txn.sms_amount
        if description:
            txn.description = description

        txn.status = "APPROVED"
        txn.approved_at = now_iso
        txn.updated_at = now_iso
        txn.is_spend = 1

        # Audit history log
        audit = ApprovalHistory(
            txn_id=txn_id,
            previous_status=prev_status,
            new_status="APPROVED",
            approval_action="USER_UI_APPROVED",
            comments=f"Approved in UI. Final Amount: ₹{txn.final_amount}",
            created_at=now_iso
        )
        self.db.add(audit)
        self.db.commit()
        self.db.refresh(txn)

        # Attempt non-blocking Google Sheets sync if configured
        self._sync_to_google_sheets(txn)

        return {
            "txn_id": txn.txn_id,
            "status": "APPROVED",
            "merchant": txn.merchant,
            "final_amount": txn.final_amount,
            "category": txn.category,
            "approved_at": txn.approved_at
        }

    def reject_transaction(self, txn_id: str, reason: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Marks transaction as IGNORED (not a personal spend)."""
        txn = self.txn_repo.get_by_txn_id(txn_id)
        if not txn:
            return None

        prev_status = txn.status
        now_iso = datetime.now(timezone.utc).isoformat()

        txn.status = "IGNORED"
        txn.rejected_at = now_iso
        txn.updated_at = now_iso
        txn.is_spend = 0

        audit = ApprovalHistory(
            txn_id=txn_id,
            previous_status=prev_status,
            new_status="IGNORED",
            approval_action="USER_UI_REJECTED",
            comments=reason or "Rejected/ignored in UI",
            created_at=now_iso
        )
        self.db.add(audit)
        self.db.commit()
        self.db.refresh(txn)

        return {
            "txn_id": txn.txn_id,
            "status": "IGNORED",
            "rejected_at": txn.rejected_at
        }

    def _sync_to_google_sheets(self, txn: Transaction):
        """Optionally sync approved row to Google Sheets Approved tab."""
        try:
            from services.google_sheets_service import GoogleSheetsService
            from config import SERVICE_ACCOUNT_FILE
            import os
            if os.path.exists(SERVICE_ACCOUNT_FILE):
                sheets_svc = GoogleSheetsService(SERVICE_ACCOUNT_FILE)
                wb = sheets_svc.get_spreadsheet()
                approved_ws = sheets_svc.get_approved_sheet(wb)
                
                # Append row: txn_id, date, amount, payment_mode, merchant, category, description, bill_link, approved_at, year, month, week, day_of_week
                dt_str = txn.transaction_date or datetime.now().strftime("%Y-%m-%d")
                year = dt_str[:4]
                month = dt_str[:7]
                approved_ws.append_row([
                    txn.txn_id,
                    dt_str,
                    txn.final_amount,
                    txn.payment_mode or "UPI",
                    txn.merchant,
                    txn.category,
                    txn.description or "",
                    txn.bill_link or "",
                    txn.approved_at or "",
                    year,
                    month,
                    "",
                    ""
                ])
        except Exception:
            # Silent fallback: local SQLite always has authoritative record
            pass
