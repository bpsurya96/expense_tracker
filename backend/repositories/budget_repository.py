"""
Budget Repository
Handles persistence of single overall monthly expense budgets.
"""

from datetime import datetime, timezone
from typing import List, Optional

from sqlalchemy.orm import Session

from backend.models.models import MonthlyBudget
from backend.repositories.base_repository import BaseRepository


class BudgetRepository(BaseRepository[MonthlyBudget]):
    def __init__(self, db: Session):
        super().__init__(MonthlyBudget, db)

    def get_by_month(self, month_key: str) -> Optional[MonthlyBudget]:
        return (
            self.db.query(MonthlyBudget)
            .filter(MonthlyBudget.month_key == month_key)
            .first()
        )

    def list_all(self, limit: int = 24) -> List[MonthlyBudget]:
        return (
            self.db.query(MonthlyBudget)
            .order_by(MonthlyBudget.month_key.desc())
            .limit(limit)
            .all()
        )

    def upsert_monthly_budget(
        self,
        month_key: str,
        budget_amount: float,
        notes: Optional[str] = None,
    ) -> MonthlyBudget:
        now_iso = datetime.now(timezone.utc).isoformat()
        existing = self.get_by_month(month_key)
        clean_amount = round(float(budget_amount), 2)
        if existing:
            existing.budget_amount = clean_amount
            if notes is not None:
                existing.notes = notes
            existing.updated_at = now_iso
            self.db.commit()
            self.db.refresh(existing)
            return existing

        new_b = MonthlyBudget(
            month_key=month_key,
            budget_amount=clean_amount,
            notes=notes,
            created_at=now_iso,
            updated_at=now_iso,
        )
        self.db.add(new_b)
        self.db.commit()
        self.db.refresh(new_b)
        return new_b
