"""
Approval & Inbox Domain Service
Manages pending transactions in the Inbox Queue and handles idempotent human-in-the-loop triage
with authoritative SQLite updates and consistent Google Sheets synchronization.
"""

import os
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional
from sqlalchemy.orm import Session

from backend.core.config import settings
from backend.core.categories import validate_category_strict, resolve_ai_category, resolve_category_record
from backend.models.models import Transaction, ApprovalHistory, SyncLog
from backend.repositories.transaction_repository import TransactionRepository
from backend.repositories.bill_item_repository import BillItemRepository
from backend.services.sms_parser import normalize_masked_account, resolve_payment_account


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
            acc_key, acc_label, norm_mode = resolve_payment_account(
                t.payment_mode, t.bank_name, t.masked_account
            )
            result.append({
                "txn_id": t.txn_id,
                "date": t.transaction_date or (str(t.sms_timestamp)[:10] if t.sms_timestamp else None),
                "sms_timestamp": t.sms_timestamp,
                "sms_amount": float(t.sms_amount or 0.0),
                "bill_amount": float(t.bill_amount or 0.0) if t.bill_amount is not None else None,
                "merchant": t.merchant or "Unknown Merchant",
                "category": t.category or "Misc",
                "payment_mode": norm_mode,
                "bank_name": t.bank_name,
                "masked_account": normalize_masked_account(t.masked_account),
                "account_key": acc_key,
                "account_label": acc_label,
                "raw_sms": t.raw_sms,
                "user_note": t.user_note,
                "description": t.description,
                "bill_link": t.bill_link,
                "has_receipt": bool(t.bill_file_id or t.bill_link),
                "status": t.status,
                "parse_check": t.parse_check or "OK",
                "receipt_items_total": t.receipt_items_total,
                "receipt_fees_total": t.receipt_fees_total,
                "receipt_discount_total": t.receipt_discount_total,
                "receipt_mismatch_amount": t.receipt_mismatch_amount,
                "receipt_mismatch_flag": bool(t.receipt_mismatch_flag),
                "line_items_count": len(line_items),
                "line_items": [
                    {
                        "item_id": itm.item_id,
                        "name": itm.item_name,
                        "original_description": itm.original_description or itm.item_name,
                        "normalized_name": itm.normalized_name or itm.item_name,
                        "product_id": itm.product_id,
                        "brand": itm.brand,
                        "variant": itm.variant,
                        "category": itm.category or "Misc",
                        "quantity": itm.quantity,
                        "unit": itm.unit,
                        "unit_price": itm.unit_price,
                        "line_price": itm.line_price,
                        "price": itm.line_price,
                        "item_discount": itm.item_discount or 0.0,
                        "pack_size": itm.pack_size,
                        "item_type": itm.item_type or "PRODUCT",
                        "extraction_source": itm.extraction_source,
                        "uncertain_flag": bool(itm.uncertain_flag),
                        "verified_by_user": bool(itm.verified_by_user),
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
        """
        Idempotently approves a transaction:
        1. Updates authoritative SQLite record (unless already APPROVED).
        2. Records ApprovalHistory on transition.
        3. Updates corresponding Google Sheets 'Inbox Queue' row.
        4. Appends to 'Approved' sheet ONLY if txn_id does not already exist.
        5. Records sync outcome in sync_logs so transient Sheets failures are retryable.
        """
        txn = self.txn_repo.get_by_txn_id(txn_id)
        if not txn:
            return None

        now_iso = datetime.now(timezone.utc).isoformat()
        already_approved = (txn.status == "APPROVED")

        if not already_approved:
            prev_status = txn.status
            if category is not None:
                txn.category = validate_category_strict(category, db_or_conn=self.db)
                crec = resolve_category_record(txn.category, db_or_conn=self.db)
                txn.category_id = crec["category_id"] if crec else None
            elif not txn.category:
                txn.category = "Misc"
                txn.category_id = "cat_misc"
            else:
                crec = resolve_category_record(txn.category, db_or_conn=self.db)
                if crec:
                    txn.category = crec["category_name"]
                    txn.category_id = crec["category_id"]
            if merchant:
                txn.merchant = merchant
            if final_amount is not None:
                txn.final_amount = float(final_amount)
            elif not txn.final_amount:
                txn.final_amount = txn.bill_amount if txn.bill_amount is not None else txn.sms_amount
            if description is not None:
                txn.description = description

            txn.status = "APPROVED"
            txn.approved_at = txn.approved_at or now_iso
            txn.updated_at = now_iso
            txn.is_spend = 1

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

        sync_result = self._sync_approval_to_google_sheets(txn)

        return {
            "txn_id": txn.txn_id,
            "status": "APPROVED",
            "already_approved": already_approved,
            "merchant": txn.merchant,
            "final_amount": txn.final_amount,
            "category": txn.category,
            "approved_at": txn.approved_at,
            "sync_status": sync_result["status"],
            "sync_error": sync_result.get("error"),
        }

    def approve_all_items(self, txn_id: str) -> Optional[Dict[str, Any]]:
        """Mark all line items for a pending/active bill as individually verified by the user."""
        txn = self.txn_repo.get_by_txn_id(txn_id)
        if not txn:
            return None
        now_iso = datetime.now(timezone.utc).isoformat()
        items = self.item_repo.get_by_txn_id(txn_id)
        for itm in items:
            itm.verified_by_user = 1
            itm.updated_at = now_iso
        self.db.commit()
        return {
            "ok": True,
            "txn_id": txn_id,
            "approved_items_count": len(items),
        }

    def parse_note_items(self, txn_id: str) -> Optional[Dict[str, Any]]:
        """Parse itemized lines from a transaction's user_note into BillItem rows if none exist yet."""
        txn = self.txn_repo.get_by_txn_id(txn_id)
        if not txn:
            return None
        existing = self.item_repo.get_by_txn_id(txn_id)
        if existing:
            return {
                "ok": True,
                "txn_id": txn_id,
                "created_count": 0,
                "already_had_items": True,
            }
        from backend.services.product_normalizer import parse_items_from_user_note
        from backend.services.product_service import ProductService

        parsed = parse_items_from_user_note(
            txn.user_note,
            total_amount=float(txn.sms_amount or txn.final_amount or 0.0),
        )
        if not parsed:
            return {
                "ok": True,
                "txn_id": txn_id,
                "created_count": 0,
                "already_had_items": False,
            }
        prod_svc = ProductService(self.db)
        res = prod_svc.save_transaction_items(
            txn_id=txn_id,
            raw_items=parsed,
            bill_link=txn.bill_link or "",
            replace_existing=False,
        )
        return {
            "ok": True,
            "txn_id": txn_id,
            "created_count": len(res.get("items", [])),
            "already_had_items": False,
        }

    def reject_transaction(self, txn_id: str, reason: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """
        Idempotently marks transaction as IGNORED (not a personal spend):
        1. Updates SQLite status=IGNORED, is_spend=0, rejected_at.
        2. Records ApprovalHistory on transition.
        3. Updates corresponding Google Sheets 'Inbox Queue' row.
        4. Records sync outcome in sync_logs.
        """
        txn = self.txn_repo.get_by_txn_id(txn_id)
        if not txn:
            return None

        now_iso = datetime.now(timezone.utc).isoformat()
        already_ignored = (txn.status == "IGNORED")

        if not already_ignored:
            prev_status = txn.status
            txn.status = "IGNORED"
            txn.rejected_at = txn.rejected_at or now_iso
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

        sync_result = self._sync_rejection_to_google_sheets(txn)

        return {
            "txn_id": txn.txn_id,
            "status": "IGNORED",
            "already_ignored": already_ignored,
            "rejected_at": txn.rejected_at,
            "sync_status": sync_result["status"],
            "sync_error": sync_result.get("error"),
        }

    def _record_sync_log(
        self,
        txn_id: str,
        operation: str,
        status: str,
        error_message: Optional[str] = None,
    ) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        log_entry = SyncLog(
            txn_id=txn_id,
            operation=operation,
            direction="SQLITE_TO_SHEETS",
            status=status,
            retry_count=0 if status == "SUCCESS" else 1,
            error_message=error_message,
            created_at=now_iso,
            completed_at=now_iso if status == "SUCCESS" else None,
        )
        self.db.add(log_entry)
        self.db.commit()

    def _find_inbox_row(self, inbox_ws, txn_id: str) -> Optional[int]:
        all_vals = inbox_ws.get_all_values()
        for idx in range(len(all_vals) - 1, 0, -1):
            row = all_vals[idx]
            if row and str(row[0]).strip() == txn_id:
                return idx + 1
        return None

    def _sync_approval_to_google_sheets(self, txn: Transaction) -> Dict[str, Any]:
        """Update Inbox Queue row and idempotently append to Approved sheet."""
        if not settings.SHEET_ID or not os.path.exists(settings.SERVICE_ACCOUNT_FILE):
            return {"status": "SKIPPED_NO_CREDENTIALS", "error": None}

        try:
            from services.google_sheets_service import GoogleSheetsService
            sheets_svc = GoogleSheetsService(settings.SERVICE_ACCOUNT_FILE)
            wb = sheets_svc.get_spreadsheet()

            # 1. Update Inbox Queue row if present
            inbox_ws = sheets_svc.get_inbox_sheet(wb)
            inbox_row = self._find_inbox_row(inbox_ws, txn.txn_id)
            now_iso = datetime.now(timezone.utc).isoformat()
            if inbox_row:
                inbox_ws.update(
                    range_name=f"J{inbox_row}:S{inbox_row}",
                    values=[[
                        txn.merchant or "Unknown",
                        txn.bill_amount if txn.bill_amount is not None else "",
                        txn.category or "Misc",
                        txn.description or "",
                        "TRUE",
                        txn.parse_check or "OK",
                        "APPROVED",
                        "",
                        txn.created_at or now_iso,
                        now_iso,
                    ]]
                )

            # 2. Append to Approved sheet ONLY if not already present
            approved_ws = sheets_svc.get_approved_sheet(wb)
            approved_vals = approved_ws.get_all_values()
            existing_ids = {str(r[0]).strip() for r in approved_vals[1:] if r and r[0]}
            if txn.txn_id not in existing_ids:
                dt_str = txn.transaction_date or datetime.now().strftime("%Y-%m-%d")
                year = dt_str[:4]
                month = dt_str[:7]
                approved_ws.append_row([
                    txn.txn_id,
                    dt_str,
                    txn.final_amount,
                    txn.payment_mode or "UPI",
                    txn.merchant or "Unknown",
                    txn.category or "Misc",
                    txn.description or "",
                    txn.bill_link or "",
                    txn.approved_at or now_iso,
                    year,
                    month,
                    "",
                    ""
                ])

            # 3. Sync itemised receipt rows to 'Receipt Items' tab if this transaction has items
            txn_items = self.item_repo.get_by_txn_id(txn.txn_id)
            if txn_items and hasattr(sheets_svc, "get_receipt_items_sheet"):
                try:
                    items_ws = sheets_svc.get_receipt_items_sheet(wb)
                    item_vals = items_ws.get_all_values()
                    existing_item_ids = {str(r[0]).strip() for r in item_vals[1:] if r and r[0]}
                    dt_str = txn.transaction_date or datetime.now().strftime("%Y-%m-%d")
                    for itm in txn_items:
                        if itm.item_id not in existing_item_ids:
                            items_ws.append_row([
                                itm.item_id,
                                txn.txn_id,
                                dt_str,
                                txn.merchant or "Unknown",
                                txn.category or "Misc",
                                itm.original_description or itm.item_name,
                                itm.normalized_name or itm.item_name,
                                itm.brand or "",
                                itm.variant or "",
                                itm.category or "Misc",
                                itm.quantity,
                                itm.unit or "pcs",
                                itm.unit_price if itm.unit_price is not None else itm.line_price,
                                itm.line_price,
                                itm.item_type or "PRODUCT",
                                "TRUE" if itm.verified_by_user else "FALSE",
                            ])
                except Exception:
                    pass

            self._record_sync_log(txn.txn_id, "APPROVE_SYNC", "SUCCESS")
            return {"status": "SUCCESS", "error": None}
        except Exception as exc:
            err_msg = str(exc)
            self._record_sync_log(txn.txn_id, "APPROVE_SYNC", "FAILED", error_message=err_msg)
            return {"status": "FAILED", "error": err_msg}

    def _sync_rejection_to_google_sheets(self, txn: Transaction) -> Dict[str, Any]:
        """Update Inbox Queue row to IGNORED and IS_SPEND=FALSE."""
        if not settings.SHEET_ID or not os.path.exists(settings.SERVICE_ACCOUNT_FILE):
            return {"status": "SKIPPED_NO_CREDENTIALS", "error": None}

        try:
            from services.google_sheets_service import GoogleSheetsService
            sheets_svc = GoogleSheetsService(settings.SERVICE_ACCOUNT_FILE)
            wb = sheets_svc.get_spreadsheet()
            inbox_ws = sheets_svc.get_inbox_sheet(wb)
            inbox_row = self._find_inbox_row(inbox_ws, txn.txn_id)
            now_iso = datetime.now(timezone.utc).isoformat()
            if inbox_row:
                inbox_ws.update(
                    range_name=f"N{inbox_row}:S{inbox_row}",
                    values=[[
                        "FALSE",
                        txn.parse_check or "OK",
                        "IGNORED",
                        "",
                        txn.created_at or now_iso,
                        now_iso,
                    ]]
                )
            self._record_sync_log(txn.txn_id, "REJECT_SYNC", "SUCCESS")
            return {"status": "SUCCESS", "error": None}
        except Exception as exc:
            err_msg = str(exc)
            self._record_sync_log(txn.txn_id, "REJECT_SYNC", "FAILED", error_message=err_msg)
            return {"status": "FAILED", "error": err_msg}
