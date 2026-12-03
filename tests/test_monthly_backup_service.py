"""
Unit Tests for Monthly Backup Service
Verifies:
1. SQLite WAL-safe backup creation, PRAGMA quick_check integrity, and SHA-256 checksums.
2. Google Sheets backup snapshot creation and row counts.
3. Monthly bill collection, manifest.json generation, ZIP creation, and CRC32 testzip() validation.
4. Operational sheet clearing safeguards (headers preserved, completed rows cleared, pending rows retained).
5. Multi-point validation gate aborting clearance on discrepancy.
"""

import os
import sys
import json
import zipfile
import tempfile
import sqlite3
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

# Add project root to sys.path
repo_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(repo_root))

from database.connection import get_db_connection, init_db
from database.repositories.transaction_repository import TransactionRepository
from services.monthly_backup_service import MonthlyBackupService, compute_sha256
from services.google_sheets_service import INBOX_HEADERS, APPROVED_HEADERS


class TestMonthlyBackupService(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test_backup.db")
        init_db(self.db_path)

        self.backup_svc = MonthlyBackupService(db_path=self.db_path)
        self.backup_svc.backups_dir = Path(self.temp_dir.name) / "backups"
        self.backup_svc.backups_dir.mkdir(parents=True, exist_ok=True)
        self.backup_svc.lock_file = Path(self.temp_dir.name) / "backup.lock"

        # Seed sample data in SQLite
        conn = get_db_connection(self.db_path)
        txn_repo = TransactionRepository(conn)
        txn_repo.upsert({
            "txn_id": "tx_nov_1",
            "transaction_date": "2026-11-10",
            "sms_timestamp": "2026-11-10T10:00:00+05:30",
            "sms_amount": 500.0,
            "final_amount": 500.0,
            "merchant": "Zepto",
            "category": "Groceries",
            "bill_file_id": "drive_file_123",
            "bill_link": "https://drive.google.com/file/d/drive_file_123",
            "status": "APPROVED",
            "is_spend": 1,
            "month_key": "2026-11"
        })
        txn_repo.upsert({
            "txn_id": "tx_nov_2",
            "transaction_date": "2026-11-15",
            "sms_timestamp": "2026-11-15T14:30:00+05:30",
            "sms_amount": 250.0,
            "final_amount": 250.0,
            "merchant": "Swiggy",
            "category": "Food",
            "status": "APPROVED",
            "is_spend": 1,
            "month_key": "2026-11"
        })
        conn.close()

    def tearDown(self):
        self.backup_svc.close()
        self.temp_dir.cleanup()

    def test_sqlite_wal_safe_backup_and_integrity_check(self):
        """Verifies SQLite backup passes PRAGMA quick_check, produces SHA-256, and matches row counts."""
        res = self.backup_svc.backup_sqlite_database("2026-11", upload_to_drive=False)
        self.assertTrue(res["ok"])
        self.assertEqual(res["quick_check"], "ok")
        self.assertTrue(os.path.exists(res["backup_path"]))
        self.assertTrue(os.path.exists(res["checksum_path"]))

        # Verify checksum calculation
        calculated_hash = compute_sha256(Path(res["backup_path"]))
        self.assertEqual(res["sha256"], calculated_hash)

        # Verify row counts in backup database
        bk_conn = sqlite3.connect(res["backup_path"])
        cur = bk_conn.cursor()
        cur.execute("SELECT COUNT(*) FROM transactions WHERE month_key = '2026-11';")
        count = cur.fetchone()[0]
        self.assertEqual(count, 2)
        bk_conn.close()

    def test_spreadsheet_local_snapshot_and_metadata(self):
        """Verifies spreadsheet backup produces JSON snapshot with all rows and accurate counts."""
        # Mock Google Sheets Workbook & Worksheets
        mock_wb = MagicMock()
        mock_wb.id = "mock_sheet_id_999"
        mock_wb.title = "Mock Expense Ledger"

        mock_inbox = MagicMock()
        mock_inbox.title = "Inbox Queue"
        mock_inbox.get_all_values.return_value = [
            INBOX_HEADERS,
            ["tx_nov_1", "2026-11-10T10:00:00+05:30", "SMS 1", "UPI", "500", "", "", "drive_file_123", "", "Zepto", "500", "Groceries", "", "TRUE", "OK", "APPROVED", "", "", ""]
        ]

        mock_approved = MagicMock()
        mock_approved.title = "Approved"
        mock_approved.get_all_values.return_value = [
            APPROVED_HEADERS,
            ["tx_nov_1", "2026-11-10", "500", "UPI", "Zepto", "Groceries", "", "", "2026-11-10T11:00:00Z", "2026", "2026-11", "W46-2026", "Tuesday"]
        ]

        mock_wb.worksheets.return_value = [mock_inbox, mock_approved]
        self.backup_svc.sheets_svc.get_spreadsheet = MagicMock(return_value=mock_wb)
        self.backup_svc.sheets_svc.get_inbox_sheet = MagicMock(return_value=mock_inbox)
        self.backup_svc.sheets_svc.get_approved_sheet = MagicMock(return_value=mock_approved)

        res = self.backup_svc.backup_spreadsheet("2026-11", sheet_id="mock_sheet_id_999")
        self.assertTrue(res["ok"])
        self.assertTrue(os.path.exists(res["local_snapshot_path"]))
        self.assertEqual(res["inbox_rows_copied"], 2)
        self.assertEqual(res["approved_rows_copied"], 2)

        # Inspect local snapshot file
        with open(res["local_snapshot_path"], "r", encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["month_key"], "2026-11")
        self.assertIn("inbox_queue", data)
        self.assertIn("approved", data)

    def test_monthly_bill_archive_and_manifest_validation(self):
        """Verifies bill collector queries SQLite, downloads files, builds manifest.json, and produces valid ZIP."""
        # Mock Drive API file download
        mock_file_content = b"fake_bill_jpeg_content_12345"
        
        def mock_get_media(fileId):
            mock_req = MagicMock()
            mock_downloader = MagicMock()
            # Simulate MediaIoBaseDownload
            def fake_next_chunk():
                return None, True
            mock_downloader.next_chunk = fake_next_chunk
            return mock_req

        self.backup_svc.drive.files = MagicMock()
        mock_files = self.backup_svc.drive.files.return_value
        mock_files.get.return_value.execute.return_value = {"name": "zepto_receipt.jpg"}
        mock_files.get_media.return_value = MagicMock()

        # Patch MediaIoBaseDownload to write fake content
        with patch("services.monthly_backup_service.MediaIoBaseDownload") as mock_downloader_cls:
            instance = mock_downloader_cls.return_value
            def write_fake_bytes(buf, req):
                buf.write(mock_file_content)
                return instance
            mock_downloader_cls.side_effect = lambda buf, req: write_fake_bytes(buf, req)
            instance.next_chunk.return_value = (None, True)

            res = self.backup_svc.backup_monthly_bills("2026-11", upload_to_drive=False)

        self.assertTrue(res["ok"])
        self.assertEqual(res["testzip_result"], "ok")
        self.assertEqual(res["expected_bill_count"], 1)
        self.assertEqual(res["archived_bill_count"], 1)
        self.assertTrue(os.path.exists(res["archive_path"]))

        # Inspect ZIP contents
        with zipfile.ZipFile(res["archive_path"], "r") as zf:
            namelist = zf.namelist()
            self.assertIn("manifest.json", namelist)
            # Find the archived image
            img_members = [n for n in namelist if n != "manifest.json"]
            self.assertEqual(len(img_members), 1)
            self.assertIn("tx_nov_1", img_members[0])

            # Read manifest.json
            manifest_data = json.loads(zf.read("manifest.json").decode("utf-8"))
            self.assertEqual(manifest_data["month_key"], "2026-11")
            self.assertEqual(len(manifest_data["bills"]), 1)
            self.assertEqual(manifest_data["bills"][0]["txn_id"], "tx_nov_1")
            self.assertEqual(manifest_data["bills"][0]["status"], "ARCHIVED")

    def test_clear_operational_sheets_safeguards(self):
        """Verifies operational sheet clearing clears Approved data, clears completed Inbox rows, and retains pending."""
        mock_wb = MagicMock()
        mock_inbox = MagicMock()
        mock_approved = MagicMock()

        # Inbox has 1 header + 1 completed + 1 pending
        inbox_data = [
            INBOX_HEADERS,
            ["tx_1", "ts", "raw", "UPI", "500", "", "", "", "", "Zepto", "500", "Groceries", "", "TRUE", "OK", "APPROVED", "", "", ""],
            ["tx_2", "ts", "raw", "UPI", "200", "", "", "", "", "Swiggy", "", "Food", "", "TRUE", "OK", "PENDING_APPROVAL", "", "", ""]
        ]
        mock_inbox.get_all_values.return_value = inbox_data

        # Approved has 1 header + 2 data rows
        approved_data = [
            APPROVED_HEADERS,
            ["tx_1", "2026-11-10", "500", "UPI", "Zepto", "Groceries", "", "", "2026-11-10T11:00:00Z", "2026", "2026-11", "W46-2026", "Tuesday"],
            ["tx_old", "2026-11-05", "300", "Card", "Dmart", "Groceries", "", "", "2026-11-05T11:00:00Z", "2026", "2026-11", "W45-2026", "Wednesday"]
        ]
        mock_approved.get_all_values.return_value = approved_data

        self.backup_svc.sheets_svc.get_spreadsheet = MagicMock(return_value=mock_wb)
        self.backup_svc.sheets_svc.get_inbox_sheet = MagicMock(return_value=mock_inbox)
        self.backup_svc.sheets_svc.get_approved_sheet = MagicMock(return_value=mock_approved)

        res = self.backup_svc.clear_operational_sheets(preserve_pending_inbox=True)
        self.assertTrue(res["ok"])
        self.assertEqual(res["approved_rows_cleared"], 2)
        self.assertEqual(res["inbox_completed_cleared"], 1)
        self.assertEqual(res["inbox_pending_retained"], 1)

        # Verify mock_approved.batch_clear was called with range A2:...
        mock_approved.batch_clear.assert_called_once()
        clear_call_args = mock_approved.batch_clear.call_args[0][0]
        self.assertTrue(any("A2:" in r for r in clear_call_args))

        # Verify mock_inbox.append_rows was called to re-insert the pending row
        mock_inbox.append_rows.assert_called_once()
        retained = mock_inbox.append_rows.call_args[0][0]
        self.assertEqual(len(retained), 1)
        self.assertEqual(retained[0][0], "tx_2")

    def test_run_full_monthly_backup_verification_gate_aborts_on_failure(self):
        """Verifies full backup aborts operational clearance if any component validation fails."""
        # Force spreadsheet backup to fail
        self.backup_svc.backup_spreadsheet = MagicMock(return_value={"ok": False, "error": "Mock Drive network failure"})
        self.backup_svc.backup_sqlite_database = MagicMock(return_value={"ok": True, "quick_check": "ok", "backup_path": "test.db"})
        self.backup_svc.backup_monthly_bills = MagicMock(return_value={"ok": True, "testzip_result": "ok", "archive_path": "test.zip"})
        self.backup_svc.clear_operational_sheets = MagicMock()

        res = self.backup_svc.run_full_monthly_backup("2026-11", clear_sheets=True, upload_to_drive=False)
        self.assertFalse(res["ok"])
        self.assertEqual(res["status"], "FAILED")
        self.assertIn("Spreadsheet backup validation failed.", res["validation_errors"])

        # Operational sheets MUST NOT have been cleared!
        self.backup_svc.clear_operational_sheets.assert_not_called()
        self.assertIsNone(res["clear_result"])

    def test_run_full_monthly_backup_filters_approved_sheet_rows_by_month(self):
        """Multi-month Approved sheets must reconcile only rows belonging to the target month_key."""
        conn = get_db_connection(self.db_path)
        TransactionRepository(conn).upsert({
            "txn_id": "tx_dec_1",
            "transaction_date": "2026-12-01",
            "sms_timestamp": "2026-12-01T10:00:00+05:30",
            "sms_amount": 120.0,
            "final_amount": 120.0,
            "merchant": "Tea Shop",
            "category": "Food",
            "status": "APPROVED",
            "is_spend": 1,
            "month_key": "2026-12"
        })
        conn.close()

        mock_wb = MagicMock()
        mock_wb.id = "mock_sheet_multi_month"
        mock_wb.title = "Expense_Ledger"

        mock_inbox = MagicMock()
        mock_inbox.title = "Inbox Queue"
        mock_inbox.get_all_values.return_value = [INBOX_HEADERS]

        mock_approved = MagicMock()
        mock_approved.title = "Approved"
        mock_approved.get_all_values.return_value = [
            APPROVED_HEADERS,
            ["tx_nov_1", "2026-11-10", "500", "UPI", "Zepto", "Groceries", "", "", "2026-11-10T11:00:00Z", "2026", "2026-11", "W46-2026", "Tuesday"],
            ["tx_nov_2", "2026-11-15", "250", "UPI", "Swiggy", "Food", "", "", "2026-11-15T15:00:00Z", "2026", "2026-11", "W46-2026", "Sunday"],
            ["tx_dec_1", "2026-12-01", "120", "UPI", "Tea Shop", "Food", "", "", "2026-12-01T10:05:00Z", "2026", "2026-12", "W49-2026", "Tuesday"],
        ]

        mock_wb.worksheets.return_value = [mock_inbox, mock_approved]
        self.backup_svc.sheets_svc.get_spreadsheet = MagicMock(return_value=mock_wb)
        self.backup_svc.sheets_svc.get_inbox_sheet = MagicMock(return_value=mock_inbox)
        self.backup_svc.sheets_svc.get_approved_sheet = MagicMock(return_value=mock_approved)

        res = self.backup_svc.run_full_monthly_backup("2026-12", clear_sheets=False, upload_to_drive=False)
        self.assertTrue(res["ok"])
        self.assertEqual(res["status"], "COMPLETED")
        self.assertEqual(res["db_approved_count"], 1)
        self.assertEqual(res["sheet_approved_count"], 1)
        self.assertEqual(res["validation_errors"], [])

    def test_run_full_monthly_backup_detects_real_month_discrepancy(self):
        """Genuine missing rows within the target month_key must still be flagged as a discrepancy."""
        conn = get_db_connection(self.db_path)
        TransactionRepository(conn).upsert({
            "txn_id": "tx_dec_1",
            "transaction_date": "2026-12-01",
            "sms_timestamp": "2026-12-01T10:00:00+05:30",
            "sms_amount": 120.0,
            "final_amount": 120.0,
            "merchant": "Tea Shop",
            "category": "Food",
            "status": "APPROVED",
            "is_spend": 1,
            "month_key": "2026-12"
        })
        conn.close()

        mock_wb = MagicMock()
        mock_wb.id = "mock_sheet_discrepancy"
        mock_wb.title = "Expense_Ledger"

        mock_inbox = MagicMock()
        mock_inbox.title = "Inbox Queue"
        mock_inbox.get_all_values.return_value = [INBOX_HEADERS]

        mock_approved = MagicMock()
        mock_approved.title = "Approved"
        mock_approved.get_all_values.return_value = [
            APPROVED_HEADERS,
            ["tx_nov_1", "2026-11-10", "500", "UPI", "Zepto", "Groceries", "", "", "2026-11-10T11:00:00Z", "2026", "2026-11", "W46-2026", "Tuesday"],
            ["tx_dec_1", "2026-12-01", "120", "UPI", "Tea Shop", "Food", "", "", "2026-12-01T10:05:00Z", "2026", "2026-12", "W49-2026", "Tuesday"],
            ["tx_dec_2", "2026-12-02", "80", "UPI", "Bakery", "Food", "", "", "2026-12-02T10:05:00Z", "2026", "2026-12", "W49-2026", "Wednesday"],
        ]

        mock_wb.worksheets.return_value = [mock_inbox, mock_approved]
        self.backup_svc.sheets_svc.get_spreadsheet = MagicMock(return_value=mock_wb)
        self.backup_svc.sheets_svc.get_inbox_sheet = MagicMock(return_value=mock_inbox)
        self.backup_svc.sheets_svc.get_approved_sheet = MagicMock(return_value=mock_approved)

        res = self.backup_svc.run_full_monthly_backup("2026-12", clear_sheets=False, upload_to_drive=False)
        self.assertFalse(res["ok"])
        self.assertEqual(res["status"], "PARTIAL")
        self.assertEqual(res["db_approved_count"], 1)
        self.assertEqual(res["sheet_approved_count"], 2)
        self.assertIn(
            "Discrepancy: SQLite approved count (1) is less than sheet count (2).",
            res["validation_errors"],
        )


if __name__ == "__main__":
    unittest.main()
