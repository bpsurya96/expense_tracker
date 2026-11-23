"""
Unit Tests for Disaster Recovery & Restore Utility
Verifies:
1. SQLite database restore (integrity verification, safety copy creation, SHA-256 validation).
2. Google Sheets operational data restore from local JSON snapshots (duplicate avoidance, header preservation).
3. Monthly bills ZIP archive restoration and unpacking.
"""

import os
import sys
import json
import zipfile
import tempfile
import sqlite3
import unittest
from pathlib import Path
from unittest.mock import MagicMock

# Add project root to sys.path
repo_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(repo_root))

from scripts.restore_from_backup import BackupRestorer
from database.connection import init_db, get_db_connection
from services.monthly_backup_service import compute_sha256
from services.google_sheets_service import APPROVED_HEADERS, INBOX_HEADERS


class TestBackupRestorer(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "live_active.db"
        init_db(str(self.db_path))

        self.restorer = BackupRestorer(db_path=str(self.db_path))
        self.restorer.backups_dir = Path(self.temp_dir.name) / "backups"
        self.restorer.backups_dir.mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_restore_sqlite_database_dry_run_and_live(self):
        # 1. Create a mock backup database
        bk_path = self.restorer.backups_dir / "Expense_Tracker_DB_Backup_2026_11.db"
        init_db(str(bk_path))
        conn_b = sqlite3.connect(str(bk_path))
        conn_b.execute("INSERT INTO transactions (txn_id, sms_amount, final_amount, status) VALUES ('tx_res_1', 100, 100, 'APPROVED');")
        conn_b.commit()
        conn_b.close()

        # Write companion .sha256
        sha = compute_sha256(bk_path)
        sha_file = self.restorer.backups_dir / "Expense_Tracker_DB_Backup_2026_11.db.sha256"
        sha_file.write_text(f"{sha}  Expense_Tracker_DB_Backup_2026_11.db\n", encoding="utf-8")

        # Dry run test
        dry_res = self.restorer.restore_sqlite_database("2026-11", dry_run=True)
        self.assertTrue(dry_res["ok"])
        self.assertTrue(dry_res["dry_run"])
        self.assertEqual(dry_res["quick_check"], "ok")
        self.assertEqual(dry_res["sha256"], sha)

        # Live restore test
        live_res = self.restorer.restore_sqlite_database("2026-11", dry_run=False)
        self.assertTrue(live_res["ok"])
        self.assertFalse(live_res["dry_run"])
        self.assertEqual(live_res["quick_check"], "ok")
        self.assertTrue(os.path.exists(live_res["safety_copy"]))

        # Verify restored row exists in active DB
        conn_live = sqlite3.connect(str(self.db_path))
        cur = conn_live.cursor()
        cur.execute("SELECT txn_id, final_amount FROM transactions WHERE txn_id = 'tx_res_1';")
        row = cur.fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row[0], "tx_res_1")
        self.assertEqual(row[1], 100.0)
        conn_live.close()

    def test_restore_sqlite_checksum_mismatch(self):
        bk_path = self.restorer.backups_dir / "Expense_Tracker_DB_Backup_2026_11.db"
        init_db(str(bk_path))

        # Write wrong checksum
        sha_file = self.restorer.backups_dir / "Expense_Tracker_DB_Backup_2026_11.db.sha256"
        sha_file.write_text("invalid_hash_value_12345  Expense_Tracker_DB_Backup_2026_11.db\n", encoding="utf-8")

        res = self.restorer.restore_sqlite_database("2026-11", dry_run=False)
        self.assertFalse(res["ok"])
        self.assertIn("checksum mismatch", res["error"])

    def test_restore_spreadsheet_from_snapshot(self):
        # Create a mock snapshot JSON
        snapshot_file = self.restorer.backups_dir / "Expense_Tracker_Spreadsheet_Backup_2026_11.json"
        snapshot_data = {
            "backup_name": "Expense_Tracker_Spreadsheet_Backup_2026_11",
            "month_key": "2026-11",
            "approved": [
                APPROVED_HEADERS,
                ["tx_s_1", "2026-11-10", "450", "UPI", "Dmart", "Groceries", "", "", "ts", "2026", "2026-11", "W46-2026", "Tuesday"],
                ["tx_s_2", "2026-11-12", "150", "Card", "Coffee", "Food", "", "", "ts", "2026", "2026-11", "W46-2026", "Thursday"]
            ],
            "inbox_queue": [
                INBOX_HEADERS
            ]
        }
        with open(snapshot_file, "w", encoding="utf-8") as f:
            json.dump(snapshot_data, f)

        mock_wb = MagicMock()
        mock_approved = MagicMock()
        # Simulate that tx_s_1 is already in sheet, tx_s_2 is missing
        mock_approved.get_all_values.return_value = [
            APPROVED_HEADERS,
            ["tx_s_1", "2026-11-10", "450", "UPI", "Dmart", "Groceries", "", "", "ts", "2026", "2026-11", "W46-2026", "Tuesday"]
        ]
        self.restorer.sheets_svc.get_spreadsheet = MagicMock(return_value=mock_wb)
        self.restorer.sheets_svc.get_approved_sheet = MagicMock(return_value=mock_approved)

        res = self.restorer.restore_spreadsheet("2026-11", restore_approved=True, dry_run=False)
        self.assertTrue(res["ok"])
        self.assertEqual(res["approved_rows_restored"], 1)

        # Check append_rows was called with tx_s_2 only (no duplicates)
        mock_approved.append_rows.assert_called_once()
        inserted = mock_approved.append_rows.call_args[0][0]
        self.assertEqual(len(inserted), 1)
        self.assertEqual(inserted[0][0], "tx_s_2")

    def test_restore_monthly_bills_zip(self):
        zip_path = self.restorer.backups_dir / "Expense_Tracker_Bills_Backup_2026_11.zip"
        manifest_data = {
            "archive_name": "Expense_Tracker_Bills_Backup_2026_11.zip",
            "month_key": "2026-11",
            "bills": [
                {"txn_id": "tx_b_1", "filename": "2026-11-10_500_Zepto_tx_b_1.jpg", "status": "ARCHIVED"}
            ]
        }

        # Build valid zip
        with zipfile.ZipFile(zip_path, "w") as zf:
            zf.writestr("manifest.json", json.dumps(manifest_data))
            zf.writestr("2026-11-10_500_Zepto_tx_b_1.jpg", b"fake_jpeg_bytes_999")

        # Test dry-run
        dry_res = self.restorer.restore_monthly_bills("2026-11", dry_run=True)
        self.assertTrue(dry_res["ok"])
        self.assertEqual(dry_res["member_count"], 2)
        self.assertEqual(dry_res["receipt_files"], ["2026-11-10_500_Zepto_tx_b_1.jpg"])

        # Test live extraction
        extract_dir = Path(self.temp_dir.name) / "extracted"
        live_res = self.restorer.restore_monthly_bills("2026-11", extract_to=extract_dir, dry_run=False)
        self.assertTrue(live_res["ok"])
        self.assertEqual(live_res["receipt_count"], 1)
        self.assertTrue((extract_dir / "2026-11-10_500_Zepto_tx_b_1.jpg").exists())


if __name__ == "__main__":
    unittest.main()
