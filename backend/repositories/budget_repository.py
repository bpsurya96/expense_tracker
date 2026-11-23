"""
Budget Repository
Handles persistence of category monthly budgets.
"""

from typing import List, Optional
from datetime import datetime, timezone
from sqlalchemy.orm import Session
from backend.models.models import Budget
from backend.repositories.base_repository import BaseRepository

class BudgetRepository(BaseRepository[Budget]):
    def __init__(self, db: Session):
        super().__init__(Budget, db)

    def get_by_month_and_category(self, month_key: str, category: str) -> Optional[Budget]:
        return self.db.query(Budget).filter(
            Budget.month_key == month_key,
            Budget.category == category
        ).first()

    def get_monthly_budgets(self, month_key: str) -> List[Budget]:
        return self.db.query(Budget).filter(Budget.month_key == month_key).all()

    def upsert_budget(self, month_key: str, category: str, amount_limit: float) -> Budget:
        now_iso = datetime.now(timezone.utc).isoformat()
        existing = self.get_by_month_and_category(month_key, category)
        if existing:
            existing.amount_limit = amount_limit
            existing.updated_at = now_iso
            self.db.commit()
            self.db.refresh(existing)
            return existing
        else:
            new_b = Budget(
                month_key=month_key,
                category=category,
                amount_limit=amount_limit,
                created_at=now_iso,
                updated_at=now_iso
            )
            self.db.add(new_b)
            self.db.commit()
            self.db.refresh(new_b)
            return new_b
