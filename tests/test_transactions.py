"""
Tests for Transaction & Bill Item Repository Operations
"""

import os
import sys
import unittest
import tempfile
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(repo_root))

from database.connection import get_db_connection, init_db
from database.repositories.transaction_repository import TransactionRepository
from database.repositories.bill_item_repository import BillItemRepository

class TestTransactions(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test_txns.db")
        init_db(self.db_path)
        self.conn = get_db_connection(self.db_path)
        self.txn_repo = TransactionRepository(self.conn)
        self.item_repo = BillItemRepository(self.conn)

    def tearDown(self):
        self.conn.close()
        self.temp_dir.cleanup()

    def test_unique_txn_id_and_idempotent_upsert(self):
        # Insert initial record
        self.txn_repo.upsert({
            "txn_id": "txn_abc_1",
            "sms_amount": 150.0,
            "merchant": "Blinkit",
            "status": "WAITING_INPUT"
        })

        # Upsert with new status and details without changing sms_amount
        self.txn_repo.upsert({
            "txn_id": "txn_abc_1",
            "merchant": "Blinkit Quick",
            "status": "PENDING_APPROVAL",
            "category": "Groceries"
        })

        txn = self.txn_repo.get_by_id("txn_abc_1")
        self.assertEqual(txn["sms_amount"], 150.0)
        self.assertEqual(txn["merchant"], "Blinkit Quick")
        self.assertEqual(txn["status"], "PENDING_APPROVAL")
        self.assertEqual(txn["category"], "Groceries")

        # Ensure no duplicates created
        all_txns = self.txn_repo.get_all()
        self.assertEqual(len(all_txns), 1)

    def test_status_transitions_and_approval_history(self):
        self.txn_repo.upsert({
            "txn_id": "txn_abc_2",
            "sms_amount": 320.0,
            "status": "WAITING_INPUT"
        })

        # Transition to PENDING_APPROVAL
        self.txn_repo.update_status("txn_abc_2", "PENDING_APPROVAL")
        t1 = self.txn_repo.get_by_id("txn_abc_2")
        self.assertEqual(t1["status"], "PENDING_APPROVAL")

        # Transition to APPROVED with final amount
        self.txn_repo.update_status("txn_abc_2", "APPROVED", final_amount=320.0, approved_at="2026-11-22T10:00:00Z")
        t2 = self.txn_repo.get_by_id("txn_abc_2")
        self.assertEqual(t2["status"], "APPROVED")
        self.assertEqual(t2["final_amount"], 320.0)
        self.assertEqual(t2["approved_at"], "2026-11-22T10:00:00Z")

    def test_cascade_delete_and_line_items(self):
        self.txn_repo.upsert({"txn_id": "txn_parent", "status": "APPROVED", "sms_amount": 200.0})
        self.item_repo.insert_batch([
            {"item_id": "item_1", "txn_id": "txn_parent", "item_name": "Eggs", "line_price": 60.0},
            {"item_id": "item_2", "txn_id": "txn_parent", "item_name": "Bread", "line_price": 40.0}
        ])

        items = self.item_repo.get_by_txn_id("txn_parent")
        self.assertEqual(len(items), 2)

        # Delete by txn_id
        deleted_count = self.item_repo.delete_by_txn_id("txn_parent")
        self.assertEqual(deleted_count, 2)
        self.assertEqual(len(self.item_repo.get_by_txn_id("txn_parent")), 0)

if __name__ == "__main__":
    unittest.main()
