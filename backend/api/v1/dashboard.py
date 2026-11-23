"""
Dashboard API Router
Provides aggregated KPI metrics, spending trends, and recent transactions.
"""

from typing import Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.core.database import get_db
from backend.services.analytics_service import AnalyticsService

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])

@router.get("/summary")
def get_dashboard_summary(
    month: Optional[str] = Query(None, description="Month key YYYY-MM"),
    db: Session = Depends(get_db)
):
    service = AnalyticsService(db)
    return service.get_dashboard_summary(month_key=month)
