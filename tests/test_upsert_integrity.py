"""
Unit Tests for TransactionRepository.upsert() Data Integrity
"""

import os
import sys
import unittest
import tempfile
from pathlib import Path

# Add project root to sys.path
repo_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(repo_root))

from database.connection import get_db_connection, init_db
from database.repositories.transaction_repository import TransactionRepository

class TestUpsertIntegrity(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test_upsert.db")
        init_db(self.db_path)
        self.conn = get_db_connection(self.db_path)
        self.repo = TransactionRepository(self.conn)

    def tearDown(self):
        self.conn.close()
        self.temp_dir.cleanup()

    def test_new_record_creation_with_partial_data(self):
        """Verifies a brand new transaction can be created with minimal partial fields."""
        txn_id = self.repo.upsert({
            "txn_id": "tx_new_01",
            "sms_amount": 450.0,
            "raw_sms": "Spent INR 450 at Swiggy"
        })
        self.assertEqual(txn_id, "tx_new_01")
        row = self.repo.get_by_id("tx_new_01")
        self.assertIsNotNone(row)
        self.assertEqual(row["sms_amount"], 450.0)
        self.assertEqual(row["status"], "WAITING_INPUT")
        self.assertEqual(row["is_spend"], 1)

    def test_blank_incoming_string_does_not_overwrite_populated_value(self):
        """Verifies that empty string '' incoming from sheets does NOT erase populated DB fields."""
        # Initial creation with populated merchant and category
        self.repo.upsert({
            "txn_id": "tx_blank_01",
            "merchant": "Blinkit",
            "category": "Groceries",
            "user_note": "Dinner groceries"
        })

        # Incoming update with blank string fields
        self.repo.upsert({
            "txn_id": "tx_blank_01",
            "merchant": "",
            "category": "",
            "user_note": ""
        })

        row = self.repo.get_by_id("tx_blank_01")
        self.assertEqual(row["merchant"], "Blinkit", "Empty string should not overwrite populated merchant")
        self.assertEqual(row["category"], "Groceries", "Empty string should not overwrite populated category")
        self.assertEqual(row["user_note"], "Dinner groceries", "Empty string should not overwrite populated user_note")

    def test_whitespace_incoming_string_does_not_overwrite_populated_value(self):
        """Verifies that whitespace-only '   ' incoming value does not overwrite populated data."""
        self.repo.upsert({
            "txn_id": "tx_ws_01",
            "merchant": "Zepto",
            "category": "Groceries"
        })

        self.repo.upsert({
            "txn_id": "tx_ws_01",
            "merchant": "   ",
            "category": " \t "
        })

        row = self.repo.get_by_id("tx_ws_01")
        self.assertEqual(row["merchant"], "Zepto")
        self.assertEqual(row["category"], "Groceries")

    def test_none_incoming_value_preserves_existing_value(self):
        """Verifies that None in incoming dict preserves existing field values."""
        self.repo.upsert({
            "txn_id": "tx_none_01",
            "sms_amount": 120.0,
            "final_amount": 120.0,
            "merchant": "Uber"
        })

        self.repo.upsert({
            "txn_id": "tx_none_01",
            "sms_amount": None,
            "merchant": None
        })

        row = self.repo.get_by_id("tx_none_01")
        self.assertEqual(row["sms_amount"], 120.0)
        self.assertEqual(row["merchant"], "Uber")

    def test_non_blank_incoming_value_updates_existing_value(self):
        """Verifies valid non-empty updates successfully overwrite existing values."""
        self.repo.upsert({
            "txn_id": "tx_update_01",
            "merchant": "Old Merchant",
            "category": "Misc"
        })

        self.repo.upsert({
            "txn_id": "tx_update_01",
            "merchant": "Starbucks Coffee",
            "category": "Food"
        })

        row = self.repo.get_by_id("tx_update_01")
        self.assertEqual(row["merchant"], "Starbucks Coffee")
        self.assertEqual(row["category"], "Food")

    def test_explicit_clear_fields_works_as_intended(self):
        """Verifies that passing field names in explicit_clear_fields allows intentional clearing."""
        self.repo.upsert({
            "txn_id": "tx_clear_01",
            "merchant": "Flipkart",
            "user_note": "Old temporary note"
        })

        # Explicitly clear user_note
        self.repo.upsert(
            {"txn_id": "tx_clear_01", "user_note": ""},
            explicit_clear_fields=["user_note"]
        )

        row = self.repo.get_by_id("tx_clear_01")
        self.assertEqual(row["merchant"], "Flipkart")
        self.assertEqual(row["user_note"], "")

    def test_approved_status_cannot_be_reverted_to_pending(self):
        """Verifies that once an expense is APPROVED, a sync update with WAITING_INPUT or PENDING_APPROVAL cannot revert it."""
        self.repo.upsert({
            "txn_id": "tx_appr_01",
            "status": "APPROVED",
            "final_amount": 300.0,
            "merchant": "Amazon"
        })

        # Sync polling tries to update row with PENDING_APPROVAL or WAITING_INPUT
        self.repo.upsert({
            "txn_id": "tx_appr_01",
            "status": "PENDING_APPROVAL"
        })

        row = self.repo.get_by_id("tx_appr_01")
        self.assertEqual(row["status"], "APPROVED", "Approved status must not be reverted to PENDING_APPROVAL")

    def test_approved_final_amount_preserved(self):
        """Verifies that an approved transaction's final_amount cannot be set to 0 or None by partial sync."""
        self.repo.upsert({
            "txn_id": "tx_amt_01",
            "status": "APPROVED",
            "final_amount": 890.0,
            "merchant": "BigBasket"
        })

        self.repo.upsert({
            "txn_id": "tx_amt_01",
            "final_amount": 0.0
        })

        row = self.repo.get_by_id("tx_amt_01")
        self.assertEqual(row["final_amount"], 890.0)

if __name__ == "__main__":
    unittest.main()
