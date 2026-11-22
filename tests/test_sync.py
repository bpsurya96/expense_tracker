"""
Tests for Synchronization Service & Idempotent Processing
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
from database.repositories.transaction_repository import TransactionRepository
from database.repositories.audit_repository import AuditRepository
from services.sync_service import SyncService

class TestSync(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test_sync.db")
        init_db(self.db_path)
        self.conn = get_db_connection(self.db_path)
        self.txn_repo = TransactionRepository(self.conn)
        self.audit_repo = AuditRepository(self.conn)
        self.sync_svc = SyncService(self.db_path)

    def tearDown(self):
        self.conn.close()
        self.temp_dir.cleanup()

    def test_sync_inbox_from_sheet_mock(self):
        # Create mock workbook and worksheet
        mock_wb = MagicMock()
        mock_wb.id = "mock_sheet_123"
        mock_ws = MagicMock()

        headers = [
            "txn_id", "sms_timestamp", "raw_sms", "payment_mode", "sms_amount",
            "telegram_msg_id", "user_note", "bill_file_id", "bill_drive_url",
            "ai_merchant", "ai_bill_amount", "ai_category", "ai_summary",
            "ai_is_spend", "parse_check", "status", "locked_at"
        ]
        row_1 = [
            "tx_mock_1", "2026-11-22T10:00:00Z", "Debited Rs.450 to Zepto", "UPI", "450",
            "10", "groceries", "", "", "", "", "", "", "TRUE", "", "READY_FOR_AI", ""
        ]
        row_2 = [
            "tx_mock_2", "2026-11-22T10:05:00Z", "Debited Rs.150 to Swiggy", "UPI", "150",
            "11", "", "", "", "Swiggy", "", "Food", "Food spend", "TRUE", "OK", "APPROVED", ""
        ]

        mock_ws.get_all_values.return_value = [headers, row_1, row_2]
        self.sync_svc.sheets_svc.get_inbox_sheet = MagicMock(return_value=mock_ws)

        items_needing_ai = self.sync_svc.sync_inbox_from_sheet(mock_wb)

        # tx_mock_1 should be detected as needing AI
        self.assertEqual(len(items_needing_ai), 1)
        self.assertEqual(items_needing_ai[0][1]["txn_id"], "tx_mock_1")

        # Both records must be saved in SQLite
        all_txns = self.txn_repo.get_all()
        self.assertEqual(len(all_txns), 2)

        # Re-running sync must be idempotent (no duplicates)
        items_re_run = self.sync_svc.sync_inbox_from_sheet(mock_wb)
        self.assertEqual(len(self.txn_repo.get_all()), 2)

    def test_reconcile_status_from_telegram_callback(self):
        # Existing transaction in PENDING_APPROVAL
        self.txn_repo.upsert({
            "txn_id": "tx_recon_1",
            "sms_amount": 300.0,
            "status": "PENDING_APPROVAL"
        })

        mock_wb = MagicMock()
        mock_wb.id = "mock_sheet_123"
        mock_ws = MagicMock()
        headers = ["txn_id", "sms_timestamp", "raw_sms", "payment_mode", "sms_amount", "status"]
        row_approved = ["tx_recon_1", "2026-11-22T10:00:00Z", "Raw", "UPI", "300", "APPROVED"]

        mock_ws.get_all_values.return_value = [headers, row_approved]
        self.sync_svc.sheets_svc.get_inbox_sheet = MagicMock(return_value=mock_ws)

        self.sync_svc.sync_inbox_from_sheet(mock_wb)

        # Status in SQLite should be updated to APPROVED
        updated = self.txn_repo.get_by_id("tx_recon_1")
        self.assertEqual(updated["status"], "APPROVED")

        # Approval history must be recorded
        history = self.audit_repo.get_approval_history("tx_recon_1")
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["new_status"], "APPROVED")

if __name__ == "__main__":
    unittest.main()
