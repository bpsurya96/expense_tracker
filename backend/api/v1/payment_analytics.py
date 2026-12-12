"""
Payment Method, Card & UPI Account Analytics API Router
"""

from typing import Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.core.database import get_db
from backend.services.payment_analytics_service import PaymentAnalyticsService

router = APIRouter(prefix="/payment-analytics", tags=["Payment Analytics"])


@router.get("")
def get_payment_analytics(
    month: Optional[str] = Query(None),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    payment_mode: Optional[str] = Query(None),
    account: Optional[str] = Query(None),
    category: Optional[str] = Query(None),
    status: str = Query("APPROVED"),
    db: Session = Depends(get_db),
):
    return PaymentAnalyticsService(db).get_analytics(
        month=month,
        start_date=start_date,
        end_date=end_date,
        payment_mode=payment_mode,
        account_key=account,
        category=category,
        status=status,
    )
