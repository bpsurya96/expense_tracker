"""
Unit Tests for SQLite Database & Repositories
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
from database.repositories.bill_item_repository import BillItemRepository
from database.repositories.extraction_repository import ExtractionRepository
from database.repositories.query_repository import QueryRepository
from database.repositories.audit_repository import AuditRepository

class TestDatabase(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test_expense.db")
        init_db(self.db_path)
        self.conn = get_db_connection(self.db_path)

    def tearDown(self):
        self.conn.close()
        self.temp_dir.cleanup()

    def test_schema_migrations(self):
        cur = self.conn.cursor()
        cur.execute("SELECT version, name FROM schema_migrations ORDER BY version ASC;")
        migrations = cur.fetchall()
        self.assertGreaterEqual(len(migrations), 1)
        self.assertEqual(migrations[0]["version"], 1)

    def test_transaction_crud(self):
        repo = TransactionRepository(self.conn)
        txn_data = {
            "txn_id": "tx_1001",
            "sms_timestamp": "2026-11-20T10:00:00Z",
            "transaction_date": "2026-11-20",
            "raw_sms": "Spent Rs.250 at Starbucks",
            "payment_mode": "UPI",
            "sms_amount": 250.0,
            "merchant": "Starbucks",
            "category": "Food",
            "status": "WAITING_INPUT"
        }
        repo.upsert(txn_data)

        fetched = repo.get_by_id("tx_1001")
        self.assertIsNotNone(fetched)
        self.assertEqual(fetched["sms_amount"], 250.0)
        self.assertEqual(fetched["merchant"], "Starbucks")
        self.assertEqual(fetched["month_key"], "2026-11")

        # Update status to APPROVED
        repo.update_status("tx_1001", "APPROVED", final_amount=250.0, approved_at="2026-11-20T10:05:00Z")
        updated = repo.get_by_id("tx_1001")
        self.assertEqual(updated["status"], "APPROVED")
        self.assertEqual(updated["final_amount"], 250.0)

        # Count by status
        counts = repo.count_by_status()
        self.assertEqual(counts.get("APPROVED"), 1)

    def test_bill_items(self):
        txn_repo = TransactionRepository(self.conn)
        txn_repo.upsert({
            "txn_id": "tx_2001",
            "transaction_date": "2026-11-21",
            "sms_amount": 500.0,
            "status": "PENDING_APPROVAL"
        })

        item_repo = BillItemRepository(self.conn)
        items = [
            {
                "item_id": "tx_2001_i1",
                "txn_id": "tx_2001",
                "item_name": "Milk 1L",
                "micro_category": "Dairy",
                "quantity": 2,
                "unit": "pack",
                "line_price": 70.0
            },
            {
                "item_id": "tx_2001_i2",
                "txn_id": "tx_2001",
                "item_name": "Bread",
                "micro_category": "Bakery",
                "quantity": 1,
                "unit": "pack",
                "line_price": 45.0
            }
        ]
        inserted_count = item_repo.insert_batch(items)
        self.assertEqual(inserted_count, 2)

        fetched_items = item_repo.get_by_txn_id("tx_2001")
        self.assertEqual(len(fetched_items), 2)
        self.assertEqual(fetched_items[0]["item_name"], "Milk 1L")

    def test_ai_extraction_logging(self):
        ext_repo = ExtractionRepository(self.conn)
        log_id = ext_repo.log_extraction(
            txn_id="tx_3001",
            model_name="qwen3.5:4b",
            execution_status="SUCCESS",
            raw_response='{"merchant": "Zepto", "category": "Groceries"}',
            structured_output={"merchant": "Zepto", "category": "Groceries"},
            execution_time_ms=1250,
            confidence_score=0.95
        )
        self.assertGreater(log_id, 0)

        logs = ext_repo.get_by_txn_id("tx_3001")
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0]["model_name"], "qwen3.5:4b")

        metrics = ext_repo.get_metrics()
        self.assertEqual(metrics["total_attempts"], 1)
        self.assertEqual(metrics["successful_attempts"], 1)
        self.assertEqual(metrics["success_rate"], 100.0)

    def test_ai_query_repository(self):
        query_repo = QueryRepository(self.conn)
        qid = query_repo.log_query(
            user_question="Top merchants",
            generated_sql="SELECT merchant, SUM(final_amount) FROM transactions GROUP BY merchant",
            execution_status="SUCCESS",
            execution_time_ms=15,
            result_count=3,
            result_snapshot=[{"merchant": "Blinkit", "total": 350}]
        )
        self.assertIsNotNone(qid)

        q = query_repo.get_by_id(qid)
        self.assertEqual(q["user_question"], "Top merchants")

        # Test execute_read_only_query
        cols, rows = query_repo.execute_read_only_query("SELECT 1 AS num, 'test' AS name")
        self.assertEqual(cols, ["num", "name"])
        self.assertEqual(rows[0]["num"], 1)

    def test_audit_repository(self):
        audit = AuditRepository(self.conn)

        # Category rules
        audit.upsert_category_rule("swiggy", "Food", auto_ignore=False)
        audit.upsert_category_rule("cred payment", "Not a Spend / Transfer", auto_ignore=True)
        rules = audit.get_category_rules()
        self.assertEqual(len(rules), 2)

        # Approval history
        audit.log_approval("tx_5001", "PENDING_APPROVAL", "APPROVED", "USER_CLICK", "Approved from TG")
        hist = audit.get_approval_history("tx_5001")
        self.assertEqual(len(hist), 1)
        self.assertEqual(hist[0]["new_status"], "APPROVED")

        # Sync log
        audit.log_sync("POLL_INBOX", "SHEETS_TO_SQLITE", "SUCCESS", txn_id="tx_5001")
        sync_logs = audit.get_sync_logs()
        self.assertEqual(len(sync_logs), 1)

        # Monthly rollover
        audit.record_monthly_rollover("2026-11", "sheet_123", "backup_456", "new_789", "COMPLETED")
        m_hist = audit.get_monthly_history()
        self.assertEqual(len(m_hist), 1)
        self.assertEqual(m_hist[0]["month_key"], "2026-11")

if __name__ == "__main__":
    unittest.main()
