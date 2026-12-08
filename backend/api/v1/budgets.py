"""
Budgets API Router
Single overall monthly expense budget configuration, remaining balance, utilization %, and historical trends.
"""

from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.api.schemas.schemas import BudgetSetRequest
from backend.core.database import get_db
from backend.services.budget_service import BudgetService

router = APIRouter(prefix="/budgets", tags=["Budgets"])


@router.get("")
def get_budget_overview(
    month: Optional[str] = Query(None, description="Month key YYYY-MM"),
    db: Session = Depends(get_db),
):
    service = BudgetService(db)
    return service.get_budget_overview(month_key=month)


@router.get("/history")
def get_budget_history(
    months: int = Query(12, ge=1, le=60, description="Number of recent months to compare"),
    db: Session = Depends(get_db),
):
    service = BudgetService(db)
    return {
        "history": service.get_budget_history(months=months),
    }


@router.post("")
def set_monthly_budget(payload: BudgetSetRequest, db: Session = Depends(get_db)):
    service = BudgetService(db)
    try:
        return service.set_monthly_budget(
            month_key=payload.month_key,
            budget_amount=payload.resolved_amount,
            notes=payload.notes,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
