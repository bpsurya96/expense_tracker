"""
Receipts & Line-Item Management API Router
Handles:
- Two-step receipt upload & AI extraction preview (JPG, JPEG, PNG, PDF, multi-page)
- Receipt financial review, confirmation, rejection, and duplicate checks
- Serving stored original receipt image/PDF files securely
- Individual receipt item correction, addition, and deletion
"""

from typing import Optional, List
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from backend.core.categories import validate_micro_category_strict, validate_transaction_category_strict
from backend.core.database import get_db
from backend.services.product_service import ProductService
from backend.services.receipt_service import ReceiptService

router = APIRouter(prefix="/receipts", tags=["Receipts & Line Items"])


class ReceiptItemInput(BaseModel):
    name: str = Field(min_length=1)
    original_description: Optional[str] = None
    normalized_name: Optional[str] = None
    brand: Optional[str] = None
    variant: Optional[str] = None
    pack_size: Optional[str] = None
    micro_category: str = Field(default="Misc")
    qty: float = Field(default=1.0, gt=0)
    unit: str = Field(default="pcs")
    unit_price: Optional[float] = None
    original_price: Optional[float] = None
    discount: float = Field(default=0.0, ge=0)
    tax: Optional[float] = None
    price: float
    item_type: str = Field(default="PRODUCT")
    verified_by_user: Optional[bool] = None
    match_confidence: Optional[float] = None
    match_reason: Optional[str] = None

    @field_validator("micro_category")
    @classmethod
    def check_micro_category(cls, v: str) -> str:
        return validate_micro_category_strict(v)


class ReceiptDiscountInput(BaseModel):
    type: str = Field(default="invoice")
    label: str = Field(default="Discount")
    amount: float = Field(ge=0)
    allocated_to_items: bool = False


class ReceiptConfirmRequest(BaseModel):
    merchant_name: str = Field(min_length=1)
    merchant_address: Optional[str] = None
    receipt_number: Optional[str] = None
    invoice_date: Optional[str] = None
    invoice_time: Optional[str] = None
    gstin: Optional[str] = None
    payment_method: Optional[str] = "UPI"
    linked_account_or_card: Optional[str] = None
    category: Optional[str] = Field(default=None)
    summary: Optional[str] = None
    subtotal: Optional[float] = None
    total_discount: Optional[float] = None
    taxable_amount: Optional[float] = None
    cgst: Optional[float] = None
    sgst: Optional[float] = None
    igst: Optional[float] = None
    other_taxes: Optional[float] = None
    tax_inclusive: Optional[bool] = False
    delivery_charge: Optional[float] = None
    handling_charge: Optional[float] = None
    packaging_charge: Optional[float] = None
    platform_fee: Optional[float] = None
    other_charges: Optional[float] = None
    round_off: Optional[float] = None
    grand_total: Optional[float] = None
    amount_paid: Optional[float] = None
    balance_due: Optional[float] = None
    items: List[ReceiptItemInput] = Field(default_factory=list)
    discounts: List[ReceiptDiscountInput] = Field(default_factory=list)
    target_txn_id: Optional[str] = None
    approve_now: bool = True

    @field_validator("category")
    @classmethod
    def check_category(cls, v: Optional[str]) -> Optional[str]:
        if v is None or not v.strip():
            return None
        return validate_transaction_category_strict(v)


class ReceiptPayloadRequest(BaseModel):
    merchant: str = Field(min_length=1)
    category: str = Field(default="Groceries")
    bill_total: Optional[float] = None
    receipt_date: Optional[str] = None
    user_note: str = ""
    target_txn_id: Optional[str] = None
    auto_link: bool = True
    create_if_unmatched: bool = True
    approve_immediately: bool = False
    fees_total: Optional[float] = None
    tax_total: Optional[float] = None
    discount_total: Optional[float] = None
    items: List[ReceiptItemInput] = Field(default_factory=list)

    @field_validator("category")
    @classmethod
    def check_category(cls, v: str) -> str:
        return validate_transaction_category_strict(v)


class ReceiptItemUpdateRequest(BaseModel):
    item_name: Optional[str] = None
    normalized_name: Optional[str] = None
    micro_category: Optional[str] = None
    brand: Optional[str] = None
    variant: Optional[str] = None
    quantity: Optional[float] = Field(default=None, gt=0)
    unit: Optional[str] = None
    line_price: Optional[float] = None
    item_type: Optional[str] = None
    verified_by_user: Optional[bool] = True
    save_alias: bool = True

    @field_validator("micro_category")
    @classmethod
    def check_micro_category(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        return validate_micro_category_strict(v)


@router.get("/match-candidates")
def get_receipt_match_candidates(
    merchant: str = Query(...),
    amount: Optional[float] = Query(None),
    receipt_date: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    svc = ReceiptService(db)
    return {"candidates": svc.find_matching_transactions(merchant=merchant, amount=amount, receipt_date=receipt_date)}


@router.post("/extract-preview")
async def extract_receipt_preview(
    files: List[UploadFile] = File(...),
    user_note: str = Form(""),
    db: Session = Depends(get_db),
):
    """
    Upload one or more receipt images (JPG/JPEG/PNG) or PDFs, extract all receipt fields,
    items, discounts, taxes, and charges, run reconciliation & duplicate checks, and return
    a structured preview before committing to the financial ledger.
    """
    files_data = []
    for f in files:
        content = await f.read()
        files_data.append((f.filename or "receipt.jpg", content, f.content_type))
    svc = ReceiptService(db)
    try:
        return svc.extract_and_create_preview(files=files_data, user_note=user_note)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/{receipt_id}/confirm")
def confirm_receipt_preview(
    receipt_id: str,
    payload: ReceiptConfirmRequest,
    db: Session = Depends(get_db),
):
    svc = ReceiptService(db)
    try:
        return svc.confirm_receipt(
            receipt_id=receipt_id,
            payload=payload.model_dump(),
            target_txn_id=payload.target_txn_id or None,
            approve_now=payload.approve_now,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/{receipt_id}/reject")
def reject_receipt_preview(
    receipt_id: str,
    reason: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    svc = ReceiptService(db)
    try:
        return svc.reject_receipt(receipt_id=receipt_id, reason=reason)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/{receipt_id}/file")
def get_receipt_original_file(
    receipt_id: str,
    page: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    svc = ReceiptService(db)
    file_path = svc.get_receipt_file_path(receipt_id, page=page)
    if not file_path:
        raise HTTPException(status_code=404, detail="Original receipt file not found")
    return FileResponse(path=str(file_path), filename=file_path.name)


@router.get("/{receipt_id}")
def get_receipt_record_detail(receipt_id: str, db: Session = Depends(get_db)):
    svc = ReceiptService(db)
    detail = svc.get_receipt_detail(receipt_id)
    if not detail:
        raise HTTPException(status_code=404, detail="Receipt not found")
    return detail


@router.post("/ingest")
def ingest_structured_receipt(payload: ReceiptPayloadRequest, db: Session = Depends(get_db)):
    svc = ReceiptService(db)
    try:
        items_dicts = [
            {
                "name": i.name,
                "original_description": i.original_description or i.name,
                "normalized_name": i.normalized_name,
                "brand": i.brand,
                "variant": i.variant,
                "category": i.micro_category,
                "qty": i.qty,
                "unit": i.unit,
                "unit_price": i.unit_price,
                "original_price": i.original_price,
                "discount": i.discount,
                "tax": i.tax,
                "price": i.price,
                "item_type": i.item_type,
            }
            for i in payload.items
        ]
        return svc.ingest_receipt_payload(
            merchant=payload.merchant,
            items=items_dicts,
            bill_total=payload.bill_total,
            category=payload.category,
            receipt_date=payload.receipt_date,
            user_note=payload.user_note,
            target_txn_id=payload.target_txn_id,
            auto_link=payload.auto_link,
            create_if_unmatched=payload.create_if_unmatched,
            approve_immediately=payload.approve_immediately,
            fees_total=payload.fees_total,
            tax_total=payload.tax_total,
            discount_total=payload.discount_total,
            is_ai_category=False,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/upload")
async def upload_receipt_image(
    file: UploadFile = File(...),
    user_note: str = Form(""),
    receipt_date: Optional[str] = Form(None),
    target_txn_id: Optional[str] = Form(None),
    auto_link: bool = Form(True),
    create_if_unmatched: bool = Form(False),
    db: Session = Depends(get_db),
):
    image_bytes = await file.read()
    if not image_bytes:
        raise HTTPException(status_code=400, detail="Uploaded receipt file is empty.")
    svc = ReceiptService(db)
    try:
        return svc.ingest_receipt_image(
            image_bytes=image_bytes,
            filename=file.filename or "receipt.jpg",
            user_note=user_note,
            receipt_date=receipt_date,
            target_txn_id=target_txn_id or None,
            auto_link=auto_link,
            create_if_unmatched=create_if_unmatched,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/transactions/{txn_id}/items")
def add_transaction_item(txn_id: str, payload: ReceiptItemInput, db: Session = Depends(get_db)):
    svc = ProductService(db)
    try:
        return svc.add_receipt_item(
            txn_id=txn_id,
            data={
                "name": payload.name,
                "original_description": payload.original_description or payload.name,
                "normalized_name": payload.normalized_name,
                "brand": payload.brand,
                "variant": payload.variant,
                "category": payload.micro_category,
                "qty": payload.qty,
                "unit": payload.unit,
                "unit_price": payload.unit_price,
                "original_price": payload.original_price,
                "discount": payload.discount,
                "tax": payload.tax,
                "price": payload.price,
                "item_type": payload.item_type,
            },
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.put("/items/{item_id}")
def update_receipt_item(item_id: str, payload: ReceiptItemUpdateRequest, db: Session = Depends(get_db)):
    svc = ProductService(db)
    try:
        updated = svc.update_receipt_item(
            item_id=item_id,
            data=payload.model_dump(exclude_unset=True),
            save_alias=payload.save_alias,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not updated:
        raise HTTPException(status_code=404, detail="Receipt item not found")
    return {"ok": True, "item": updated}


@router.delete("/items/{item_id}")
def delete_receipt_item(item_id: str, db: Session = Depends(get_db)):
    svc = ProductService(db)
    res = svc.delete_receipt_item(item_id)
    if not res:
        raise HTTPException(status_code=404, detail="Receipt item not found")
    return res
