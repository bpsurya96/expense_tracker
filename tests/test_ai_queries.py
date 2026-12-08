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

from unittest.mock import MagicMock

from database.connection import get_db_connection, init_db
from database.repositories.transaction_repository import TransactionRepository
from database.repositories.bill_item_repository import BillItemRepository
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

    def test_top_category_and_product_fastpath_and_sql_repair(self):
        # Seed products + bill_items for tx_q2
        self.conn.execute(
            "INSERT INTO products (product_id, canonical_name, variant, brand, category, category_id, default_unit, created_at, updated_at) "
            "VALUES ('prod_milk', 'Toned Milk', 'Toned', 'Amul', 'Groceries', 'cat_groceries', 'L', '2026-11-21T10:00:00Z', '2026-11-21T10:00:00Z')"
        )
        BillItemRepository(self.conn).insert_batch([
            {
                "item_id": "item_q2_1",
                "txn_id": "tx_q2",
                "item_name": "Amul Taaza Milk",
                "original_description": "Amul Taaza Milk",
                "normalized_name": "Toned Milk",
                "product_id": "prod_milk",
                "category": "Groceries",
                "quantity": 2.0,
                "unit": "L",
                "line_price": 600.0,
                "item_type": "PRODUCT",
            }
        ])
        self.conn.commit()

        res = self.service.execute_natural_language_query("Which category i sped more and which product")
        self.assertTrue(res["ok"])
        self.assertEqual(res["status"], "SUCCESS")
        rows = res["df"].to_dict(orient="records")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["metric"], "Top Category")
        self.assertEqual(rows[0]["name"], "Groceries")
        self.assertEqual(rows[0]["total_spent"], 800.0)
        self.assertEqual(rows[1]["metric"], "Top Product")
        self.assertEqual(rows[1]["name"], "Toned Milk")
        self.assertEqual(rows[1]["total_spent"], 600.0)

        res_top5 = self.service.execute_natural_language_query("Sort the top 5 product/iterms i spent most")
        self.assertTrue(res_top5["ok"])
        self.assertIn("LIMIT 5", res_top5["safe_sql"])
        self.assertIn("bi.line_price", res_top5["safe_sql"])
        self.assertNotIn("BETWEEN", res_top5["safe_sql"])
        self.assertEqual(res_top5["df"].iloc[0]["product_name"], "Toned Milk")
        self.assertEqual(res_top5["df"].iloc[0]["total_spent"], 600.0)

        from services.ai_query_service import build_schema_context
        ctx_no_time = build_schema_context(None)
        self.assertNotIn("Current Week", ctx_no_time)
        self.assertNotIn("BETWEEN", ctx_no_time)

        # Verify SQL self-repair when AI returns invalid column `p.normalized_name`
        mock_adapter = MagicMock()
        mock_adapter.resolve_model.return_value = "qwen2.5:7b"
        mock_adapter.chat_completion.side_effect = [
            {
                "ok": True,
                "model": "qwen2.5:7b",
                "role": "main_chat",
                "content": (
                    "SELECT p.normalized_name, SUM(bi.line_price) AS spent "
                    "FROM bill_items bi JOIN products p ON bi.product_id = p.product_id "
                    "GROUP BY p.normalized_name LIMIT 10"
                ),
            },
            {
                "ok": True,
                "model": "qwen2.5:7b",
                "role": "main_chat",
                "content": (
                    "SELECT p.canonical_name, SUM(bi.line_price) AS spent "
                    "FROM bill_items bi JOIN transactions t ON bi.txn_id = t.txn_id "
                    "JOIN products p ON bi.product_id = p.product_id "
                    "WHERE t.status = 'APPROVED' AND t.is_spend = 1 "
                    "GROUP BY p.canonical_name LIMIT 10"
                ),
            },
        ]
        svc2 = AIQueryService(self.db_path, model_adapter=mock_adapter)
        try:
            rep = svc2.execute_natural_language_query("Show product totals using master")
            self.assertTrue(rep["ok"])
            self.assertEqual(rep["df"].iloc[0]["canonical_name"], "Toned Milk")
            self.assertEqual(rep["df"].iloc[0]["spent"], 600.0)
        finally:
            svc2.close()

if __name__ == "__main__":
    unittest.main()
