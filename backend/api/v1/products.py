"""
Products & Product Analytics API Router
Provides product master CRUD, merging duplicates, item correction, product analytics,
comparable merchant price comparison, and Google Sheets export.
"""

import os
from typing import Optional, List
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from backend.core.config import settings
from backend.core.categories import validate_micro_category_strict, MICRO_CATEGORIES
from backend.core.database import get_db
from backend.services.product_service import ProductService
from backend.services.product_analytics_service import ProductAnalyticsService

router = APIRouter(prefix="/products", tags=["Products & Analytics"])


class ProductCreateRequest(BaseModel):
    canonical_name: str = Field(min_length=1)
    micro_category: str = Field(default="Misc")
    variant: str = ""
    brand: str = ""
    default_unit: str = "pcs"

    @field_validator("micro_category")
    @classmethod
    def check_micro_category(cls, v: str) -> str:
        return validate_micro_category_strict(v)


class ProductUpdateRequest(BaseModel):
    canonical_name: Optional[str] = None
    micro_category: Optional[str] = None
    variant: Optional[str] = None
    brand: Optional[str] = None
    default_unit: Optional[str] = None
    needs_review: Optional[bool] = None

    @field_validator("micro_category")
    @classmethod
    def check_micro_category(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        return validate_micro_category_strict(v)


class ProductMergeRequest(BaseModel):
    source_product_ids: List[str] = Field(min_length=1)
    target_product_id: str = Field(min_length=1)


@router.get("/analytics")
def get_product_analytics(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    month: Optional[str] = Query(None),
    category: Optional[str] = Query(None),
    micro_category: Optional[str] = Query(None),
    product: Optional[str] = Query(None),
    merchant: Optional[str] = Query(None),
    brand: Optional[str] = Query(None),
    source: Optional[str] = Query(None),
    include_fees: bool = Query(False),
    db: Session = Depends(get_db),
):
    svc = ProductAnalyticsService(db)
    return svc.get_analytics(
        start_date=start_date,
        end_date=end_date,
        month=month,
        category=category,
        micro_category=micro_category,
        product=product,
        merchant=merchant,
        brand=brand,
        source=source,
        include_fees=include_fees,
    )


@router.get("")
def list_products(
    search: Optional[str] = Query(None),
    micro_category: Optional[str] = Query(None),
    needs_review: Optional[bool] = Query(None),
    db: Session = Depends(get_db),
):
    svc = ProductService(db)
    items = svc.list_products(search=search, micro_category=micro_category, needs_review=needs_review)
    return {"products": items, "count": len(items), "micro_categories": list(MICRO_CATEGORIES)}


@router.post("")
def create_product(payload: ProductCreateRequest, db: Session = Depends(get_db)):
    svc = ProductService(db)
    try:
        prod = svc.create_product(
            canonical_name=payload.canonical_name,
            micro_category=payload.micro_category,
            variant=payload.variant,
            brand=payload.brand,
            default_unit=payload.default_unit,
        )
        return {"ok": True, "product": prod}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/merge")
def merge_products(payload: ProductMergeRequest, db: Session = Depends(get_db)):
    svc = ProductService(db)
    try:
        return svc.merge_products(payload.source_product_ids, payload.target_product_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/sync-sheets")
def sync_products_to_google_sheets():
    """Exports Receipt Items and Product Summary tabs to Google Sheets without duplicating totals."""
    if not settings.SHEET_ID or not os.path.exists(settings.SERVICE_ACCOUNT_FILE):
        return {
            "ok": False,
            "status": "SKIPPED_NO_CREDENTIALS",
            "message": "Google Sheets credentials are not configured.",
        }
    try:
        from services.google_sheets_service import GoogleSheetsService
        from services.sync_service import SyncService

        sheets_svc = GoogleSheetsService(settings.SERVICE_ACCOUNT_FILE)
        wb = sheets_svc.get_spreadsheet()
        sync_svc = SyncService(settings.DB_PATH)
        try:
            items_synced = sync_svc.sync_receipt_items_to_sheet(wb)
            products_synced = sync_svc.sync_product_summary_to_sheet(wb)
        finally:
            sync_svc.close()

        return {
            "ok": True,
            "status": "SUCCESS",
            "receipt_items_appended": items_synced,
            "product_summary_rows": products_synced,
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.get("/{product_id}/history")
def get_product_history(
    product_id: str,
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    svc = ProductService(db)
    history = svc.get_product_history(product_id, start_date=start_date, end_date=end_date)
    if not history:
        raise HTTPException(status_code=404, detail="Product not found")
    return history


@router.put("/{product_id}")
def update_product(product_id: str, payload: ProductUpdateRequest, db: Session = Depends(get_db)):
    svc = ProductService(db)
    try:
        updated = svc.update_product(product_id, payload.model_dump(exclude_unset=True))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not updated:
        raise HTTPException(status_code=404, detail="Product not found")
    return {"ok": True, "product": updated}
