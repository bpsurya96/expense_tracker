"""
Categories API Router
CRUD endpoints for user-managed authoritative categories with safe deletion & reassignment.
"""

from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.api.schemas.schemas import CategoryCreateRequest, CategoryUpdateRequest
from backend.core.database import get_db
from backend.services.category_service import CategoryService

router = APIRouter(prefix="/categories", tags=["Categories"])


@router.get("")
def list_categories(
    include_inactive: bool = Query(True, description="Include deactivated historical categories"),
    db: Session = Depends(get_db),
):
    service = CategoryService(db)
    return service.list_categories(include_inactive=include_inactive)


@router.post("", status_code=201)
def create_category(payload: CategoryCreateRequest, db: Session = Depends(get_db)):
    service = CategoryService(db)
    try:
        return service.create_category(payload.category_name)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.patch("/{category_id}")
def update_category(
    category_id: str,
    payload: CategoryUpdateRequest,
    db: Session = Depends(get_db),
):
    service = CategoryService(db)
    try:
        return service.update_category(
            category_id=category_id,
            category_name=payload.category_name,
            is_active=payload.is_active,
        )
    except ValueError as e:
        msg = str(e)
        code = 404 if "not found" in msg.lower() else 400
        raise HTTPException(status_code=code, detail=msg)


@router.delete("/{category_id}")
def delete_category(
    category_id: str,
    reassign_to: Optional[str] = Query(None, description="Target category ID or name to reassign references before deleting"),
    db: Session = Depends(get_db),
):
    service = CategoryService(db)
    try:
        return service.delete_category(
            category_id=category_id,
            reassign_to_category_id=reassign_to,
        )
    except PermissionError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ValueError as e:
        msg = str(e)
        code = 404 if "not found" in msg.lower() else 400
        raise HTTPException(status_code=code, detail=msg)
