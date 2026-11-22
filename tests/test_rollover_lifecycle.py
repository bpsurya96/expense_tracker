"""
Unit Tests for Monthly Rollover Lifecycle, Safety Locks, WAL-Safe DB Backup, and Idempotency
"""

import os
import sys
import unittest
import tempfile
import sqlite3
from unittest.mock import MagicMock, patch
from pathlib import Path

# Add project root to sys.path
repo_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(repo_root))

from services.monthly_rollover_service import MonthlyRolloverService, RolloverConcurrencyLock
from services.active_sheet_manager import ActiveSpreadsheetManager
from database.connection import get_db_connection, init_db

class TestRolloverLifecycle(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test_rollover_life.db")
        init_db(self.db_path)
        self.rollover_svc = MonthlyRolloverService(db_path=self.db_path)
        # Point backups dir to temp directory
        self.rollover_svc.backups_dir = Path(self.temp_dir.name) / "backups"
        self.rollover_svc.backups_dir.mkdir(parents=True, exist_ok=True)
        self.rollover_svc.lock_file = Path(self.temp_dir.name) / "rollover.lock"

    def tearDown(self):
        self.rollover_svc.close()
        self.temp_dir.cleanup()

    def test_concurrency_lock_prevents_overlapping_runs(self):
        """Verifies that acquiring the lock while another is active raises RuntimeError."""
        lock1 = RolloverConcurrencyLock(self.rollover_svc.lock_file)
        lock2 = RolloverConcurrencyLock(self.rollover_svc.lock_file)

        lock1.acquire()
        self.assertTrue(self.rollover_svc.lock_file.exists())

        # Second acquire should fail
        with self.assertRaises(RuntimeError):
            lock2.acquire()

        lock1.release()
        self.assertFalse(self.rollover_svc.lock_file.exists())

    def test_wal_safe_sqlite_backup_creation_and_integrity(self):
        """Verifies sqlite3.Connection.backup creates a clean, verifiable database file."""
        # Insert a sample row into source
        conn = get_db_connection(self.db_path)
        conn.execute("INSERT INTO transactions (txn_id, sms_amount) VALUES ('tx_bk_1', 999.0);")
        conn.commit()
        conn.close()

        # Run safe backup
        bk_path = self.rollover_svc.backup_sqlite_database("2026-11")
        self.assertTrue(os.path.exists(bk_path))
        self.assertIn("Expense_Tracker_DB_Backup_2026_11.db", bk_path)

        # Verify integrity and data of the backup file
        bk_conn = sqlite3.connect(bk_path)
        cur = bk_conn.cursor()
        cur.execute("PRAGMA quick_check;")
        self.assertEqual(cur.fetchone()[0], "ok")
        cur.execute("SELECT sms_amount FROM transactions WHERE txn_id = 'tx_bk_1';")
        self.assertEqual(cur.fetchone()[0], 999.0)
        bk_conn.close()

    def test_idempotency_refuses_completed_rerun_without_force(self):
        """Verifies that execute_monthly_rollover refuses to re-run if already COMPLETED, unless force=True."""
        # Mark month as completed in audit repo
        self.rollover_svc.audit_repo.record_monthly_rollover(
            month_key="2026-12",
            active_spreadsheet_id="sheet_old_123",
            backup_spreadsheet_id="bk_123",
            new_spreadsheet_id="sheet_new_456",
            rollover_status="COMPLETED"
        )

        # Call without force: must be rejected
        res_no_force = self.rollover_svc.execute_monthly_rollover("2026-12", force=False)
        self.assertFalse(res_no_force["ok"])
        self.assertIn("already completed rollover", res_no_force["message"])

    def test_active_sheet_manager_single_source_of_truth(self):
        """Verifies ActiveSpreadsheetManager picks up the latest completed rollover from DB."""
        mgr = ActiveSpreadsheetManager(db_path=self.db_path)

        # Before any records in DB, returns config / fallback
        initial_id = mgr.get_active_sheet_id()
        self.assertIsNotNone(initial_id)

        # Record a completed rollover with active flag
        self.rollover_svc.audit_repo.record_monthly_rollover(
            month_key="2026-11",
            active_spreadsheet_id="active_sheet_xyz",
            backup_spreadsheet_id="bk_xyz",
            new_spreadsheet_id="new_active_sheet_xyz",
            rollover_status="COMPLETED",
            is_active=1
        )

        active_id = mgr.get_active_sheet_id()
        self.assertEqual(active_id, "new_active_sheet_xyz")

if __name__ == "__main__":
    unittest.main()
