"""
Bill Item Repository
Handles persistence and querying of parsed receipt line items.
"""

import sqlite3
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any

class BillItemRepository:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def upsert(self, item: Dict[str, Any]) -> str:
        cur = self.conn.cursor()
        now_iso = datetime.now(timezone.utc).isoformat()
        item_id = item.get("item_id")
        created_at = item.get("created_at") or now_iso

        cur.execute("""
            INSERT INTO bill_items (item_id, txn_id, item_name, micro_category, quantity, unit, line_price, bill_link, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(item_id) DO UPDATE SET
                txn_id=excluded.txn_id,
                item_name=excluded.item_name,
                micro_category=excluded.micro_category,
                quantity=excluded.quantity,
                unit=excluded.unit,
                line_price=excluded.line_price,
                bill_link=excluded.bill_link
        """, (
            item_id,
            item["txn_id"],
            item["item_name"],
            item.get("micro_category", "Misc"),
            float(item.get("quantity", 1.0)),
            item.get("unit", "pcs"),
            float(item["line_price"]),
            item.get("bill_link", ""),
            created_at
        ))
        self.conn.commit()
        return item_id

    def insert_batch(self, items: List[Dict[str, Any]]) -> int:
        if not items:
            return 0
        cur = self.conn.cursor()
        now_iso = datetime.now(timezone.utc).isoformat()
        for item in items:
            item_id = item.get("item_id")
            created_at = item.get("created_at") or now_iso
            cur.execute("""
                INSERT INTO bill_items (item_id, txn_id, item_name, micro_category, quantity, unit, line_price, bill_link, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(item_id) DO UPDATE SET
                    txn_id=excluded.txn_id,
                    item_name=excluded.item_name,
                    micro_category=excluded.micro_category,
                    quantity=excluded.quantity,
                    unit=excluded.unit,
                    line_price=excluded.line_price,
                    bill_link=excluded.bill_link
            """, (
                item_id,
                item["txn_id"],
                item["item_name"],
                item.get("micro_category", "Misc"),
                float(item.get("quantity", 1.0)),
                item.get("unit", "pcs"),
                float(item["line_price"]),
                item.get("bill_link", ""),
                created_at
            ))
        self.conn.commit()
        return len(items)

    def get_by_txn_id(self, txn_id: str) -> List[Dict[str, Any]]:
        cur = self.conn.cursor()
        cur.execute("SELECT * FROM bill_items WHERE txn_id = ? ORDER BY item_id ASC", (txn_id,))
        return [dict(r) for r in cur.fetchall()]

    def get_all(self, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        query = """
            SELECT bi.*, t.transaction_date as date, t.merchant
            FROM bill_items bi
            LEFT JOIN transactions t ON bi.txn_id = t.txn_id
            ORDER BY COALESCE(t.transaction_date, bi.created_at) DESC
        """
        params = []
        if limit:
            query += " LIMIT ?"
            params.append(limit)
        cur = self.conn.cursor()
        cur.execute(query, params)
        return [dict(r) for r in cur.fetchall()]

    def delete_by_txn_id(self, txn_id: str) -> int:
        cur = self.conn.cursor()
        cur.execute("DELETE FROM bill_items WHERE txn_id = ?", (txn_id,))
        self.conn.commit()
        return cur.rowcount
