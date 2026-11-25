"""
Backup Domain Service
Wraps MonthlyBackupService to provide honest, verified health metrics and safe on-demand backups.
"""

import json
from pathlib import Path
from typing import Dict, Any, Optional, List
from datetime import datetime

from backend.core.config import settings
from database.connection import get_db_connection
from services.monthly_backup_service import MonthlyBackupService, compute_sha256
from services.active_sheet_manager import ActiveSpreadsheetManager


def _format_display_time(ts_str: Optional[str]) -> Optional[str]:
    if not ts_str:
        return None
    try:
        dt = datetime.fromisoformat(str(ts_str).replace("Z", "+00:00"))
        return dt.astimezone().strftime("%d %b %Y at %I:%M %p")
    except Exception:
        return str(ts_str)


class BackupDomainService:
    def __init__(self, db_path: Optional[str] = None, service_account_file: Optional[str] = None):
        self.db_path = db_path or settings.DB_PATH
        self.service_account_file = service_account_file or settings.SERVICE_ACCOUNT_FILE
        self.backups_dir = settings.REPO_ROOT / "data" / "backups"

    def _get_latest_backup_events(self) -> Dict[str, Optional[Dict[str, Any]]]:
        """Read latest and latest-completed MONTHLY_BACKUP events from application_logs."""
        latest: Optional[Dict[str, Any]] = None
        last_success: Optional[Dict[str, Any]] = None
        try:
            conn = get_db_connection(self.db_path)
            try:
                cur = conn.cursor()
                cur.execute(
                    """
                    SELECT message, severity, payload, created_at
                    FROM application_logs
                    WHERE event_type = 'MONTHLY_BACKUP'
                    ORDER BY id DESC
                    LIMIT 25
                    """
                )
                for row in cur.fetchall():
                    payload_raw = row["payload"]
                    parsed: Dict[str, Any] = {}
                    if payload_raw:
                        try:
                            parsed = json.loads(payload_raw)
                        except Exception:
                            parsed = {}
                    parsed.setdefault("created_at", row["created_at"])
                    parsed.setdefault("message", row["message"])
                    parsed.setdefault("severity", row["severity"])
                    if latest is None:
                        latest = parsed
                    if parsed.get("backup_status") == "COMPLETED" and last_success is None:
                        last_success = parsed
                        break
            finally:
                conn.close()
        except Exception:
            pass
        return {"latest": latest, "last_success": last_success}

    def get_backup_status(self) -> Dict[str, Any]:
        """Returns verified, non-hardcoded data health and backup status for Screen G & Dashboard."""
        active_month = datetime.now().strftime("%Y-%m")
        self.backups_dir.mkdir(parents=True, exist_ok=True)

        db_backups = sorted(
            list(self.backups_dir.glob("Expense_Tracker_DB_Backup_*.db")),
            key=lambda p: p.stat().st_mtime,
            reverse=True
        )
        json_backups = sorted(
            list(self.backups_dir.glob("Expense_Tracker_*Backup_*.json")),
            key=lambda p: p.stat().st_mtime,
            reverse=True
        )
        zip_backups = sorted(
            list(self.backups_dir.glob("Expense_Tracker_Bills_Backup_*.zip")),
            key=lambda p: p.stat().st_mtime,
            reverse=True
        )

        # Verify latest local .db checksum file if present
        latest_db_checksum_ok = False
        if db_backups:
            sha_path = Path(f"{db_backups[0]}.sha256")
            if sha_path.exists():
                try:
                    expected = sha_path.read_text(encoding="utf-8").split()[0].strip()
                    latest_db_checksum_ok = (expected == compute_sha256(db_backups[0]))
                except Exception:
                    latest_db_checksum_ok = False

        events = self._get_latest_backup_events()
        latest = events["latest"]
        last_success = events["last_success"]

        active_sheet_id = ""
        try:
            active_sheet_id = ActiveSpreadsheetManager(self.db_path).get_active_sheet_id()
        except Exception:
            active_sheet_id = ""

        # Derive honest statuses without hardcoding
        if latest:
            exec_status = latest.get("backup_status") or ("COMPLETED" if latest.get("ok") else "FAILED")
            local_ok = bool(latest.get("local_backup_ok", bool(db_backups)))
            db_integrity_ok = bool(latest.get("db_integrity_verified", False))
            drive_ok = bool(latest.get("drive_backup_ok", False))
            drive_requested = bool(latest.get("drive_upload_requested", True))
            receipt_ok = bool(latest.get("receipt_archive_ok", False))
            archived_receipts = int(latest.get("archived_receipts_count") or 0)
            missing_receipts = int(latest.get("missing_receipts_count") or 0)
            validation_errors: List[str] = list(latest.get("validation_errors") or [])
            last_run_time = _format_display_time(latest.get("timestamp") or latest.get("created_at"))
        else:
            exec_status = "UNVERIFIED" if db_backups else "NEVER"
            local_ok = bool(db_backups)
            db_integrity_ok = latest_db_checksum_ok
            drive_ok = False
            drive_requested = False
            receipt_ok = False
            archived_receipts = 0
            missing_receipts = 0
            validation_errors = []
            last_run_time = (
                datetime.fromtimestamp(db_backups[0].stat().st_mtime).strftime("%d %b %Y at %I:%M %p")
                if db_backups else None
            )

        last_success_time = (
            _format_display_time(last_success.get("timestamp") or last_success.get("created_at"))
            if last_success else None
        )

        if exec_status == "COMPLETED" and local_ok and db_integrity_ok:
            status_label = "Verified & Protected"
            status_color = "sage"
        elif exec_status == "PARTIAL":
            status_label = "Partial Backup"
            status_color = "amber"
        elif exec_status == "FAILED":
            status_label = "Backup Failed"
            status_color = "crimson"
        elif db_backups:
            status_label = "Local Snapshot Only"
            status_color = "amber"
        else:
            status_label = "Pending First Backup"
            status_color = "amber"

        total_snapshots = len(db_backups) + len(json_backups) + len(zip_backups)

        return {
            "status": status_label,
            "status_color": status_color,
            "last_execution_status": exec_status,
            "last_backup_time": last_success_time or last_run_time or "Never",
            "last_successful_backup_time": last_success_time or "Never",
            "last_run_time": last_run_time or "Never",
            "local_backup_status": "Completed" if local_ok else "Not Created",
            "db_integrity_status": "Verified" if db_integrity_ok else ("Unverified" if local_ok else "Not Checked"),
            "drive_backup_status": (
                "Verified" if drive_ok else ("Incomplete / Failed" if drive_requested else "Not Uploaded")
            ),
            "receipt_archive_status": (
                "Completed" if receipt_ok else ("Partial (Missing Files)" if missing_receipts > 0 else "Pending")
            ),
            "archived_receipts_count": archived_receipts,
            "missing_receipts_count": missing_receipts,
            "available_snapshots_count": total_snapshots,
            "active_month": active_month,
            "cloud_destination": "Google Drive (Backups/)",
            "available_db_snapshots": len(db_backups),
            "available_json_snapshots": len(json_backups),
            "available_bill_archives": len(zip_backups),
            "active_spreadsheet_id": active_sheet_id,
            "validation_errors": validation_errors,
        }

    def trigger_instant_backup(self, month_key: Optional[str] = None, upload_drive: bool = True) -> Dict[str, Any]:
        """Executes a safe, verified backup without ever clearing operational Google Sheets rows."""
        if not month_key:
            month_key = datetime.now().strftime("%Y-%m")

        backup_svc = MonthlyBackupService(
            db_path=self.db_path,
            service_account_file=self.service_account_file
        )
        try:
            res = backup_svc.create_monthly_backup_safe(
                month_key=month_key,
                upload_drive=upload_drive
            )
            res["current_status"] = self.get_backup_status()
            return res
        finally:
            backup_svc.close()
