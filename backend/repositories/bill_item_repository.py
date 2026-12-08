"""
Bill Item Repository
Handles persistence and micro-item grocery search.
"""

from typing import List
from datetime import datetime, timezone
from sqlalchemy.orm import Session
from backend.core.categories import resolve_ai_category, resolve_category_record
from backend.models.models import BillItem
from backend.repositories.base_repository import BaseRepository

class BillItemRepository(BaseRepository[BillItem]):
    def __init__(self, db: Session):
        super().__init__(BillItem, db)

    def get_by_txn_id(self, txn_id: str) -> List[BillItem]:
        return self.db.query(BillItem).filter(BillItem.txn_id == txn_id).all()

    def search_items(self, term: str, limit: int = 50) -> List[BillItem]:
        return self.db.query(BillItem).filter(
            BillItem.item_name.ilike(f"%{term}%")
            | BillItem.normalized_name.ilike(f"%{term}%")
            | BillItem.original_description.ilike(f"%{term}%")
        ).limit(limit).all()

    def insert_batch(self, items_data: List[dict]) -> int:
        count = 0
        now_iso = datetime.now(timezone.utc).isoformat()
        for item in items_data:
            existing = self.db.query(BillItem).filter(BillItem.item_id == item["item_id"]).first()
            if not existing:
                cat_name, _ = resolve_ai_category(item.get("category") or "Misc", db_or_conn=self.db)
                cat_rec = resolve_category_record(cat_name, db_or_conn=self.db)
                cat_id = cat_rec["category_id"] if cat_rec else "cat_misc"
                b_item = BillItem(
                    item_id=item["item_id"],
                    txn_id=item["txn_id"],
                    item_name=item["item_name"],
                    original_description=item.get("original_description") or item["item_name"],
                    normalized_name=item.get("normalized_name") or item["item_name"],
                    product_id=item.get("product_id"),
                    brand=item.get("brand"),
                    variant=item.get("variant"),
                    category=cat_name,
                    category_id=cat_id,
                    quantity=float(item.get("quantity") or 1.0),
                    unit=item.get("unit") or "pcs",
                    normalized_quantity=item.get("normalized_quantity"),
                    normalized_unit=item.get("normalized_unit"),
                    unit_price=item.get("unit_price"),
                    line_price=float(item.get("line_price") or 0.0),
                    item_type=item.get("item_type") or "PRODUCT",
                    ai_confidence=item.get("ai_confidence"),
                    verified_by_user=int(item.get("verified_by_user") or 0),
                    bill_link=item.get("bill_link", ""),
                    created_at=item.get("created_at") or now_iso,
                    updated_at=item.get("updated_at") or now_iso,
                )
                self.db.add(b_item)
                count += 1
        self.db.commit()
        return count
