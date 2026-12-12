"""
Transactions API Router
CRUD operations, search, and multi-faceted filtering.
"""

from typing import Optional
from fastapi import APIRouter, Depends, Query, HTTPException, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from backend.core.database import get_db
from backend.services.transaction_service import TransactionService
from backend.api.schemas.schemas import TransactionCreate, TransactionUpdate

router = APIRouter(prefix="/transactions", tags=["Transactions"])


@router.get("")
def list_transactions(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    status: Optional[str] = Query("APPROVED"),
    category: Optional[str] = Query(None),
    merchant: Optional[str] = Query(None),
    month: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    payment_mode: Optional[str] = Query(None),
    account: Optional[str] = Query(None),
    db: Session = Depends(get_db)
):
    service = TransactionService(db)
    return service.list_transactions(
        page=page,
        page_size=page_size,
        status=status,
        category=category,
        merchant=merchant,
        month_key=month,
        search=search,
        start_date=start_date,
        end_date=end_date,
        payment_mode=payment_mode,
        account_key=account,
    )


@router.get("/export")
def export_transactions_csv(
    status: Optional[str] = Query("APPROVED"),
    category: Optional[str] = Query(None),
    merchant: Optional[str] = Query(None),
    month: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    payment_mode: Optional[str] = Query(None),
    account: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    service = TransactionService(db)
    csv_text = service.export_transactions_csv(
        status=status,
        category=category,
        merchant=merchant,
        month_key=month,
        search=search,
        start_date=start_date,
        end_date=end_date,
        payment_mode=payment_mode,
        account_key=account,
    )
    safe_month = "".join(c for c in (month or "all") if c.isalnum() or c in ("-", "_")) or "all"
    filename = f"Expense_Report_{safe_month}.csv"
    return Response(
        content=csv_text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )

@router.get("/{txn_id}")
def get_transaction(txn_id: str, db: Session = Depends(get_db)):
    service = TransactionService(db)
    detail = service.get_transaction_detail(txn_id)
    if not detail:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return detail

@router.post("", status_code=status.HTTP_201_CREATED)
def create_transaction(payload: TransactionCreate, db: Session = Depends(get_db)):
    service = TransactionService(db)
    try:
        return service.create_manual_transaction(payload.model_dump())
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))

@router.put("/{txn_id}")
def update_transaction(txn_id: str, payload: TransactionUpdate, db: Session = Depends(get_db)):
    service = TransactionService(db)
    try:
        updated = service.update_transaction(txn_id, payload.model_dump(exclude_unset=True))
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    if not updated:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return updated

@router.delete("/{txn_id}")
def delete_transaction(txn_id: str, db: Session = Depends(get_db)):
    service = TransactionService(db)
    success = service.delete_transaction(txn_id)
    if not success:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return {"ok": True, "deleted_txn_id": txn_id}
