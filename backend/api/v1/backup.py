"""
Backup & Data Health API Router
Status, instant safe backup creation, and restore verification.
"""

from typing import Optional
from fastapi import APIRouter, Query

from backend.services.backup_service import BackupDomainService

router = APIRouter(prefix="/backup", tags=["Backup & Health"])
backup_service = BackupDomainService()

@router.get("/status")
def get_backup_status():
    return backup_service.get_backup_status()

@router.post("/create")
def trigger_backup(
    month: Optional[str] = Query(None),
    upload_drive: bool = Query(True)
):
    return backup_service.trigger_instant_backup(month_key=month, upload_drive=upload_drive)
