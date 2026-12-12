"""
Transaction Domain Service
Handles business logic for manual expense creation, updating, deleting, and listing.
"""

import csv
import io
import uuid
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any
from sqlalchemy.orm import Session

from backend.core.categories import validate_category_strict, resolve_category_record
from backend.models.models import Transaction
from backend.repositories.transaction_repository import TransactionRepository
from backend.repositories.bill_item_repository import BillItemRepository
from backend.services.sms_parser import normalize_masked_account, resolve_payment_account

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_csv_cell(value: Any) -> str:
    """Protect against spreadsheet formula injection while preserving plain text."""
    if value is None:
        return ""
    text = str(value)
    stripped = text.lstrip()
    if stripped and stripped[0] in _FORMULA_PREFIXES:
        return "'" + text
    return text


class TransactionService:
    def __init__(self, db: Session):
        self.db = db
        self.txn_repo = TransactionRepository(db)
        self.item_repo = BillItemRepository(db)

    def list_transactions(
        self,
        page: int = 1,
        page_size: int = 50,
        status: Optional[str] = "APPROVED",
        category: Optional[str] = None,
        merchant: Optional[str] = None,
        month_key: Optional[str] = None,
        search: Optional[str] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        payment_mode: Optional[str] = None,
        account_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        effective_status = status or "APPROVED"
        offset = (page - 1) * page_size
        items, total = self.txn_repo.list_filtered(
            limit=page_size,
            offset=offset,
            status=effective_status,
            category=category,
            merchant=merchant,
            month_key=month_key,
            search=search,
            start_date=start_date,
            end_date=end_date,
            payment_mode=payment_mode,
            account_key=account_key,
            is_spend_only=True
        )
        total_amount = self.txn_repo.sum_filtered_amounts(
            status=effective_status,
            category=category,
            merchant=merchant,
            month_key=month_key,
            search=search,
            start_date=start_date,
            end_date=end_date,
            payment_mode=payment_mode,
            account_key=account_key,
            is_spend_only=True,
            approved_only=(effective_status.upper() == "ALL"),
        )

        result_items = []
        for t in items:
            acc_key, acc_label, norm_mode = resolve_payment_account(
                t.payment_mode, t.bank_name, t.masked_account
            )
            result_items.append({
                "txn_id": t.txn_id,
                "date": t.transaction_date or (str(t.sms_timestamp)[:10] if t.sms_timestamp else None),
                "amount": float(t.final_amount if t.final_amount is not None else (t.sms_amount or 0.0)),
                "merchant": t.merchant or "Unknown",
                "category": t.category or "Misc",
                "payment_mode": norm_mode,
                "bank_name": t.bank_name,
                "masked_account": normalize_masked_account(t.masked_account),
                "account_key": acc_key,
                "account_label": acc_label,
                "receipt_fees_total": t.receipt_fees_total,
                "receipt_discount_total": t.receipt_discount_total,
                "description": t.description or t.user_note or "",
                "bill_link": t.bill_link or "",
                "status": t.status,
                "is_spend": bool(t.is_spend),
                "parse_check": t.parse_check or "OK",
                "has_receipt": bool(t.bill_file_id or t.bill_link),
                "month_key": t.month_key or (t.transaction_date[:7] if t.transaction_date else "")
            })

        return {
            "items": result_items,
            "total": total,
            "total_amount": round(total_amount, 2),
            "page": page,
            "page_size": page_size,
            "total_pages": max(1, (total + page_size - 1) // page_size)
        }

    def export_transactions_csv(
        self,
        status: Optional[str] = "APPROVED",
        category: Optional[str] = None,
        merchant: Optional[str] = None,
        month_key: Optional[str] = None,
        search: Optional[str] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        payment_mode: Optional[str] = None,
        account_key: Optional[str] = None,
    ) -> str:
        """Generates properly escaped, formula-injection-safe CSV for all matching transactions."""
        rows = self.txn_repo.list_all_for_export(
            status=status or "APPROVED",
            category=category,
            merchant=merchant,
            month_key=month_key,
            search=search,
            start_date=start_date,
            end_date=end_date,
            payment_mode=payment_mode,
            account_key=account_key,
            is_spend_only=True,
        )
        buf = io.StringIO()
        writer = csv.writer(buf, lineterminator="\n")
        writer.writerow([
            "Transaction ID",
            "Date",
            "Amount",
            "Merchant",
            "Category",
            "Payment Mode",
            "Status",
            "Description",
            "Card / Account",
            "Fees & Taxes",
            "Discount Saved",
        ])
        for t in rows:
            amt = float(t.final_amount if t.final_amount is not None else (t.sms_amount or 0.0))
            date_val = t.transaction_date or (str(t.sms_timestamp)[:10] if t.sms_timestamp else "")
            desc_val = t.description or t.user_note or ""
            _, acc_label, norm_mode = resolve_payment_account(t.payment_mode, t.bank_name, t.masked_account)
            fees_val = float(t.receipt_fees_total or 0.0)
            disc_val = float(t.receipt_discount_total or 0.0)
            writer.writerow([
                sanitize_csv_cell(t.txn_id),
                sanitize_csv_cell(date_val),
                f"{amt:.2f}",
                sanitize_csv_cell(t.merchant or "Unknown"),
                sanitize_csv_cell(t.category or "Misc"),
                sanitize_csv_cell(norm_mode),
                sanitize_csv_cell(t.status),
                sanitize_csv_cell(desc_val),
                sanitize_csv_cell(acc_label),
                f"{fees_val:.2f}",
                f"{disc_val:.2f}",
            ])
        return buf.getvalue()

    def get_transaction_detail(self, txn_id: str) -> Optional[Dict[str, Any]]:
        txn = self.txn_repo.get_by_txn_id(txn_id)
        if not txn:
            return None
        items = self.item_repo.get_by_txn_id(txn_id)
        acc_key, acc_label, norm_mode = resolve_payment_account(
            txn.payment_mode, txn.bank_name, txn.masked_account
        )
        return {
            "txn_id": txn.txn_id,
            "date": txn.transaction_date,
            "sms_timestamp": txn.sms_timestamp,
            "amount": float(txn.final_amount or txn.sms_amount or 0.0),
            "sms_amount": float(txn.sms_amount or 0.0) if txn.sms_amount else None,
            "bill_amount": float(txn.bill_amount or 0.0) if txn.bill_amount else None,
            "merchant": txn.merchant,
            "category": txn.category,
            "payment_mode": norm_mode,
            "bank_name": txn.bank_name,
            "masked_account": normalize_masked_account(txn.masked_account),
            "account_key": acc_key,
            "account_label": acc_label,
            "description": txn.description,
            "user_note": txn.user_note,
            "bill_link": txn.bill_link,
            "status": txn.status,
            "parse_check": txn.parse_check,
            "source": txn.source,
            "created_at": txn.created_at,
            "approved_at": txn.approved_at,
            "receipt_id": txn.receipt_id,
            "receipt_number": txn.receipt_number,
            "receipt_image_path": txn.receipt_image_path,
            "receipt_items_total": txn.receipt_items_total,
            "receipt_fees_total": txn.receipt_fees_total,
            "receipt_discount_total": txn.receipt_discount_total,
            "receipt_mismatch_amount": txn.receipt_mismatch_amount,
            "receipt_mismatch_flag": bool(txn.receipt_mismatch_flag),
            "line_items": [
                {
                    "item_id": itm.item_id,
                    "item_name": itm.item_name,
                    "original_description": itm.original_description or itm.item_name,
                    "normalized_name": itm.normalized_name or itm.item_name,
                    "product_id": itm.product_id,
                    "brand": itm.brand,
                    "variant": itm.variant,
                    "category": itm.category or "Misc",
                    "quantity": itm.quantity,
                    "unit": itm.unit,
                    "normalized_quantity": itm.normalized_quantity,
                    "normalized_unit": itm.normalized_unit,
                    "unit_price": itm.unit_price,
                    "original_amount": itm.original_amount,
                    "item_discount": itm.item_discount or 0.0,
                    "item_tax": itm.item_tax,
                    "line_price": itm.line_price,
                    "item_type": itm.item_type or "PRODUCT",
                    "ai_confidence": itm.ai_confidence,
                    "extraction_source": itm.extraction_source or "ai_receipt",
                    "uncertain_flag": bool(itm.uncertain_flag),
                    "verified_by_user": bool(itm.verified_by_user),
                    "bill_link": itm.bill_link
                }
                for itm in items
            ]
        }

    def create_manual_transaction(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """Creates a manual expense entered directly by the user via UI."""
        txn_id = f"manual_{uuid.uuid4().hex[:10]}"
        now_iso = datetime.now(timezone.utc).isoformat()
        date_str = data.get("date") or datetime.now().strftime("%Y-%m-%d")
        month_key = date_str[:7]
        amount = float(data.get("amount") or 0.0)
        validated_category = validate_category_strict(data.get("category", "Misc"), db_or_conn=self.db)
        crec = resolve_category_record(validated_category, db_or_conn=self.db)

        txn = Transaction(
            txn_id=txn_id,
            sms_timestamp=now_iso,
            transaction_date=date_str,
            raw_sms=data.get("note", "Manual entry"),
            payment_mode=data.get("payment_mode", "UPI"),
            bank_name=(data.get("bank_name") or "").strip() or None,
            masked_account=normalize_masked_account(data.get("masked_account")),
            sms_amount=amount,
            final_amount=amount,
            merchant=data.get("merchant", "Custom Spend"),
            bill_amount=amount if data.get("bill_link") else None,
            category=validated_category,
            category_id=crec["category_id"] if crec else None,
            description=data.get("description", data.get("note", "")),
            user_note=data.get("note", ""),
            bill_link=data.get("bill_link", ""),
            is_spend=1,
            parse_check="OK (Manual Entry)",
            status="APPROVED",  # Manually entered expenses are immediately approved
            source="manual_ui",
            month_key=month_key,
            created_at=now_iso,
            updated_at=now_iso,
            approved_at=now_iso
        )
        self.db.add(txn)
        self.db.commit()
        self.db.refresh(txn)

        return self.get_transaction_detail(txn_id)

    def update_transaction(self, txn_id: str, data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        txn = self.txn_repo.get_by_txn_id(txn_id)
        if not txn:
            return None

        if "merchant" in data and data["merchant"]:
            txn.merchant = data["merchant"]
        if "category" in data and data["category"] is not None:
            txn.category = validate_category_strict(data["category"], db_or_conn=self.db)
            crec = resolve_category_record(txn.category, db_or_conn=self.db)
            txn.category_id = crec["category_id"] if crec else None
        if "amount" in data and data["amount"] is not None:
            txn.final_amount = float(data["amount"])
        if "payment_mode" in data and data["payment_mode"]:
            txn.payment_mode = data["payment_mode"]
        if "bank_name" in data:
            txn.bank_name = (data["bank_name"] or "").strip() or None
        if "masked_account" in data:
            txn.masked_account = normalize_masked_account(data["masked_account"])
        if "description" in data:
            txn.description = data["description"]
        if "date" in data and data["date"]:
            txn.transaction_date = data["date"]
            txn.month_key = data["date"][:7]

        txn.updated_at = datetime.now(timezone.utc).isoformat()
        self.db.commit()
        self.db.refresh(txn)

        return self.get_transaction_detail(txn_id)

    def delete_transaction(self, txn_id: str) -> bool:
        txn = self.txn_repo.get_by_txn_id(txn_id)
        if not txn:
            return False
        self.db.delete(txn)
        self.db.commit()
        return True
