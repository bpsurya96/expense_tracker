"""
Transaction Repository
Handles transactional operations, multi-faceted filtering, search, and status preservation.
"""

from typing import Optional, List, Dict, Any, Tuple
from datetime import datetime, timezone
from sqlalchemy import or_, desc, func, exists
from sqlalchemy.orm import Session

from backend.models.models import Transaction, BillItem
from backend.repositories.base_repository import BaseRepository
from backend.services.sms_parser import normalize_masked_account, normalize_payment_mode

PENDING_STATUSES = ("WAITING_INPUT", "READY_FOR_AI", "PROCESSING", "PENDING_APPROVAL")


class TransactionRepository(BaseRepository[Transaction]):
    def __init__(self, db: Session):
        super().__init__(Transaction, db)

    def get_by_txn_id(self, txn_id: str) -> Optional[Transaction]:
        return self.db.query(Transaction).filter(Transaction.txn_id == txn_id).first()

    def _apply_filters(
        self,
        query,
        status: Optional[str] = "APPROVED",
        category: Optional[str] = None,
        merchant: Optional[str] = None,
        month_key: Optional[str] = None,
        search: Optional[str] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        payment_mode: Optional[str] = None,
        account_key: Optional[str] = None,
        is_spend_only: bool = True,
    ):
        effective_status = (status or "APPROVED").strip().upper()

        if effective_status == "ALL":
            pass
        elif effective_status == "PENDING":
            query = query.filter(Transaction.status.in_(PENDING_STATUSES))
        elif effective_status == "IGNORED":
            query = query.filter(Transaction.status == "IGNORED")
        else:
            query = query.filter(Transaction.status == effective_status)
            if is_spend_only and effective_status == "APPROVED":
                query = query.filter(Transaction.is_spend == 1)

        if category and category != "All Categories":
            query = query.filter(Transaction.category == category)

        if merchant and merchant != "All Merchants":
            query = query.filter(Transaction.merchant.ilike(f"%{merchant}%"))

        if month_key and month_key != "All Months":
            query = query.filter(Transaction.month_key == month_key)

        if start_date:
            query = query.filter(
                func.coalesce(Transaction.transaction_date, func.substr(Transaction.sms_timestamp, 1, 10)) >= start_date
            )

        if end_date:
            query = query.filter(
                func.coalesce(Transaction.transaction_date, func.substr(Transaction.sms_timestamp, 1, 10)) <= end_date
            )

        if payment_mode and payment_mode not in ("All", "All Modes", "All Payment Modes"):
            norm_pm = normalize_payment_mode(payment_mode)
            query = query.filter(func.lower(func.coalesce(Transaction.payment_mode, "UPI")) == norm_pm.lower())

        if account_key and account_key not in ("All", "All Accounts", "All Cards & Accounts"):
            parts = str(account_key).split("|", 2)
            if len(parts) == 3:
                k_mode, k_bank, k_mask = parts
                if k_mode:
                    query = query.filter(
                        func.lower(func.coalesce(Transaction.payment_mode, "UPI")) == k_mode.strip().lower()
                    )
                if k_bank.strip():
                    query = query.filter(
                        func.lower(func.coalesce(Transaction.bank_name, "")) == k_bank.strip().lower()
                    )
                else:
                    query = query.filter(or_(Transaction.bank_name.is_(None), Transaction.bank_name == ""))
                if k_mask.strip() and k_mask.strip() != "Unlinked":
                    norm_m = normalize_masked_account(k_mask.strip())
                    digits = norm_m[2:] if norm_m and norm_m.startswith("XX") else k_mask.strip()
                    query = query.filter(
                        or_(
                            Transaction.masked_account == norm_m,
                            Transaction.masked_account == k_mask.strip(),
                            Transaction.masked_account.ilike(f"%{digits}"),
                        )
                    )
                else:
                    query = query.filter(or_(Transaction.masked_account.is_(None), Transaction.masked_account == ""))

        if search and search.strip():
            term = f"%{search.strip()}%"
            line_item_match = exists().where(
                (BillItem.txn_id == Transaction.txn_id)
                & or_(
                    BillItem.item_name.ilike(term),
                    BillItem.category.ilike(term),
                )
            )
            query = query.filter(
                or_(
                    Transaction.merchant.ilike(term),
                    Transaction.description.ilike(term),
                    Transaction.user_note.ilike(term),
                    Transaction.category.ilike(term),
                    Transaction.raw_sms.ilike(term),
                    line_item_match,
                )
            )
        return query

    def list_filtered(
        self,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = "APPROVED",
        category: Optional[str] = None,
        merchant: Optional[str] = None,
        month_key: Optional[str] = None,
        search: Optional[str] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        payment_mode: Optional[str] = None,
        account_key: Optional[str] = None,
        is_spend_only: bool = True
    ) -> Tuple[List[Transaction], int]:
        """Returns (transactions_list, total_count) matching query filters."""
        query = self._apply_filters(
            self.db.query(Transaction),
            status=status,
            category=category,
            merchant=merchant,
            month_key=month_key,
            search=search,
            start_date=start_date,
            end_date=end_date,
            payment_mode=payment_mode,
            account_key=account_key,
            is_spend_only=is_spend_only,
        )

        total_count = query.count()

        # Order by transaction date descending, then txn_id for deterministic pagination
        items = query.order_by(
            desc(func.coalesce(Transaction.transaction_date, func.substr(Transaction.sms_timestamp, 1, 10))),
            desc(Transaction.created_at),
            Transaction.txn_id
        ).offset(offset).limit(limit).all()

        return items, total_count

    def sum_filtered_amounts(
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
        is_spend_only: bool = True,
        approved_only: bool = False,
    ) -> float:
        query = self._apply_filters(
            self.db.query(
                func.coalesce(
                    func.sum(func.coalesce(Transaction.final_amount, Transaction.sms_amount, 0.0)),
                    0.0,
                )
            ),
            status=status,
            category=category,
            merchant=merchant,
            month_key=month_key,
            search=search,
            start_date=start_date,
            end_date=end_date,
            payment_mode=payment_mode,
            account_key=account_key,
            is_spend_only=is_spend_only,
        )
        if approved_only:
            query = query.filter(Transaction.status == "APPROVED", Transaction.is_spend == 1)
        return float(query.scalar() or 0.0)

    def list_all_for_export(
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
        is_spend_only: bool = True,
    ) -> List[Transaction]:
        query = self._apply_filters(
            self.db.query(Transaction),
            status=status,
            category=category,
            merchant=merchant,
            month_key=month_key,
            search=search,
            start_date=start_date,
            end_date=end_date,
            payment_mode=payment_mode,
            account_key=account_key,
            is_spend_only=is_spend_only,
        )
        rows = query.order_by(
            desc(func.coalesce(Transaction.transaction_date, func.substr(Transaction.sms_timestamp, 1, 10))),
            desc(Transaction.created_at),
            Transaction.txn_id
        ).all()
        # Deduplicate defensively by txn_id
        seen = set()
        deduped = []
        for row in rows:
            if row.txn_id not in seen:
                seen.add(row.txn_id)
                deduped.append(row)
        return deduped

    def get_inbox_queue(self) -> List[Transaction]:
        """Returns transactions pending input or approval."""
        return self.db.query(Transaction).filter(
            Transaction.status.in_(["WAITING_INPUT", "READY_FOR_AI", "PROCESSING", "PENDING_APPROVAL"])
        ).order_by(desc(Transaction.created_at)).all()

    def upsert(self, data: Dict[str, Any]) -> Transaction:
        """
        Inserts or safely updates a transaction.
        Preserves APPROVED status and final_amount immutability.
        """
        txn_id = data["txn_id"]
        now_iso = datetime.now(timezone.utc).isoformat()

        existing = self.get_by_txn_id(txn_id)
        if existing is None:
            from backend.core.categories import resolve_category_record
            cat_val = data.get("category") or "Misc"
            crec = resolve_category_record(cat_val, db_or_conn=self.db)
            # Create new
            txn = Transaction(
                txn_id=txn_id,
                sms_timestamp=data.get("sms_timestamp"),
                transaction_date=data.get("transaction_date") or (str(data.get("sms_timestamp", ""))[:10] or None),
                raw_sms=data.get("raw_sms"),
                payment_mode=data.get("payment_mode") or "UPI",
                sms_amount=data.get("sms_amount"),
                final_amount=data.get("final_amount") or data.get("sms_amount"),
                merchant=data.get("merchant"),
                bill_amount=data.get("bill_amount"),
                category=cat_val,
                category_id=data.get("category_id") or (crec["category_id"] if crec else None),
                description=data.get("description"),
                user_note=data.get("user_note"),
                bill_file_id=data.get("bill_file_id"),
                bill_link=data.get("bill_link"),
                is_spend=data.get("is_spend", 1),
                parse_check=data.get("parse_check"),
                status=data.get("status") or "WAITING_INPUT",
                telegram_msg_id=data.get("telegram_msg_id"),
                source=data.get("source") or "android_sms",
                spreadsheet_id=data.get("spreadsheet_id"),
                month_key=data.get("month_key") or (str(data.get("transaction_date", ""))[:7] or None),
                bank_name=data.get("bank_name"),
                masked_account=normalize_masked_account(data.get("masked_account")),
                sms_txn_type=data.get("sms_txn_type"),
                sms_txn_time=data.get("sms_txn_time"),
                created_at=data.get("created_at") or now_iso,
                updated_at=data.get("updated_at") or now_iso
            )
            self.db.add(txn)
            self.db.commit()
            self.db.refresh(txn)
            return txn
        else:
            # Safe update without wiping populated fields with blanks
            for key, val in data.items():
                if key == "txn_id" or val is None:
                    continue
                if isinstance(val, str) and not val.strip():
                    continue
                # Status preservation: once APPROVED or IGNORED, do not revert to pending
                if key == "status" and existing.status in ("APPROVED", "IGNORED") and val in (
                    "WAITING_INPUT", "READY_FOR_AI", "PROCESSING", "PENDING_APPROVAL"
                ):
                    continue
                if key == "is_spend" and existing.status == "IGNORED":
                    existing.is_spend = 0
                    continue
                # Final amount preservation
                if key == "final_amount" and existing.status == "APPROVED" and existing.final_amount:
                    continue
                setattr(existing, key, val)
                if key == "category" and "category_id" not in data:
                    from backend.core.categories import resolve_category_record, is_non_spend_category_marker
                    if val and not is_non_spend_category_marker(val):
                        crec = resolve_category_record(val, db_or_conn=self.db)
                        existing.category_id = crec["category_id"] if crec else None
                    else:
                        existing.category_id = None

            existing.updated_at = now_iso
            self.db.commit()
            self.db.refresh(existing)
            return existing

    def update_status(self, txn_id: str, new_status: str, final_amount: Optional[float] = None) -> Optional[Transaction]:
        txn = self.get_by_txn_id(txn_id)
        if txn:
            txn.status = new_status
            txn.updated_at = datetime.now(timezone.utc).isoformat()
            if new_status == "APPROVED":
                txn.approved_at = datetime.now(timezone.utc).isoformat()
                if final_amount is not None:
                    txn.final_amount = final_amount
                elif not txn.final_amount:
                    txn.final_amount = txn.bill_amount or txn.sms_amount
            elif new_status == "IGNORED":
                txn.rejected_at = datetime.now(timezone.utc).isoformat()
                txn.is_spend = 0
            self.db.commit()
            self.db.refresh(txn)
        return txn
