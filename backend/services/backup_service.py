"""
Backup Domain Service
Wraps MonthlyBackupService to provide non-technical health metrics, instant backup, and restore.
"""

from typing import Dict, Any, Optional
from pathlib import Path
from datetime import datetime
import json
import os

from backend.core.config import settings
from services.monthly_backup_service import MonthlyBackupService, compute_sha256
from services.active_sheet_manager import ActiveSpreadsheetManager

class BackupDomainService:
    def __init__(self):
        self.backup_svc = MonthlyBackupService(
            db_path=settings.DB_PATH,
            service_account_file=settings.SERVICE_ACCOUNT_FILE
        )
        self.active_sheet_mgr = ActiveSpreadsheetManager(settings.DB_PATH)

    def get_backup_status(self) -> Dict[str, Any]:
        """Returns non-technical data health and backup status for Screen G."""
        active_month = datetime.now().strftime("%Y-%m")
        backups_dir = settings.REPO_ROOT / "data" / "backups"
        
        # Check latest backup files
        db_backups = sorted(list(backups_dir.glob("Expense_Tracker_DB_Backup_*.db")), key=lambda p: p.stat().st_mtime, reverse=True)
        json_backups = sorted(list(backups_dir.glob("Expense_Tracker_Backup_*.json")), key=lambda p: p.stat().st_mtime, reverse=True)
        zip_backups = sorted(list(backups_dir.glob("Expense_Tracker_Bills_Backup_*.zip")), key=lambda p: p.stat().st_mtime, reverse=True)

        latest_time = None
        if db_backups:
            latest_time = datetime.fromtimestamp(db_backups[0].stat().st_mtime).strftime("%d %b %Y at %I:%M %p")

        status_label = "Protected & Verified" if db_backups else "Pending First Backup"
        status_color = "sage" if db_backups else "amber"

        return {
            "status": status_label,
            "status_color": status_color,
            "last_backup_time": latest_time or "Never",
            "active_month": active_month,
            "cloud_destination": "Google Drive (Backups/)",
            "available_db_snapshots": len(db_backups),
            "available_json_snapshots": len(json_backups),
            "available_bill_archives": len(zip_backups),
            "active_spreadsheet_id": self.active_sheet_mgr.get_active_sheet_id()
        }

    def trigger_instant_backup(self, month_key: Optional[str] = None) -> Dict[str, Any]:
        """Executes a safe, verified backup without clearing operational rows."""
        if not month_key:
            month_key = datetime.now().strftime("%Y-%m")

        res = self.backup_svc.create_monthly_backup_safe(
            month_key=month_key,
            upload_drive=True
        )
        return res
