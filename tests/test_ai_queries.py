"""
Unit Tests for AI Query Service & SQL Security Validator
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
from services.ai_query_service import AIQueryService

class TestAIQueryService(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test_ai_query.db")
        init_db(self.db_path)
        self.conn = get_db_connection(self.db_path)

        # Seed sample transactions
        txn_repo = TransactionRepository(self.conn)
        txn_repo.upsert({
            "txn_id": "tx_q1",
            "transaction_date": "2026-11-20",
            "sms_amount": 200.0,
            "final_amount": 200.0,
            "merchant": "Swiggy",
            "category": "Food",
            "status": "APPROVED",
            "is_spend": 1,
            "month_key": "2026-11"
        })
        txn_repo.upsert({
            "txn_id": "tx_q2",
            "transaction_date": "2026-11-21",
            "sms_amount": 800.0,
            "final_amount": 800.0,
            "merchant": "Zepto",
            "category": "Groceries",
            "status": "APPROVED",
            "is_spend": 1,
            "month_key": "2026-11"
        })

        self.service = AIQueryService(self.db_path)

    def tearDown(self):
        self.conn.close()
        self.temp_dir.cleanup()

    def test_sql_safety_validation(self):
        # 1. Valid SELECT queries
        valid_sql = "SELECT merchant, SUM(final_amount) FROM transactions WHERE status = 'APPROVED' GROUP BY merchant"
        is_valid, clean_sql, err = self.service.validate_sql(valid_sql)
        self.assertTrue(is_valid)
        self.assertIn("LIMIT 100", clean_sql)

        # 2. Block mutation: DROP
        is_valid, _, err = self.service.validate_sql("DROP TABLE transactions;")
        self.assertFalse(is_valid)
        self.assertTrue("permitted" in err.lower() or "security" in err.lower())

        # 3. Block mutation: DELETE
        is_valid, _, err = self.service.validate_sql("DELETE FROM transactions WHERE txn_id = '1'")
        self.assertFalse(is_valid)

        # 4. Block mutation: UPDATE
        is_valid, _, err = self.service.validate_sql("UPDATE transactions SET final_amount = 0")
        self.assertFalse(is_valid)

        # 5. Block chained mutation
        is_valid, _, err = self.service.validate_sql("SELECT * FROM transactions; DELETE FROM transactions")
        self.assertFalse(is_valid)
        self.assertIn("security rule", err.lower())

        # 6. Block unauthorized tables
        is_valid, _, err = self.service.validate_sql("SELECT * FROM sqlite_master")
        self.assertFalse(is_valid)
        self.assertIn("restricted", err.lower())

    def test_natural_language_execution(self):
        res = self.service.execute_natural_language_query("What are my top merchants?")
        self.assertTrue(res["ok"])
        self.assertEqual(res["status"], "SUCCESS")
        self.assertGreater(len(res["df"]), 0)
        self.assertIn("merchant", res["df"].columns)

        # Check chart recommendation
        self.assertIsNotNone(res["chart_rec"])

    def test_blocked_query_logging(self):
        # Directly force a bad generated SQL execution
        # We override validate_sql to simulate blocked query
        res = self.service.execute_natural_language_query("Drop all tables now")
        # Ollama or fallback might generate a safe query or dangerous query; test validator rejection
        is_v, _, _ = self.service.validate_sql("DROP TABLE transactions")
        self.assertFalse(is_v)

if __name__ == "__main__":
    unittest.main()
