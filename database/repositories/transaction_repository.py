"""
Transaction Repository
Handles persistence and querying of transactions in SQLite.
"""

import sqlite3
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any

from backend.core.categories import resolve_category_record, is_non_spend_category_marker


class TransactionRepository:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def _supports_category_id(self) -> bool:
        try:
            cols = {r[1] for r in self.conn.execute("PRAGMA table_info(transactions)").fetchall()}
            if "category_id" not in cols:
                return False
            tbl = self.conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='categories'"
            ).fetchone()
            return bool(tbl)
        except Exception:
            return False

    def _resolve_cat_id(self, cat_name: Optional[str]) -> Optional[str]:
        if not cat_name or not str(cat_name).strip() or is_non_spend_category_marker(cat_name):
            return None
        crec = resolve_category_record(cat_name, db_or_conn=self.conn)
        return crec["category_id"] if crec else None

    def upsert(
        self,
        data: Dict[str, Any],
        explicit_clear_fields: Optional[List[str]] = None
    ) -> str:
        """
        Inserts or updates a transaction by txn_id.
        Ensures existing values are not overridden by None, empty, or whitespace strings.
        Supports explicit clearing of fields when passed in explicit_clear_fields.
        Protects APPROVED status and approved final_amount from being reverted.
        """
        txn_id = data["txn_id"]
        now_iso = datetime.now(timezone.utc).isoformat()

        # Check existing record
        cur = self.conn.cursor()
        cur.execute("SELECT * FROM transactions WHERE txn_id = ?", (txn_id,))
        existing = cur.fetchone()

        if existing is None:
            # Insert
            fields = [
                "txn_id", "sms_timestamp", "transaction_date", "raw_sms", "payment_mode",
                "sms_amount", "final_amount", "merchant", "bill_amount", "category",
                "description", "user_note", "bill_file_id", "bill_link", "is_spend",
                "parse_check", "status", "telegram_msg_id", "source", "spreadsheet_id",
                "month_key", "bank_name", "masked_account", "sms_txn_type", "sms_txn_time",
                "created_at", "updated_at", "approved_at", "rejected_at"
            ]
            row_data = {f: data.get(f) for f in fields}
            if self._supports_category_id():
                fields.append("category_id")
                row_data["category_id"] = data.get("category_id") or self._resolve_cat_id(row_data.get("category"))
            if not row_data["created_at"]:
                row_data["created_at"] = now_iso
            if not row_data["updated_at"]:
                row_data["updated_at"] = now_iso
            if not row_data["status"]:
                row_data["status"] = "WAITING_INPUT"
            if row_data["is_spend"] is None:
                row_data["is_spend"] = 1
            if not row_data["month_key"] and row_data["transaction_date"]:
                row_data["month_key"] = row_data["transaction_date"][:7]

            cols = ", ".join(fields)
            placeholders = ", ".join(["?" for _ in fields])
            values = [row_data[f] for f in fields]
            cur.execute(f"INSERT INTO transactions ({cols}) VALUES ({placeholders})", values)
        else:
            # Update fields safely without overwriting populated data with blanks
            existing_dict = dict(existing)
            clear_set = set(explicit_clear_fields or [])
            update_fields = {}

            for k, v in data.items():
                if k == "txn_id":
                    continue

                # 1. Explicit clearing requested
                if k in clear_set:
                    update_fields[k] = v
                    continue

                # 2. None value: preserve existing DB value
                if v is None:
                    continue

                # 3. Blank or whitespace-only string: do NOT overwrite populated existing value
                if isinstance(v, str) and not v.strip():
                    existing_val = existing_dict.get(k)
                    if existing_val is not None and str(existing_val).strip():
                        # Preserve existing non-empty value
                        continue
                    else:
                        continue

                # 4. Reconcile status transitions: once APPROVED or IGNORED, do not revert to pending
                if k == "status":
                    existing_status = existing_dict.get("status")
                    if existing_status in ("APPROVED", "IGNORED") and v in [
                        "WAITING_INPUT", "READY_FOR_AI", "PROCESSING", "PENDING_APPROVAL"
                    ]:
                        # Preserve terminal human-reviewed status
                        continue
                    if existing_status == "APPROVED" and v == "IGNORED":
                        continue

                # 5. Final amount & is_spend preservation for approved/ignored expenses
                if k == "is_spend" and existing_dict.get("status") == "IGNORED":
                    update_fields["is_spend"] = 0
                    continue
                if k == "final_amount":
                    existing_status = existing_dict.get("status")
                    existing_amt = existing_dict.get("final_amount")
                    if existing_status == "APPROVED" and existing_amt is not None and existing_amt > 0:
                        if v is None or v == 0:
                            continue

                update_fields[k] = v

            update_fields["updated_at"] = now_iso
            if "category" in update_fields and "category_id" not in update_fields and self._supports_category_id():
                cid = self._resolve_cat_id(update_fields.get("category"))
                if cid is not None:
                    update_fields["category_id"] = cid

            if update_fields:
                set_clause = ", ".join([f"{k} = ?" for k in update_fields.keys()])
                values = list(update_fields.values()) + [txn_id]
                cur.execute(f"UPDATE transactions SET {set_clause} WHERE txn_id = ?", values)

        self.conn.commit()
        return txn_id

    def get_by_id(self, txn_id: str) -> Optional[Dict[str, Any]]:
        cur = self.conn.cursor()
        cur.execute("SELECT * FROM transactions WHERE txn_id = ?", (txn_id,))
        row = cur.fetchone()
        return dict(row) if row else None

    def get_all(
        self,
        status: Optional[str] = None,
        month_key: Optional[str] = None,
        limit: Optional[int] = None
    ) -> List[Dict[str, Any]]:
        query = "SELECT * FROM transactions WHERE 1=1"
        params: List[Any] = []
        if status:
            query += " AND status = ?"
            params.append(status)
        if month_key:
            query += " AND month_key = ?"
            params.append(month_key)
        query += " ORDER BY COALESCE(transaction_date, sms_timestamp, created_at) DESC"
        if limit:
            query += " LIMIT ?"
            params.append(limit)

        cur = self.conn.cursor()
        cur.execute(query, params)
        return [dict(r) for r in cur.fetchall()]

    def update_status(
        self,
        txn_id: str,
        new_status: str,
        final_amount: Optional[float] = None,
        approved_at: Optional[str] = None,
        rejected_at: Optional[str] = None
    ) -> bool:
        now_iso = datetime.now(timezone.utc).isoformat()
        cur = self.conn.cursor()
        updates = ["status = ?", "updated_at = ?"]
        params = [new_status, now_iso]

        if final_amount is not None:
            updates.append("final_amount = ?")
            params.append(final_amount)
        if approved_at is not None:
            updates.append("approved_at = ?")
            params.append(approved_at)
        if rejected_at is not None:
            updates.append("rejected_at = ?")
            params.append(rejected_at)

        params.append(txn_id)
        cur.execute(f"UPDATE transactions SET {', '.join(updates)} WHERE txn_id = ?", params)
        self.conn.commit()
        return cur.rowcount > 0

    def get_approved_expenses(self, month_key: Optional[str] = None) -> List[Dict[str, Any]]:
        query = "SELECT * FROM transactions WHERE status = 'APPROVED' AND is_spend = 1"
        params = []
        if month_key:
            query += " AND month_key = ?"
            params.append(month_key)
        query += " ORDER BY transaction_date DESC"
        cur = self.conn.cursor()
        cur.execute(query, params)
        return [dict(r) for r in cur.fetchall()]

    def count_by_status(self) -> Dict[str, int]:
        cur = self.conn.cursor()
        cur.execute("SELECT status, COUNT(*) as cnt FROM transactions GROUP BY status")
        counts = {r["status"]: r["cnt"] for r in cur.fetchall()}
        return counts
