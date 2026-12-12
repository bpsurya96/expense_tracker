"""
Inbox & Approval Triage API Router
Manages automated bank SMS transactions requiring human review.
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.core.database import get_db
from backend.services.approval_service import ApprovalService
from backend.services.product_service import ProductService
from backend.api.schemas.schemas import ApprovalRequest, RejectRequest, BillAdjustmentsRequest

router = APIRouter(prefix="/inbox", tags=["Inbox & Approvals"])

@router.get("")
def list_inbox(db: Session = Depends(get_db)):
    service = ApprovalService(db)
    items = service.list_inbox_items()
    return {
        "items": items,
        "count": len(items)
    }

@router.post("/{txn_id}/approve")
def approve_transaction(
    txn_id: str,
    payload: ApprovalRequest = ApprovalRequest(),
    db: Session = Depends(get_db)
):
    service = ApprovalService(db)
    try:
        result = service.approve_transaction(
            txn_id=txn_id,
            category=payload.category,
            merchant=payload.merchant,
            final_amount=payload.final_amount,
            description=payload.description
        )
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    if not result:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return {"ok": True, "transaction": result}

@router.post("/{txn_id}/items/approve-all")
def approve_all_bill_items(
    txn_id: str,
    db: Session = Depends(get_db)
):
    service = ApprovalService(db)
    result = service.approve_all_items(txn_id=txn_id)
    if not result:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return result


@router.put("/{txn_id}/adjustments")
def update_bill_adjustments(
    txn_id: str,
    payload: BillAdjustmentsRequest,
    db: Session = Depends(get_db),
):
    svc = ProductService(db)
    res = svc.set_bill_adjustments(
        txn_id=txn_id,
        gst=payload.gst,
        fees=payload.fees,
        discount=payload.discount,
    )
    if not res:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return res


@router.post("/{txn_id}/items/parse-note")
def parse_inbox_note_items(
    txn_id: str,
    db: Session = Depends(get_db)
):
    service = ApprovalService(db)
    result = service.parse_note_items(txn_id=txn_id)
    if not result:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return result


@router.post("/{txn_id}/reject")
def reject_transaction(
    txn_id: str,
    payload: RejectRequest = RejectRequest(),
    db: Session = Depends(get_db)
):
    service = ApprovalService(db)
    result = service.reject_transaction(txn_id=txn_id, reason=payload.reason)
    if not result:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return {"ok": True, "transaction": result}
