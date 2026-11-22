"""
Transaction Repository
Handles persistence and querying of transactions in SQLite.
"""

import sqlite3
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any

class TransactionRepository:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def upsert(self, data: Dict[str, Any]) -> str:
        """
        Inserts or updates a transaction by txn_id.
        Ensures existing values are not overridden by None/empty if not provided.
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
                "month_key", "created_at", "updated_at", "approved_at", "rejected_at"
            ]
            row_data = {f: data.get(f) for f in fields}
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
            # Update non-null fields
            update_fields = {}
            for k, v in data.items():
                if k != "txn_id" and v is not None:
                    update_fields[k] = v
            update_fields["updated_at"] = now_iso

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
        query = "SELECT * FROM transactions WHERE status = 'APPROVED'"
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
