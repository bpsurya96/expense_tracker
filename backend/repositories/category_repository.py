"""
Category Repository
Manages CRUD, normalization uniqueness checks, cascading renames, and safe reference-checked deletion.
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import func, text
from sqlalchemy.orm import Session

from backend.core.categories import (
    clean_category_display_name,
    is_non_spend_category_marker,
    make_category_id,
    normalize_category_name,
    seed_default_categories_sqlite,
)
from backend.models.models import (
    BillItem,
    Category,
    CategoryRule,
    Product,
    ProductAlias,
    ReceiptRecord,
    Transaction,
)
from backend.repositories.base_repository import BaseRepository


class CategoryRepository(BaseRepository[Category]):
    def __init__(self, db: Session):
        super().__init__(Category, db)

    def ensure_seeded(self) -> None:
        """Ensure the 10 system default categories exist."""
        conn = self.db.connection().connection.driver_connection
        try:
            seed_default_categories_sqlite(conn)
            self.db.flush()
        except Exception:
            pass

    def get_by_id(self, category_id: str) -> Optional[Category]:
        return self.db.query(Category).filter(Category.category_id == category_id).first()

    def get_by_normalized_name(self, normalized_name: str) -> Optional[Category]:
        return self.db.query(Category).filter(Category.normalized_name == normalized_name).first()

    def resolve(self, name_or_id: str) -> Optional[Category]:
        raw = str(name_or_id or "").strip()
        if not raw:
            return None
        by_id = self.get_by_id(raw)
        if by_id:
            return by_id
        return self.get_by_normalized_name(normalize_category_name(raw))

    def list_all(self, include_inactive: bool = True) -> List[Category]:
        q = self.db.query(Category)
        if not include_inactive:
            q = q.filter(Category.is_active == 1)
        return q.order_by(Category.is_system.desc(), Category.category_name.asc()).all()

    def create_category(self, category_name: str) -> Category:
        cleaned = clean_category_display_name(category_name)
        if not cleaned:
            raise ValueError("Category name cannot be empty.")
        if is_non_spend_category_marker(cleaned):
            raise ValueError(f"'{cleaned}' is reserved for non-spend classification markers.")
        norm = normalize_category_name(cleaned)
        existing = self.get_by_normalized_name(norm)
        if existing:
            raise ValueError(f"Category '{existing.category_name}' already exists.")

        now_iso = datetime.now(timezone.utc).isoformat()
        cat = Category(
            category_id=make_category_id(cleaned),
            category_name=cleaned,
            normalized_name=norm,
            is_system=0,
            is_active=1,
            created_at=now_iso,
            updated_at=now_iso,
        )
        self.db.add(cat)
        self.db.commit()
        self.db.refresh(cat)
        return cat

    def update_category(
        self,
        category_id: str,
        category_name: Optional[str] = None,
        is_active: Optional[bool] = None,
    ) -> Category:
        cat = self.get_by_id(category_id)
        if not cat:
            raise ValueError(f"Category '{category_id}' not found.")

        now_iso = datetime.now(timezone.utc).isoformat()
        old_name = cat.category_name

        if category_name is not None:
            cleaned = clean_category_display_name(category_name)
            if not cleaned:
                raise ValueError("Category name cannot be empty.")
            if is_non_spend_category_marker(cleaned):
                raise ValueError(f"'{cleaned}' is reserved for non-spend classification markers.")
            norm = normalize_category_name(cleaned)
            if cat.is_system and norm != cat.normalized_name:
                raise ValueError("Built-in system categories cannot be renamed.")
            dup = self.get_by_normalized_name(norm)
            if dup and dup.category_id != cat.category_id:
                raise ValueError(f"Category '{dup.category_name}' already exists.")

            if cleaned != old_name:
                cat.category_name = cleaned
                cat.normalized_name = norm
                # Cascade display name to referencing tables in the same transaction
                self.db.query(Transaction).filter(Transaction.category_id == cat.category_id).update(
                    {"category": cleaned, "updated_at": now_iso}, synchronize_session=False
                )
                self.db.query(BillItem).filter(BillItem.category_id == cat.category_id).update(
                    {"category": cleaned, "updated_at": now_iso}, synchronize_session=False
                )
                self.db.query(Product).filter(Product.category_id == cat.category_id).update(
                    {"category": cleaned, "updated_at": now_iso}, synchronize_session=False
                )
                self.db.query(ProductAlias).filter(ProductAlias.category_id == cat.category_id).update(
                    {"category": cleaned, "updated_at": now_iso}, synchronize_session=False
                )
                self.db.query(CategoryRule).filter(CategoryRule.category_id == cat.category_id).update(
                    {"default_category": cleaned, "updated_at": now_iso}, synchronize_session=False
                )
                self.db.query(ReceiptRecord).filter(ReceiptRecord.category_id == cat.category_id).update(
                    {"transaction_category": cleaned, "updated_at": now_iso}, synchronize_session=False
                )

        if is_active is not None:
            if not is_active and cat.normalized_name == "misc":
                raise ValueError("Fallback category 'Misc' must remain active.")
            cat.is_active = 1 if is_active else 0

        cat.updated_at = now_iso
        self.db.commit()
        self.db.refresh(cat)
        return cat

    def count_references(self, category: Category) -> Dict[str, int]:
        cid = category.category_id
        cname = category.category_name
        txns = self.db.query(func.count(Transaction.txn_id)).filter(
            (Transaction.category_id == cid) | (Transaction.category == cname)
        ).scalar() or 0
        items = self.db.query(func.count(BillItem.item_id)).filter(
            (BillItem.category_id == cid) | (BillItem.category == cname)
        ).scalar() or 0
        prods = self.db.query(func.count(Product.product_id)).filter(
            (Product.category_id == cid) | (Product.category == cname)
        ).scalar() or 0
        aliases = self.db.query(func.count(ProductAlias.id)).filter(
            (ProductAlias.category_id == cid) | (ProductAlias.category == cname)
        ).scalar() or 0
        rules = self.db.query(func.count(CategoryRule.id)).filter(
            (CategoryRule.category_id == cid) | (CategoryRule.default_category == cname)
        ).scalar() or 0
        receipts = self.db.query(func.count(ReceiptRecord.receipt_id)).filter(
            (ReceiptRecord.category_id == cid) | (ReceiptRecord.transaction_category == cname)
        ).scalar() or 0
        return {
            "transactions": int(txns),
            "bill_items": int(items),
            "products": int(prods),
            "product_aliases": int(aliases),
            "category_rules": int(rules),
            "receipts": int(receipts),
            "total": int(txns + items + prods + aliases + rules + receipts),
        }

    def get_usage_and_spend_stats(self) -> Dict[str, Dict[str, Any]]:
        """Aggregate transaction/item counts and approved spend per category_id and category name."""
        stats: Dict[str, Dict[str, Any]] = {}

        txn_rows = self.db.execute(
            text(
                """
                SELECT COALESCE(category_id, ''), COALESCE(category, ''),
                       COUNT(*),
                       COALESCE(SUM(CASE WHEN status='APPROVED' AND is_spend=1 THEN COALESCE(final_amount, bill_amount, sms_amount, 0.0) ELSE 0.0 END), 0.0)
                FROM transactions
                WHERE COALESCE(category, '') != ''
                GROUP BY category_id, category;
                """
            )
        ).fetchall()
        for cid, cname, cnt, spend in txn_rows:
            key = cid or f"name:{normalize_category_name(cname)}"
            entry = stats.setdefault(key, {"transaction_count": 0, "item_count": 0, "product_count": 0, "total_spent": 0.0, "item_spent": 0.0})
            entry["transaction_count"] += int(cnt or 0)
            entry["total_spent"] += float(spend or 0.0)

        item_rows = self.db.execute(
            text(
                """
                SELECT COALESCE(b.category_id, ''), COALESCE(b.category, ''),
                       COUNT(*),
                       COALESCE(SUM(CASE WHEN t.status='APPROVED' AND t.is_spend=1 THEN COALESCE(b.line_price, 0.0) ELSE 0.0 END), 0.0)
                FROM bill_items b
                JOIN transactions t ON b.txn_id = t.txn_id
                GROUP BY b.category_id, b.category;
                """
            )
        ).fetchall()
        for cid, cname, cnt, spend in item_rows:
            key = cid or f"name:{normalize_category_name(cname)}"
            entry = stats.setdefault(key, {"transaction_count": 0, "item_count": 0, "product_count": 0, "total_spent": 0.0, "item_spent": 0.0})
            entry["item_count"] += int(cnt or 0)
            entry["item_spent"] += float(spend or 0.0)

        prod_rows = self.db.execute(
            text(
                """
                SELECT COALESCE(category_id, ''), COALESCE(category, ''), COUNT(*)
                FROM products
                GROUP BY category_id, category;
                """
            )
        ).fetchall()
        for cid, cname, cnt in prod_rows:
            key = cid or f"name:{normalize_category_name(cname)}"
            entry = stats.setdefault(key, {"transaction_count": 0, "item_count": 0, "product_count": 0, "total_spent": 0.0, "item_spent": 0.0})
            entry["product_count"] += int(cnt or 0)

        return stats

    def delete_category_safe(
        self,
        category_id: str,
        reassign_to_category_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        cat = self.get_by_id(category_id)
        if not cat:
            raise ValueError(f"Category '{category_id}' not found.")
        if cat.is_system:
            raise ValueError(f"System category '{cat.category_name}' cannot be deleted. You can deactivate it instead.")

        refs = self.count_references(cat)
        now_iso = datetime.now(timezone.utc).isoformat()
        reassigned_count = 0

        if refs["total"] > 0:
            if not reassign_to_category_id:
                raise PermissionError(
                    f"Cannot delete category '{cat.category_name}' because it is referenced by "
                    f"{refs['transactions']} transactions, {refs['bill_items']} receipt items, "
                    f"and {refs['products']} products. Choose a reassignment category first."
                )
            target = self.resolve(reassign_to_category_id)
            if not target:
                raise ValueError(f"Reassignment target category '{reassign_to_category_id}' not found.")
            if target.category_id == cat.category_id:
                raise ValueError("Reassignment target category must be different from the category being deleted.")
            if not target.is_active:
                raise ValueError(f"Reassignment target category '{target.category_name}' must be active.")

            cid = cat.category_id
            cname = cat.category_name
            tcid = target.category_id
            tcname = target.category_name

            self.db.query(Transaction).filter(
                (Transaction.category_id == cid) | (Transaction.category == cname)
            ).update({"category": tcname, "category_id": tcid, "updated_at": now_iso}, synchronize_session=False)
            self.db.query(BillItem).filter(
                (BillItem.category_id == cid) | (BillItem.category == cname)
            ).update({"category": tcname, "category_id": tcid, "updated_at": now_iso}, synchronize_session=False)
            self.db.query(Product).filter(
                (Product.category_id == cid) | (Product.category == cname)
            ).update({"category": tcname, "category_id": tcid, "updated_at": now_iso}, synchronize_session=False)
            self.db.query(ProductAlias).filter(
                (ProductAlias.category_id == cid) | (ProductAlias.category == cname)
            ).update({"category": tcname, "category_id": tcid, "updated_at": now_iso}, synchronize_session=False)
            self.db.query(CategoryRule).filter(
                (CategoryRule.category_id == cid) | (CategoryRule.default_category == cname)
            ).update({"default_category": tcname, "category_id": tcid, "updated_at": now_iso}, synchronize_session=False)
            self.db.query(ReceiptRecord).filter(
                (ReceiptRecord.category_id == cid) | (ReceiptRecord.transaction_category == cname)
            ).update({"transaction_category": tcname, "category_id": tcid, "updated_at": now_iso}, synchronize_session=False)
            reassigned_count = refs["total"]

        deleted_name = cat.category_name
        self.db.delete(cat)
        self.db.commit()
        return {
            "ok": True,
            "deleted_category_id": category_id,
            "deleted_category_name": deleted_name,
            "reassigned_references": reassigned_count,
            "reassigned_to": reassign_to_category_id,
            "references_before_delete": refs,
        }
