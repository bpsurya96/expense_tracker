"""
Tests for AI Extraction Logging & Schema Validation
"""

import os
import sys
import unittest
import tempfile
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(repo_root))

from database.connection import get_db_connection, init_db
from database.repositories.extraction_repository import ExtractionRepository
from worker import ExpenseExtraction, BillItem

class TestAIExtraction(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test_ai_ext.db")
        init_db(self.db_path)
        self.conn = get_db_connection(self.db_path)
        self.ext_repo = ExtractionRepository(self.conn)

    def tearDown(self):
        self.conn.close()
        self.temp_dir.cleanup()

    def test_pydantic_schema_validation(self):
        raw_json = """
        {
            "merchant": "Zepto",
            "bill_total": 450.0,
            "category": "Groceries",
            "summary": "Grocery items from Zepto",
            "is_spend": true,
            "items": [
                {
                    "name": "Amul Milk 500ml",
                    "category": "Dairy",
                    "qty": 2.0,
                    "unit": "pcs",
                    "price": 54.0
                }
            ]
        }
        """
        extracted = ExpenseExtraction.model_validate_json(raw_json)
        self.assertEqual(extracted.merchant, "Zepto")
        self.assertEqual(extracted.bill_total, 450.0)
        self.assertEqual(extracted.category, "Groceries")
        self.assertEqual(len(extracted.items), 1)
        self.assertEqual(extracted.items[0].name, "Amul Milk 500ml")

    def test_immutable_extraction_logging(self):
        # First extraction attempt
        id1 = self.ext_repo.log_extraction(
            txn_id="tx_ext_1",
            model_name="qwen3.5:4b",
            execution_status="SUCCESS",
            raw_response='{"merchant": "Zepto"}',
            structured_output={"merchant": "Zepto"},
            execution_time_ms=1100,
            confidence_score=0.92
        )

        # Second extraction attempt for same txn_id (e.g. comparison or re-run)
        id2 = self.ext_repo.log_extraction(
            txn_id="tx_ext_1",
            model_name="rule_engine",
            execution_status="SUCCESS",
            raw_response="Rule matched: zepto",
            structured_output={"merchant": "Zepto"},
            execution_time_ms=5,
            confidence_score=1.0
        )

        self.assertNotEqual(id1, id2)

        # Both attempts must be preserved
        logs = self.ext_repo.get_by_txn_id("tx_ext_1")
        self.assertEqual(len(logs), 2)

        # Metrics verification
        metrics = self.ext_repo.get_metrics()
        self.assertEqual(metrics["total_attempts"], 2)
        self.assertEqual(metrics["successful_attempts"], 2)
        self.assertEqual(metrics["success_rate"], 100.0)
        self.assertEqual(metrics["model_counts"]["qwen3.5:4b"], 1)
        self.assertEqual(metrics["model_counts"]["rule_engine"], 1)

if __name__ == "__main__":
    unittest.main()
