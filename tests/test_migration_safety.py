"""
Unit Tests for Migration Safety, Mandatory Backups, and Validation
"""

import os
import sys
import unittest
import tempfile
from unittest.mock import MagicMock, patch
from pathlib import Path

# Add project root to sys.path
repo_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(repo_root))

from services.migration_service import MigrationService
from database.connection import get_db_connection, init_db

class TestMigrationSafety(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test_migration.db")
        init_db(self.db_path)

    def tearDown(self):
        self.temp_dir.cleanup()

    @patch("services.migration_service.GoogleSheetsService")
    def test_mandatory_backup_failure_aborts_migration(self, mock_sheets_cls):
        """Verifies that if Drive backup fails, migration aborts immediately with status FAILED."""
        mock_sheets = MagicMock()
        mock_sheets_cls.return_value = mock_sheets

        mock_wb = MagicMock()
        mock_sheets.get_spreadsheet.return_value = mock_wb
        # Simulate backup failure
        mock_sheets.backup_spreadsheet.side_effect = Exception("Google Drive 403: storageQuotaExceeded")

        svc = MigrationService(db_path=self.db_path, sheet_id="test_sheet_123")
        report = svc.run_migration(restructure_sheets=True)

        self.assertEqual(report["status"], "FAILED")
        self.assertIn("Mandatory pre-migration backup failed", report["error"])
        # Verify that restructure was NOT called and tabs were not deleted
        mock_wb.del_worksheet.assert_not_called()
        svc.close()

    @patch("services.migration_service.GoogleSheetsService")
    def test_missing_records_aborts_tab_restructuring(self, mock_sheets_cls):
        """Verifies that if source records cannot be verified in destination SQLite, tab deletion is aborted."""
        mock_sheets = MagicMock()
        mock_sheets_cls.return_value = mock_sheets

        mock_wb = MagicMock()
        mock_sheets.get_spreadsheet.return_value = mock_wb
        # Backup succeeds
        mock_sheets.backup_spreadsheet.return_value = {"id": "backup_file_999", "url": "https://drive.google.com/..."}

        # Mock worksheets: legacy Inbox_Queue has 2 records
        mock_inbox = MagicMock()
        mock_inbox.title = "Inbox_Queue"
        mock_inbox.get_all_values.return_value = [
            ["txn_id", "sms_timestamp", "raw_sms", "sms_amount", "status"],
            ["tx_src_1", "2026-11-20T10:00:00Z", "Spent 100", "100", "APPROVED"],
            ["tx_src_2", "2026-11-20T11:00:00Z", "Spent 200", "200", "WAITING_INPUT"],
        ]

        mock_wb.worksheets.return_value = [mock_inbox]

        svc = MigrationService(db_path=self.db_path, sheet_id="test_sheet_123")
        # Intentionally mock txn_repo.upsert to fail on tx_src_2
        orig_upsert = svc.txn_repo.upsert
        def failing_upsert(data, explicit_clear_fields=None):
            if data["txn_id"] == "tx_src_2":
                raise ValueError("Disk write error")
            return orig_upsert(data, explicit_clear_fields)
        svc.txn_repo.upsert = failing_upsert

        report = svc.run_migration(restructure_sheets=True)

        self.assertIn(report["status"], ["PARTIAL", "FAILED"])
        self.assertIn("Data integrity validation failed", report["error"])
        # Ensure legacy tabs were not deleted
        mock_wb.del_worksheet.assert_not_called()
        svc.close()

    @patch("services.migration_service.GoogleSheetsService")
    def test_successful_migration_sets_completed_status(self, mock_sheets_cls):
        """Verifies that when backup and record validation both succeed, status is COMPLETED."""
        mock_sheets = MagicMock()
        mock_sheets_cls.return_value = mock_sheets

        mock_wb = MagicMock()
        mock_sheets.get_spreadsheet.return_value = mock_wb
        mock_sheets.backup_spreadsheet.return_value = {"id": "backup_ok_123", "url": "https://..."}

        mock_inbox = MagicMock()
        mock_inbox.title = "Inbox_Queue"
        mock_inbox.get_all_values.return_value = [
            ["txn_id", "sms_timestamp", "raw_sms", "sms_amount", "status"],
            ["tx_ok_1", "2026-11-20T10:00:00Z", "Spent 100", "100", "APPROVED"]
        ]

        mock_approved = MagicMock()
        mock_approved.title = "Approved_Expenses"
        mock_approved.get_all_values.return_value = [
            ["txn_id", "date", "amount", "merchant", "category", "description"],
            ["tx_ok_2", "2026-11-20", "500", "Amazon", "Shopping", "Book"]
        ]

        mock_wb.worksheets.return_value = [mock_inbox, mock_approved]

        svc = MigrationService(db_path=self.db_path, sheet_id="test_sheet_123")
        report = svc.run_migration(restructure_sheets=False)

        self.assertEqual(report["status"], "COMPLETED")
        self.assertEqual(report["source_unique_txn_count"], 2)
        self.assertEqual(report["missing_from_dest_count"], 0)
        svc.close()

if __name__ == "__main__":
    unittest.main()
