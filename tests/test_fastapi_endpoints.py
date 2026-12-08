"""
Unit and Integration Tests for FastAPI REST Endpoints
Validates API endpoints, response schemas, and database transactions without mutating production state.
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

repo_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(repo_root))

from backend.core.config import settings
from backend.core.database import Base, get_db
from backend.main import app
from database.connection import init_db


class TestFastAPIEndpoints(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_dir = tempfile.TemporaryDirectory()
        cls.db_path = os.path.join(cls.temp_dir.name, "test_fastapi_ep.db")
        cls._orig_db_path = settings.DB_PATH
        settings.DB_PATH = cls.db_path
        init_db(cls.db_path)

        cls.engine = create_engine(
            f"sqlite:///{Path(cls.db_path).resolve().as_posix()}",
            connect_args={"check_same_thread": False},
        )

        @event.listens_for(cls.engine, "connect")
        def _pragmas(dbapi_con, _):
            cur = dbapi_con.cursor()
            cur.execute("PRAGMA foreign_keys = ON;")
            cur.execute("PRAGMA journal_mode = WAL;")
            cur.close()

        Base.metadata.create_all(bind=cls.engine)
        cls.Session = sessionmaker(autocommit=False, autoflush=False, bind=cls.engine, expire_on_commit=False)

        def _override_db():
            db = cls.Session()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = _override_db
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        app.dependency_overrides.clear()
        cls.engine.dispose()
        settings.DB_PATH = cls._orig_db_path
        cls.temp_dir.cleanup()

    def test_01_health_check(self):
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "healthy")
        self.assertEqual(data["version"], "2.0.0")

        # Test serving React frontend at root
        res_root = self.client.get("/")
        self.assertEqual(res_root.status_code, 200)
        self.assertIn("html", res_root.headers.get("content-type", ""))

    def test_02_dashboard_summary(self):
        response = self.client.get("/api/v1/dashboard/summary")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("total_spent", data)
        self.assertIn("category_breakdown", data)
        self.assertIn("recent_transactions", data)
        self.assertIn("pending_count", data)

    def test_03_transactions_list(self):
        response = self.client.get("/api/v1/transactions?page=1&page_size=10")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("items", data)
        self.assertIn("total", data)
        self.assertIsInstance(data["items"], list)

    def test_04_manual_transaction_lifecycle(self):
        # 1. Create
        payload = {
            "merchant": "Test Mart",
            "amount": 250.0,
            "category": "Groceries",
            "payment_mode": "UPI",
            "description": "Test expense for API validation"
        }
        res_create = self.client.post("/api/v1/transactions", json=payload)
        self.assertEqual(res_create.status_code, 201)
        created = res_create.json()
        txn_id = created["txn_id"]
        self.assertEqual(created["merchant"], "Test Mart")
        self.assertEqual(created["amount"], 250.0)

        # 2. Get Detail
        res_get = self.client.get(f"/api/v1/transactions/{txn_id}")
        self.assertEqual(res_get.status_code, 200)
        self.assertEqual(res_get.json()["category"], "Groceries")

        # 3. Update
        res_update = self.client.put(f"/api/v1/transactions/{txn_id}", json={"amount": 300.0})
        self.assertEqual(res_update.status_code, 200)
        self.assertEqual(res_update.json()["amount"], 300.0)

        # 4. Delete
        res_del = self.client.delete(f"/api/v1/transactions/{txn_id}")
        self.assertEqual(res_del.status_code, 200)
        self.assertTrue(res_del.json()["ok"])

        # 5. Verify gone
        res_gone = self.client.get(f"/api/v1/transactions/{txn_id}")
        self.assertEqual(res_gone.status_code, 404)

    def test_05_inbox_endpoints(self):
        response = self.client.get("/api/v1/inbox")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("items", data)
        self.assertIn("count", data)

    def test_06_budgets_endpoints(self):
        # 1. Get overview (single overall monthly budget)
        res_get = self.client.get("/api/v1/budgets?month=2026-11")
        self.assertEqual(res_get.status_code, 200)
        data = res_get.json()
        self.assertIn("budget_amount", data)
        self.assertIn("remaining_budget", data)
        self.assertIn("utilization_pct", data)
        self.assertIn("history", data)

        # 2. Set overall monthly budget
        res_set = self.client.post("/api/v1/budgets", json={
            "month_key": "2026-11",
            "budget_amount": 50000.0,
            "notes": "Test overall cap"
        })
        self.assertEqual(res_set.status_code, 200)
        self.assertEqual(res_set.json()["budget_amount"], 50000.0)
        self.assertEqual(res_set.json()["month_key"], "2026-11")

    def test_07_backup_status(self):
        response = self.client.get("/api/v1/backup/status")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("status", data)
        self.assertIn("cloud_destination", data)

    def test_08_settings_endpoints(self):
        response = self.client.get("/api/v1/settings")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("categories", data)
        self.assertIn("integrations", data)

if __name__ == "__main__":
    unittest.main()
