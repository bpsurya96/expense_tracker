"""
Category Service
Business logic for authoritative user-managed categories, usage analytics, and safe deletion.
"""

from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from backend.core.categories import normalize_category_name
from backend.repositories.category_repository import CategoryRepository


class CategoryService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = CategoryRepository(db)

    def list_categories(self, include_inactive: bool = True) -> Dict[str, Any]:
        cats = self.repo.list_all(include_inactive=include_inactive)
        stats = self.repo.get_usage_and_spend_stats()
        items: List[Dict[str, Any]] = []
        for cat in cats:
            s_by_id = stats.get(cat.category_id, {})
            s_by_name = stats.get(f"name:{cat.normalized_name}", {})
            txn_cnt = int(s_by_id.get("transaction_count", 0)) + int(s_by_name.get("transaction_count", 0))
            item_cnt = int(s_by_id.get("item_count", 0)) + int(s_by_name.get("item_count", 0))
            prod_cnt = int(s_by_id.get("product_count", 0)) + int(s_by_name.get("product_count", 0))
            total_spent = float(s_by_id.get("total_spent", 0.0)) + float(s_by_name.get("total_spent", 0.0))
            item_spent = float(s_by_id.get("item_spent", 0.0)) + float(s_by_name.get("item_spent", 0.0))
            items.append({
                "category_id": cat.category_id,
                "category_name": cat.category_name,
                "normalized_name": cat.normalized_name,
                "is_system": bool(cat.is_system),
                "is_active": bool(cat.is_active),
                "transaction_count": txn_cnt,
                "item_count": item_cnt,
                "product_count": prod_cnt,
                "total_spent": round(total_spent, 2),
                "item_spent": round(item_spent, 2),
                "can_delete": (not bool(cat.is_system)) and (txn_cnt + item_cnt + prod_cnt == 0),
                "created_at": cat.created_at,
                "updated_at": cat.updated_at,
            })

        active_names = [c["category_name"] for c in items if c["is_active"]]
        all_names = [c["category_name"] for c in items]
        return {
            "categories": items,
            "active_categories": active_names,
            "category_names": all_names,
        }

    def create_category(self, category_name: str) -> Dict[str, Any]:
        cat = self.repo.create_category(category_name)
        return {
            "ok": True,
            "category": {
                "category_id": cat.category_id,
                "category_name": cat.category_name,
                "normalized_name": cat.normalized_name,
                "is_system": bool(cat.is_system),
                "is_active": bool(cat.is_active),
                "transaction_count": 0,
                "item_count": 0,
                "product_count": 0,
                "total_spent": 0.0,
                "item_spent": 0.0,
                "can_delete": True,
                "created_at": cat.created_at,
                "updated_at": cat.updated_at,
            },
        }

    def update_category(
        self,
        category_id: str,
        category_name: Optional[str] = None,
        is_active: Optional[bool] = None,
    ) -> Dict[str, Any]:
        cat = self.repo.update_category(
            category_id=category_id,
            category_name=category_name,
            is_active=is_active,
        )
        return {
            "ok": True,
            "category": {
                "category_id": cat.category_id,
                "category_name": cat.category_name,
                "normalized_name": cat.normalized_name,
                "is_system": bool(cat.is_system),
                "is_active": bool(cat.is_active),
                "created_at": cat.created_at,
                "updated_at": cat.updated_at,
            },
        }

    def delete_category(
        self,
        category_id: str,
        reassign_to_category_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        return self.repo.delete_category_safe(
            category_id=category_id,
            reassign_to_category_id=reassign_to_category_id,
        )

    def resolve_id(self, category_name: str) -> Optional[str]:
        cat = self.repo.get_by_normalized_name(normalize_category_name(category_name))
        return cat.category_id if cat else None
