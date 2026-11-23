"""
Unit and Integration Tests for FastAPI REST Endpoints
Validates API endpoints, response schemas, and database transactions without mutating production state.
"""

import sys
import unittest
from pathlib import Path
from fastapi.testclient import TestClient

repo_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(repo_root))

from backend.main import app

class TestFastAPIEndpoints(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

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
        # 1. Get overview
        res_get = self.client.get("/api/v1/budgets?month=2026-11")
        self.assertEqual(res_get.status_code, 200)
        data = res_get.json()
        self.assertIn("categories", data)
        self.assertIn("pace_status", data)

        # 2. Set budget
        res_set = self.client.post("/api/v1/budgets", json={
            "month_key": "2026-11",
            "category": "Groceries",
            "amount_limit": 15000.0
        })
        self.assertEqual(res_set.status_code, 200)
        self.assertEqual(res_set.json()["amount_limit"], 15000.0)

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
