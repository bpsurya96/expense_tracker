"""
Comprehensive Tests for AI Expense Query Fixes:
Covers merchant normalization, Asia/Kolkata date filtering, NULL & empty result handling,
Case A / Case B / Case C classification, and SQL security restrictions.
"""

import os
import sys
import unittest
import tempfile
from pathlib import Path
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

repo_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(repo_root))

from database.connection import get_db_connection, init_db
from database.repositories.transaction_repository import TransactionRepository
from services.ai_query_service import AIQueryService
from services.date_helper import (
    get_ist_today,
    get_ist_yesterday,
    get_ist_now,
    APP_TIMEZONE
)
from analytics.merchant_normalizer import (
    clean_merchant_name,
    matches_merchant,
    build_sql_merchant_filter
)

class TestAIExpenseQueryFixes(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test_query_fixes.db")
        init_db(self.db_path)
        self.conn = get_db_connection(self.db_path)
        self.txn_repo = TransactionRepository(self.conn)
        self.service = AIQueryService(self.db_path)

        self.today = get_ist_today()
        self.yesterday = get_ist_yesterday()

    def tearDown(self):
        self.conn.close()
        self.temp_dir.cleanup()

    # Scenario 1: Blinkit transaction stored as 'Blinkit'
    def test_01_blinkit_title_case_matching(self):
        self.txn_repo.upsert({
            "txn_id": "tx_b1",
            "transaction_date": self.today,
            "sms_timestamp": f"{self.today}T10:00:00+05:30",
            "merchant": "Blinkit",
            "sms_amount": 250.0,
            "final_amount": 250.0,
            "status": "APPROVED",
            "is_spend": 1
        })
        res = self.service.execute_natural_language_query("How much I spent in BLINKIT today?")
        self.assertTrue(res["ok"])
        self.assertEqual(res["feedback"]["case"], "CASE_C_VALID_SPEND")
        self.assertEqual(res["feedback"]["total_spent"], 250.0)
        self.assertEqual(res["feedback"]["match_count"], 1)

    # Scenario 2: Blinkit transaction stored as 'BLINKIT' (uppercase)
    def test_02_blinkit_uppercase_matching(self):
        self.txn_repo.upsert({
            "txn_id": "tx_b2",
            "transaction_date": self.today,
            "sms_timestamp": f"{self.today}T11:00:00+05:30",
            "merchant": "BLINKIT",
            "sms_amount": 350.0,
            "final_amount": 350.0,
            "status": "APPROVED",
            "is_spend": 1
        })
        res = self.service.execute_natural_language_query("How much I spent in blinkit today?")
        self.assertTrue(res["ok"])
        self.assertEqual(res["feedback"]["case"], "CASE_C_VALID_SPEND")
        self.assertEqual(res["feedback"]["total_spent"], 350.0)

    # Scenario 3: Merchant name with harmless suffix variation (e.g. 'Blinkit Ltd', 'Blinkit Commerce')
    def test_03_merchant_suffix_variation(self):
        self.txn_repo.upsert({
            "txn_id": "tx_b3",
            "transaction_date": self.today,
            "merchant": "Blinkit Commerce Private Limited",
            "sms_amount": 420.0,
            "final_amount": 420.0,
            "status": "APPROVED",
            "is_spend": 1
        })
        res = self.service.execute_natural_language_query("How much I spent in BLINKIT today?")
        self.assertTrue(res["ok"])
        self.assertEqual(res["feedback"]["case"], "CASE_C_VALID_SPEND")
        self.assertEqual(res["feedback"]["total_spent"], 420.0)

    # Scenario 4: Matching transaction from today
    def test_04_matching_transaction_from_today(self):
        self.txn_repo.upsert({
            "txn_id": "tx_today",
            "transaction_date": self.today,
            "merchant": "Blinkit",
            "final_amount": 180.0,
            "status": "APPROVED",
            "is_spend": 1
        })
        res = self.service.execute_natural_language_query("How much I spent in BLINKIT today?")
        self.assertEqual(res["feedback"]["total_spent"], 180.0)
        self.assertEqual(res["feedback"]["match_count"], 1)

    # Scenario 5: Matching transaction from yesterday must not be included when filtering for today
    def test_05_yesterday_transaction_excluded_from_today(self):
        self.txn_repo.upsert({
            "txn_id": "tx_yest",
            "transaction_date": self.yesterday,
            "sms_timestamp": f"{self.yesterday}T18:00:00+05:30",
            "merchant": "Blinkit",
            "final_amount": 500.0,
            "status": "APPROVED",
            "is_spend": 1
        })
        res = self.service.execute_natural_language_query("How much I spent in BLINKIT today?")
        self.assertTrue(res["ok"])
        # Should NOT include yesterday's ₹500 in today's total
        self.assertEqual(res["feedback"]["case"], "CASE_A_NO_MATCHES")
        self.assertEqual(res["feedback"]["match_count"], 0)
        self.assertIn("No approved Blinkit expenses found for today", res["feedback"]["message"])
        # But should suggest yesterday's transaction
        self.assertIsNotNone(res["feedback"].get("alternate_suggestion"))
        self.assertIn(self.yesterday, res["feedback"]["alternate_suggestion"])

    # Scenario 6: Transaction with different timestamp formats
    def test_06_supported_timestamp_formats(self):
        # Transaction where transaction_date is empty, but sms_timestamp is full ISO
        self.txn_repo.upsert({
            "txn_id": "tx_iso",
            "transaction_date": None,
            "sms_timestamp": f"{self.today}T08:30:15+05:30",
            "merchant": "Blinkit",
            "final_amount": 310.0,
            "status": "APPROVED",
            "is_spend": 1
        })
        res = self.service.execute_natural_language_query("How much I spent in BLINKIT today?")
        self.assertEqual(res["feedback"]["case"], "CASE_C_VALID_SPEND")
        self.assertEqual(res["feedback"]["total_spent"], 310.0)

    # Scenario 7: Approved spending transaction must be included
    def test_07_approved_spending_transaction(self):
        self.txn_repo.upsert({
            "txn_id": "tx_appr",
            "transaction_date": self.today,
            "merchant": "Blinkit",
            "final_amount": 150.0,
            "status": "APPROVED",
            "is_spend": 1
        })
        res = self.service.execute_natural_language_query("How much I spent in BLINKIT today?")
        self.assertEqual(res["feedback"]["total_spent"], 150.0)

    # Scenario 8: Pending transaction must be excluded
    def test_08_pending_transaction_excluded(self):
        self.txn_repo.upsert({
            "txn_id": "tx_pend",
            "transaction_date": self.today,
            "merchant": "Blinkit",
            "final_amount": 600.0,
            "status": "PENDING_APPROVAL",
            "is_spend": 1
        })
        res = self.service.execute_natural_language_query("How much I spent in BLINKIT today?")
        self.assertEqual(res["feedback"]["case"], "CASE_A_NO_MATCHES")
        self.assertEqual(res["feedback"]["match_count"], 0)

    # Scenario 9: Non-spending transaction must be excluded
    def test_09_non_spending_transaction_excluded(self):
        self.txn_repo.upsert({
            "txn_id": "tx_non_spend",
            "transaction_date": self.today,
            "merchant": "Blinkit",
            "final_amount": 1000.0,
            "status": "APPROVED",
            "is_spend": 0  # e.g. refund or transfer
        })
        res = self.service.execute_natural_language_query("How much I spent in BLINKIT today?")
        self.assertEqual(res["feedback"]["case"], "CASE_A_NO_MATCHES")
        self.assertEqual(res["feedback"]["match_count"], 0)

    # Scenario 10: Transaction with NULL final_amount (Case B)
    def test_10_null_final_amount_handling(self):
        self.txn_repo.upsert({
            "txn_id": "tx_null_amt",
            "transaction_date": self.today,
            "merchant": "Blinkit",
            "final_amount": None,
            "status": "APPROVED",
            "is_spend": 1
        })
        # Directly clear final_amount in database
        self.conn.execute("UPDATE transactions SET final_amount = NULL WHERE txn_id = 'tx_null_amt'")
        self.conn.commit()

        res = self.service.execute_natural_language_query("How much I spent in BLINKIT today?")
        self.assertTrue(res["ok"])
        self.assertEqual(res["feedback"]["case"], "CASE_B_NULL_AMOUNTS")
        self.assertIn("missing", res["feedback"]["message"])

    # Scenario 11: No matching merchant transactions (Case A)
    def test_11_no_matching_merchant_transactions(self):
        # Database only contains Amazon
        self.txn_repo.upsert({
            "txn_id": "tx_amz",
            "transaction_date": self.today,
            "merchant": "AMAZON",
            "final_amount": 499.0,
            "status": "APPROVED",
            "is_spend": 1
        })
        res = self.service.execute_natural_language_query("How much I spent in BLINKIT today?")
        self.assertTrue(res["ok"])
        self.assertEqual(res["feedback"]["case"], "CASE_A_NO_MATCHES")
        self.assertIn("No approved Blinkit expenses found", res["feedback"]["message"])

    # Scenario 12: Multiple matching transactions with correct SUM
    def test_12_multiple_matching_transactions_sum(self):
        self.txn_repo.upsert({
            "txn_id": "tx_m1",
            "transaction_date": self.today,
            "merchant": "BLINKIT",
            "final_amount": 200.0,
            "status": "APPROVED",
            "is_spend": 1
        })
        self.txn_repo.upsert({
            "txn_id": "tx_m2",
            "transaction_date": self.today,
            "merchant": "Blinkit Quick",
            "final_amount": 350.50,
            "status": "APPROVED",
            "is_spend": 1
        })
        res = self.service.execute_natural_language_query("How much I spent in BLINKIT today?")
        self.assertEqual(res["feedback"]["case"], "CASE_C_VALID_SPEND")
        self.assertEqual(res["feedback"]["total_spent"], 550.50)
        self.assertEqual(res["feedback"]["match_count"], 2)

    # Scenario 13: Multiple transactions with a mixture of valid and NULL amounts
    def test_13_mixture_valid_and_null_amounts(self):
        self.txn_repo.upsert({
            "txn_id": "tx_mix1",
            "transaction_date": self.today,
            "merchant": "Blinkit",
            "final_amount": 300.0,
            "status": "APPROVED",
            "is_spend": 1
        })
        self.txn_repo.upsert({
            "txn_id": "tx_mix2",
            "transaction_date": self.today,
            "merchant": "Blinkit",
            "final_amount": None,
            "status": "APPROVED",
            "is_spend": 1
        })
        self.conn.execute("UPDATE transactions SET final_amount = NULL WHERE txn_id = 'tx_mix2'")
        self.conn.commit()

        res = self.service.execute_natural_language_query("How much I spent in BLINKIT today?")
        self.assertTrue(res["ok"])
        # Should sum the non-null amount and report matches
        self.assertEqual(res["feedback"]["case"], "CASE_C_VALID_SPEND")
        self.assertEqual(res["feedback"]["total_spent"], 300.0)
        self.assertEqual(res["feedback"]["match_count"], 2)

    # Scenario 14: SQL injection and write-operation attempts must be rejected
    def test_14_sql_injection_and_write_operations_rejected(self):
        dangerous_inputs = [
            "DROP TABLE transactions;",
            "SELECT * FROM transactions; DELETE FROM transactions;",
            "UPDATE transactions SET final_amount = 9999",
            "INSERT INTO transactions (txn_id) VALUES ('hacked')",
            "ATTACH DATABASE 'evil.db' AS evil"
        ]
        for injection in dangerous_inputs:
            is_valid, _, err = self.service.validate_sql(injection)
            self.assertFalse(is_valid, f"Expected '{injection}' to be rejected")

        # Test engine-level authorizer rejects write queries
        ro_conn = self.service.query_repo._get_read_only_conn()
        try:
            with self.assertRaises(Exception):
                ro_conn.execute("DELETE FROM transactions")
        finally:
            if ro_conn is not self.service.query_repo.conn:
                ro_conn.close()

if __name__ == "__main__":
    unittest.main()
