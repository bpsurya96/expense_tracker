"""
Tests for Monthly Rollover Service
"""

import os
import sys
import unittest
import tempfile
from unittest.mock import MagicMock
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(repo_root))

from database.connection import get_db_connection, init_db
from database.repositories.audit_repository import AuditRepository
from services.monthly_rollover_service import MonthlyRolloverService

class TestRollover(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test_rollover.db")
        init_db(self.db_path)
        self.conn = get_db_connection(self.db_path)
        self.audit_repo = AuditRepository(self.conn)
        self.rollover_svc = MonthlyRolloverService(self.db_path)

    def tearDown(self):
        self.conn.close()
        self.temp_dir.cleanup()

    def test_monthly_rollover_audit_and_idempotency(self):
        # 1. Record completed rollover
        self.audit_repo.record_monthly_rollover(
            month_key="2026-10",
            active_spreadsheet_id="sheet_oct",
            backup_spreadsheet_id="backup_oct",
            new_spreadsheet_id="sheet_nov",
            rollover_status="COMPLETED"
        )

        history = self.audit_repo.get_monthly_history()
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["month_key"], "2026-10")
        self.assertEqual(history[0]["rollover_status"], "COMPLETED")

        # 2. Mock execute_monthly_rollover idempotency check
        res = self.rollover_svc.execute_monthly_rollover(
            new_month_key="2026-10",
            force=False
        )
        self.assertFalse(res["ok"])
        self.assertIn("already completed", res["message"])

    def test_two_tab_validation_logic(self):
        mock_wb = MagicMock()
        mock_ws1 = MagicMock()
        mock_ws1.title = "Inbox Queue"
        mock_ws2 = MagicMock()
        mock_ws2.title = "Approved"
        mock_wb.worksheets.return_value = [mock_ws1, mock_ws2]

        v = self.rollover_svc.sheets_svc.validate_two_tab_structure(mock_wb)
        self.assertTrue(v["is_valid"])
        self.assertEqual(v["tab_count"], 2)

        # Invalid if extra tabs exist
        mock_ws3 = MagicMock()
        mock_ws3.title = "Random_Tab"
        mock_wb.worksheets.return_value = [mock_ws1, mock_ws2, mock_ws3]
        v_invalid = self.rollover_svc.sheets_svc.validate_two_tab_structure(mock_wb)
        self.assertFalse(v_invalid["is_valid"])
        self.assertEqual(v_invalid["extra_tabs"], ["Random_Tab"])

if __name__ == "__main__":
    unittest.main()
