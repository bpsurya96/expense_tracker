"""
Bill Item Repository
Handles persistence and micro-item grocery search.
"""

from typing import List, Optional
from sqlalchemy.orm import Session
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
        ).limit(limit).all()

    def insert_batch(self, items_data: List[dict]) -> int:
        count = 0
        for item in items_data:
            existing = self.db.query(BillItem).filter(BillItem.item_id == item["item_id"]).first()
            if not existing:
                b_item = BillItem(
                    item_id=item["item_id"],
                    txn_id=item["txn_id"],
                    item_name=item["item_name"],
                    micro_category=item.get("micro_category", "Misc"),
                    quantity=float(item.get("quantity") or 1.0),
                    unit=item.get("unit") or "pcs",
                    line_price=float(item.get("line_price") or 0.0),
                    bill_link=item.get("bill_link", ""),
                    created_at=item.get("created_at")
                )
                self.db.add(b_item)
                count += 1
        self.db.commit()
        return count
