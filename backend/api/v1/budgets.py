"""
Budgets API Router
Category budget limits, monthly utilization %, and pacing status.
"""

from typing import Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.core.database import get_db
from backend.services.budget_service import BudgetService
from backend.api.schemas.schemas import BudgetSetRequest

router = APIRouter(prefix="/budgets", tags=["Budgets"])

@router.get("")
def get_budgets(
    month: Optional[str] = Query(None, description="Month key YYYY-MM"),
    db: Session = Depends(get_db)
):
    service = BudgetService(db)
    return service.get_budget_overview(month_key=month)

@router.post("")
def set_budget(payload: BudgetSetRequest, db: Session = Depends(get_db)):
    service = BudgetService(db)
    return service.set_budget(
        month_key=payload.month_key,
        category=payload.category,
        amount_limit=payload.amount_limit
    )
