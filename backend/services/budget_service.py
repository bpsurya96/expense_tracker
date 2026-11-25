"""
Budget Domain Service
Calculates monthly budget pacing, category limits, utilization %, and overspending alerts.
"""

from datetime import datetime, date
import calendar
from typing import Dict, Any, Optional
from sqlalchemy.orm import Session
from sqlalchemy import func

from backend.core.categories import validate_transaction_category_strict
from backend.models.models import Transaction
from backend.repositories.budget_repository import BudgetRepository

class BudgetService:
    def __init__(self, db: Session):
        self.db = db
        self.budget_repo = BudgetRepository(db)

    def get_budget_overview(self, month_key: Optional[str] = None) -> Dict[str, Any]:
        """
        Returns full budget health:
        - Total allocated budget
        - Total spent this month
        - Remaining budget
        - Days elapsed in month vs days remaining
        - Category-by-category breakdown with utilization % and warning status
        """
        if not month_key:
            month_key = datetime.now().strftime("%Y-%m")

        year_int, month_int = map(int, month_key.split("-"))
        _, total_days = calendar.monthrange(year_int, month_int)
        today = date.today()

        if today.year == year_int and today.month == month_int:
            days_elapsed = today.day
        elif (today.year, today.month) > (year_int, month_int):
            days_elapsed = total_days
        else:
            days_elapsed = 0
        days_remaining = max(0, total_days - days_elapsed)
        month_progress_pct = round((days_elapsed / total_days) * 100, 1)

        # 1. Fetch budgets for this month
        budgets = self.budget_repo.get_monthly_budgets(month_key)
        budget_map = {b.category: float(b.amount_limit) for b in budgets}

        # 2. Query actual approved spending per category for this month
        actual_spend = self.db.query(
            Transaction.category,
            func.coalesce(func.sum(Transaction.final_amount), 0.0)
        ).filter(
            Transaction.status == "APPROVED",
            Transaction.is_spend == 1,
            Transaction.month_key == month_key
        ).group_by(Transaction.category).all()

        spend_map = {cat: float(amt) for cat, amt in actual_spend}

        # Combined categories
        all_categories = sorted(list(set(list(budget_map.keys()) + list(spend_map.keys()))))

        total_budget = sum(budget_map.values())
        total_spent = sum(spend_map.values())
        remaining = max(0.0, total_budget - total_spent)
        overall_utilization = round((total_spent / total_budget * 100), 1) if total_budget > 0 else 0.0

        category_cards = []
        for cat in all_categories:
            limit = budget_map.get(cat, 0.0)
            spent = spend_map.get(cat, 0.0)
            utilization = round((spent / limit * 100), 1) if limit > 0 else 100.0 if spent > 0 else 0.0
            
            # Health status: Healthy, Warning (>80%), Over (>100%)
            if limit == 0:
                status = "Unbudgeted"
                color = "neutral"
            elif utilization > 100.0:
                status = "Over Budget"
                color = "crimson"
            elif utilization >= 80.0:
                status = "Near Limit"
                color = "amber"
            else:
                status = "Healthy"
                color = "sage"

            category_cards.append({
                "category": cat,
                "limit": limit,
                "spent": spent,
                "remaining": max(0.0, limit - spent),
                "utilization_pct": min(utilization, 100.0),
                "exact_utilization": utilization,
                "status": status,
                "color": color
            })

        # Overall pacing health
        if total_budget == 0:
            pace_status = "No Budget Set"
        elif total_spent > total_budget:
            pace_status = "Over Budget"
        elif overall_utilization > month_progress_pct + 10:
            pace_status = "Pacing Fast"
        else:
            pace_status = "On Track"

        return {
            "month_key": month_key,
            "total_budget": total_budget,
            "total_spent": total_spent,
            "remaining": remaining,
            "overall_utilization_pct": overall_utilization,
            "days_elapsed": days_elapsed,
            "days_remaining": days_remaining,
            "total_days": total_days,
            "month_progress_pct": month_progress_pct,
            "pace_status": pace_status,
            "categories": category_cards
        }

    def set_budget(self, month_key: str, category: str, amount_limit: float) -> Dict[str, Any]:
        validated_category = validate_transaction_category_strict(category)
        budget = self.budget_repo.upsert_budget(month_key, validated_category, amount_limit)
        return {
            "id": budget.id,
            "month_key": budget.month_key,
            "category": budget.category,
            "amount_limit": budget.amount_limit,
            "updated_at": budget.updated_at
        }
