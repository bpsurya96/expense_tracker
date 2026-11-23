"""
Monthly Backup Orchestrator
Coordinates automated and manual monthly backup workflows:
- Automatic monthly period detection (previous month when triggered at month-start, or current month).
- Integration with MonthlyBackupService for tri-component backup and safe operational sheet clearing.
- Dedicated Telegram notifications for success and failure with zero disruption to webhook/callback flows.
- Concurrency and idempotency protection.
"""

import os
import sys
import json
import requests
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, Optional

from config import (
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_CHAT_ID,
    DB_PATH,
    SERVICE_ACCOUNT_FILE
)
from services.monthly_backup_service import MonthlyBackupService


def escape_markdown(text: str) -> str:
    """Escapes Markdown special characters for Telegram Markdown format."""
    if not text:
        return ""
    # In Telegram standard Markdown, escape _ * ` [ ]
    for ch in ["_", "*", "`", "[", "]"]:
        text = text.replace(ch, f"\\{ch}")
    return text


class MonthlyBackupOrchestrator:
    def __init__(
        self,
        db_path: str = DB_PATH,
        service_account_file: str = SERVICE_ACCOUNT_FILE,
        bot_token: Optional[str] = None,
        chat_id: Optional[str] = None
    ):
        self.db_path = db_path
        self.service_account_file = service_account_file
        self.bot_token = bot_token or TELEGRAM_BOT_TOKEN
        self.chat_id = chat_id or TELEGRAM_CHAT_ID
        self.backup_svc = MonthlyBackupService(
            db_path=self.db_path,
            service_account_file=self.service_account_file
        )

    def get_default_backup_month(self) -> str:
        """
        Determines the target monthly period.
        If current day is within the first 5 days of the month (e.g. 1st to 5th),
        defaults to the previous calendar month.
        Otherwise, defaults to the current calendar month.
        """
        now = datetime.now()
        if now.day <= 5:
            # Previous month
            first_of_month = now.replace(day=1)
            prev_month_end = first_of_month - timedelta(days=1)
            return prev_month_end.strftime("%Y-%m")
        return now.strftime("%Y-%m")

    def send_telegram_notification(self, text: str, parse_mode: str = "Markdown") -> bool:
        """
        Sends a Telegram notification directly to the configured chat.
        Never disrupts ongoing approval callbacks or input prompt sessions.
        """
        if not self.bot_token or not self.chat_id:
            print("Telegram notification skipped: TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID not configured.")
            return False

        try:
            url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
            payload = {
                "chat_id": self.chat_id,
                "text": text,
                "parse_mode": parse_mode,
                "disable_web_page_preview": True
            }
            res = requests.post(url, json=payload, timeout=15)
            data = res.json()
            if data.get("ok"):
                return True
            else:
                print(f"Telegram API warning: {data.get('description')}")
                # Fallback to plain text if Markdown parsing failed
                if "can't parse entities" in str(data.get("description", "")).lower():
                    payload["parse_mode"] = ""
                    fallback_res = requests.post(url, json=payload, timeout=15)
                    return bool(fallback_res.json().get("ok"))
                return False
        except Exception as e:
            print(f"Failed to deliver Telegram notification: {e}")
            return False

    def format_success_notification(self, report: Dict[str, Any]) -> str:
        """Constructs a structured success summary for Telegram."""
        month_key = report.get("month_key", "")
        sheet = report.get("spreadsheet_backup", {})
        db = report.get("sqlite_backup", {})
        bills = report.get("bills_backup", {})
        clear = report.get("clear_result")

        sheet_link = sheet.get("drive_backup_url")
        sheet_link_md = f" [Open in Drive]({sheet_link})" if sheet_link else ""
        db_link = db.get("drive_url")
        db_link_md = f" [Open in Drive]({db_link})" if db_link else ""
        bills_link = bills.get("drive_url")
        bills_link_md = f" [Open in Drive]({bills_link})" if bills_link else ""

        db_size_kb = round(db.get("file_size_bytes", 0) / 1024, 1)
        bills_size_kb = round(bills.get("file_size_bytes", 0) / 1024, 1)

        msg = (
            f"📦 *Monthly Backup & Archival Completed ({month_key})*\n\n"
            f"✅ *Google Spreadsheet Backup*\n"
            f"• Title: `{sheet.get('backup_name')}`{sheet_link_md}\n"
            f"• Rows Copied: Approved ({sheet.get('approved_rows_copied', 0)}), Inbox ({sheet.get('inbox_rows_copied', 0)})\n\n"
            f"✅ *SQLite Permanent DB Backup*\n"
            f"• Size: {db_size_kb} KB | Integrity: `{db.get('quick_check')}`{db_link_md}\n"
            f"• SHA-256: `{str(db.get('sha256', ''))[:16]}...`\n\n"
            f"✅ *Monthly Bills Archive (ZIP)*\n"
            f"• Archive: `{bills.get('archive_filename')}`{bills_link_md}\n"
            f"• Files: {bills.get('archived_bill_count', 0)} archived ({bills_size_kb} KB) | CRC32: `{bills.get('testzip_result')}`\n"
        )

        if clear:
            msg += (
                f"\n🧹 *Operational Sheets Cleansed*\n"
                f"• Approved ledger rows cleared: {clear.get('approved_rows_cleared', 0)}\n"
                f"• Completed Inbox rows cleared: {clear.get('inbox_completed_cleared', 0)}\n"
                f"• In-flight pending rows preserved: {clear.get('inbox_pending_retained', 0)}\n"
            )
        else:
            msg += "\nℹ️ *Operational Sheets*: Untouched (clearing not requested).\n"

        return msg

    def format_failure_notification(self, report: Dict[str, Any]) -> str:
        """Constructs a structured failure alert for Telegram."""
        month_key = report.get("month_key", "")
        errors = report.get("validation_errors", [])
        err_text = "\n".join(f"• {e}" for e in errors) if errors else "• Unknown error"

        msg = (
            f"🚨 *Monthly Backup FAILED ({month_key})*\n\n"
            f"*Validation Errors Detected:*\n"
            f"{err_text}\n\n"
            f"🛑 *Safety Safeguard Engaged:*\n"
            f"Operational Google Sheets have *NOT* been cleared.\n"
            f"All transaction data, queues, and receipts remain completely safe and untouched.\n\n"
            f"_Please check system logs or re-trigger via Streamlit._"
        )
        return msg

    def run_backup(
        self,
        month_key: Optional[str] = None,
        clear_sheets: bool = False,
        upload_to_drive: bool = True,
        force: bool = False,
        notify_telegram: bool = True
    ) -> Dict[str, Any]:
        """
        Executes the monthly backup pipeline with optional Telegram alerts.
        """
        target_month = month_key or self.get_default_backup_month()
        report = self.backup_svc.run_full_monthly_backup(
            month_key=target_month,
            clear_sheets=clear_sheets,
            upload_to_drive=upload_to_drive,
            force=force
        )

        if notify_telegram:
            try:
                if report.get("ok"):
                    text = self.format_success_notification(report)
                else:
                    text = self.format_failure_notification(report)
                self.send_telegram_notification(text)
            except Exception as notify_err:
                print(f"Telegram notification formatting error: {notify_err}")

        return report

    def close(self):
        """Closes service connections."""
        if hasattr(self, "backup_svc") and self.backup_svc:
            self.backup_svc.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
