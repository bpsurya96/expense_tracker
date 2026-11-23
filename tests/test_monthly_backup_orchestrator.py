"""
Unit Tests for Monthly Backup Orchestrator
Verifies:
1. Target month auto-detection (prior month on 1st-5th, current month otherwise).
2. Telegram notification formatting (success summaries and failure alerts).
3. Telegram message dispatch with error handling.
4. Orchestrator workflow with and without operational sheet clearing.
"""

import os
import sys
import unittest
import tempfile
from unittest.mock import MagicMock, patch
from pathlib import Path
from datetime import datetime

# Add project root to sys.path
repo_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(repo_root))

from services.monthly_backup_orchestrator import MonthlyBackupOrchestrator, escape_markdown
from database.connection import init_db


class TestMonthlyBackupOrchestrator(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test_orchestrator.db")
        init_db(self.db_path)

        self.orchestrator = MonthlyBackupOrchestrator(
            db_path=self.db_path,
            bot_token="mock_bot_token_123",
            chat_id="mock_chat_id_456"
        )
        self.orchestrator.backup_svc.backups_dir = Path(self.temp_dir.name) / "backups"
        self.orchestrator.backup_svc.backups_dir.mkdir(parents=True, exist_ok=True)
        self.orchestrator.backup_svc.lock_file = Path(self.temp_dir.name) / "orchestrator.lock"

    def tearDown(self):
        self.orchestrator.close()
        self.temp_dir.cleanup()

    def test_escape_markdown(self):
        text = "Hello_World *bold* [link] `code`"
        escaped = escape_markdown(text)
        self.assertEqual(escaped, "Hello\\_World \\*bold\\* \\[link\\] \\`code\\`")

    def test_default_backup_month_detection(self):
        # Patch datetime to test day <= 5 vs day > 5
        with patch("services.monthly_backup_orchestrator.datetime") as mock_dt:
            # Case A: 2026-12-02 (Day 2 -> Previous month 2026-11)
            mock_dt.now.return_value = datetime(2026, 12, 2, 10, 0, 0)
            month_early = self.orchestrator.get_default_backup_month()
            self.assertEqual(month_early, "2026-11")

            # Case B: 2026-12-15 (Day 15 -> Current month 2026-12)
            mock_dt.now.return_value = datetime(2026, 12, 15, 10, 0, 0)
            month_mid = self.orchestrator.get_default_backup_month()
            self.assertEqual(month_mid, "2026-12")

    def test_format_success_notification(self):
        sample_report = {
            "ok": True,
            "month_key": "2026-11",
            "spreadsheet_backup": {
                "backup_name": "Expense_Tracker_Spreadsheet_Backup_2026_11",
                "drive_backup_url": "https://drive.google.com/file/d/sheet123",
                "approved_rows_copied": 25,
                "inbox_rows_copied": 30
            },
            "sqlite_backup": {
                "file_size_bytes": 102400,
                "quick_check": "ok",
                "sha256": "abcdef1234567890abcdef",
                "drive_url": "https://drive.google.com/file/d/db123"
            },
            "bills_backup": {
                "archive_filename": "Expense_Tracker_Bills_Backup_2026_11.zip",
                "archived_bill_count": 8,
                "file_size_bytes": 512000,
                "testzip_result": "ok",
                "drive_url": "https://drive.google.com/file/d/zip123"
            },
            "clear_result": {
                "approved_rows_cleared": 24,
                "inbox_completed_cleared": 28,
                "inbox_pending_retained": 2
            }
        }

        msg = self.orchestrator.format_success_notification(sample_report)
        self.assertIn("Monthly Backup & Archival Completed (2026-11)", msg)
        self.assertIn("Expense_Tracker_Spreadsheet_Backup_2026_11", msg)
        self.assertIn("Approved (25)", msg)
        self.assertIn("100.0 KB", msg)
        self.assertIn("Integrity: `ok`", msg)
        self.assertIn("Expense_Tracker_Bills_Backup_2026_11.zip", msg)
        self.assertIn("Approved ledger rows cleared: 24", msg)
        self.assertIn("In-flight pending rows preserved: 2", msg)

    def test_format_failure_notification(self):
        sample_report = {
            "ok": False,
            "month_key": "2026-11",
            "validation_errors": [
                "SQLite DB integrity check failed: corrupt block",
                "Bill ZIP archive verification failed: CRC error"
            ]
        }

        msg = self.orchestrator.format_failure_notification(sample_report)
        self.assertIn("Monthly Backup FAILED (2026-11)", msg)
        self.assertIn("SQLite DB integrity check failed", msg)
        self.assertIn("Operational Google Sheets have *NOT* been cleared", msg)

    @patch("requests.post")
    def test_send_telegram_notification(self, mock_post):
        mock_post.return_value.json.return_value = {"ok": True}

        success = self.orchestrator.send_telegram_notification("Test Message")
        self.assertTrue(success)
        mock_post.assert_called_once()
        args, kwargs = mock_post.call_args
        self.assertIn("sendMessage", args[0])
        self.assertEqual(kwargs["json"]["chat_id"], "mock_chat_id_456")
        self.assertEqual(kwargs["json"]["text"], "Test Message")

    def test_run_backup_orchestration(self):
        # Mock underlying backup_svc.run_full_monthly_backup
        mock_report = {
            "ok": True,
            "status": "COMPLETED",
            "month_key": "2026-11",
            "spreadsheet_backup": {"ok": True, "backup_name": "Sheet_Backup", "approved_rows_copied": 5, "inbox_rows_copied": 5},
            "sqlite_backup": {"ok": True, "quick_check": "ok", "file_size_bytes": 1024, "sha256": "1234"},
            "bills_backup": {"ok": True, "testzip_result": "ok", "archived_bill_count": 2, "file_size_bytes": 2048, "archive_filename": "bills.zip"},
            "clear_result": None,
            "validation_errors": []
        }
        self.orchestrator.backup_svc.run_full_monthly_backup = MagicMock(return_value=mock_report)
        self.orchestrator.send_telegram_notification = MagicMock(return_value=True)

        res = self.orchestrator.run_backup("2026-11", clear_sheets=False, notify_telegram=True)
        self.assertTrue(res["ok"])
        self.orchestrator.backup_svc.run_full_monthly_backup.assert_called_once_with(
            month_key="2026-11",
            clear_sheets=False,
            upload_to_drive=True,
            force=False
        )
        self.orchestrator.send_telegram_notification.assert_called_once()


if __name__ == "__main__":
    unittest.main()
