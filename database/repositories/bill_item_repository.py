"""
Bill Item Repository
Handles persistence and querying of parsed receipt line items.
"""

import sqlite3
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any

from backend.core.categories import resolve_ai_category, resolve_category_record

class BillItemRepository:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def _has_extended_columns(self) -> bool:
        cur = self.conn.cursor()
        cur.execute("PRAGMA table_info(bill_items);")
        cols = {row[1] for row in cur.fetchall()}
        return "normalized_name" in cols

    def upsert(self, item: Dict[str, Any]) -> str:
        cur = self.conn.cursor()
        now_iso = datetime.now(timezone.utc).isoformat()
        item_id = item.get("item_id")
        created_at = item.get("created_at") or now_iso
        cat_name, _ = resolve_ai_category(item.get("category") or "Misc", db_or_conn=self.conn)
        cat_rec = resolve_category_record(cat_name, db_or_conn=self.conn)
        cat_id = cat_rec["category_id"] if cat_rec else "cat_misc"

        if self._has_extended_columns():
            cur.execute("""
                INSERT INTO bill_items (
                    item_id, txn_id, item_name, original_description, normalized_name,
                    product_id, brand, variant, category, category_id, quantity, unit,
                    normalized_quantity, normalized_unit, unit_price, line_price,
                    item_type, ai_confidence, verified_by_user, bill_link, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(item_id) DO UPDATE SET
                    txn_id=excluded.txn_id,
                    item_name=excluded.item_name,
                    original_description=excluded.original_description,
                    normalized_name=excluded.normalized_name,
                    product_id=excluded.product_id,
                    brand=excluded.brand,
                    variant=excluded.variant,
                    category=excluded.category,
                    category_id=excluded.category_id,
                    quantity=excluded.quantity,
                    unit=excluded.unit,
                    normalized_quantity=excluded.normalized_quantity,
                    normalized_unit=excluded.normalized_unit,
                    unit_price=excluded.unit_price,
                    line_price=excluded.line_price,
                    item_type=excluded.item_type,
                    ai_confidence=excluded.ai_confidence,
                    verified_by_user=excluded.verified_by_user,
                    bill_link=excluded.bill_link,
                    updated_at=excluded.updated_at
            """, (
                item_id,
                item["txn_id"],
                item["item_name"],
                item.get("original_description") or item["item_name"],
                item.get("normalized_name") or item["item_name"],
                item.get("product_id"),
                item.get("brand"),
                item.get("variant"),
                cat_name,
                cat_id,
                float(item.get("quantity", 1.0)),
                item.get("unit", "pcs"),
                item.get("normalized_quantity"),
                item.get("normalized_unit"),
                item.get("unit_price"),
                float(item["line_price"]),
                item.get("item_type", "PRODUCT"),
                item.get("ai_confidence"),
                int(item.get("verified_by_user", 0)),
                item.get("bill_link", ""),
                created_at,
                item.get("updated_at") or now_iso,
            ))
        else:
            cur.execute("""
                INSERT INTO bill_items (item_id, txn_id, item_name, category, category_id, quantity, unit, line_price, bill_link, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(item_id) DO UPDATE SET
                    txn_id=excluded.txn_id,
                    item_name=excluded.item_name,
                    category=excluded.category,
                    category_id=excluded.category_id,
                    quantity=excluded.quantity,
                    unit=excluded.unit,
                    line_price=excluded.line_price,
                    bill_link=excluded.bill_link
            """, (
                item_id,
                item["txn_id"],
                item["item_name"],
                cat_name,
                cat_id,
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
        for item in items:
            self.upsert(item)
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
