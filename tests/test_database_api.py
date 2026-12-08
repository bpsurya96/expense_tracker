"""
Unit and Integration Tests for Database Management API Endpoints
Validates table metadata retrieval, pagination, record insertion, record update,
record deletion, and raw SQL query execution.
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
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

from backend.core.config import settings
from backend.core.database import Base, get_db
from backend.main import app
from database.connection import init_db


class TestDatabaseApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_dir = tempfile.TemporaryDirectory()
        cls.db_path = os.path.join(cls.temp_dir.name, "test_database_api.db")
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

    def test_01_get_tables(self):
        response = self.client.get("/api/v1/database/tables")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("tables", data)
        tables = data["tables"]
        self.assertIsInstance(tables, list)
        self.assertTrue(len(tables) > 0)
        table_names = [t["name"] for t in tables]
        self.assertIn("transactions", table_names)
        self.assertIn("category_rules", table_names)

        # Verify table metadata structure
        first_table = tables[0]
        self.assertIn("name", first_table)
        self.assertIn("row_count", first_table)
        self.assertIn("primary_key", first_table)
        self.assertIn("columns", first_table)

    def test_02_get_table_records(self):
        response = self.client.get(
            "/api/v1/database/tables/transactions",
            params={"page": 1, "page_size": 10, "sort_order": "desc"}
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["table"], "transactions")
        self.assertIn("primary_key", data)
        self.assertIn("total", data)
        self.assertIn("page", data)
        self.assertIn("rows", data)
        self.assertIsInstance(data["rows"], list)

    def test_03_crud_lifecycle_on_category_rules(self):
        # 1. Insert
        new_rule = {
            "data": {
                "keyword_or_vpa": "__test_keyword_pytest__",
                "default_category": "TestCategory",
                "enabled": 1
            }
        }
        create_res = self.client.post("/api/v1/database/tables/category_rules", json=new_rule)
        self.assertEqual(create_res.status_code, 200)
        created_data = create_res.json()
        self.assertTrue(created_data.get("ok"))
        created_id = created_data.get("inserted_id")
        self.assertIsNotNone(created_id)

        # 2. Update
        update_data = {
            "data": {
                "keyword_or_vpa": "__test_keyword_pytest_updated__",
                "default_category": "TestCategoryUpdated"
            }
        }
        update_res = self.client.put(f"/api/v1/database/tables/category_rules/{created_id}", json=update_data)
        self.assertEqual(update_res.status_code, 200)
        self.assertTrue(update_res.json().get("ok"))

        # Verify update through query
        query_res = self.client.post(
            "/api/v1/database/query",
            json={"query": f"SELECT keyword_or_vpa, default_category FROM category_rules WHERE id = {created_id}"}
        )
        self.assertEqual(query_res.status_code, 200)
        rows = query_res.json().get("rows", [])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["keyword_or_vpa"], "__test_keyword_pytest_updated__")

        # 3. Delete
        del_res = self.client.delete(f"/api/v1/database/tables/category_rules/{created_id}")
        self.assertEqual(del_res.status_code, 200)
        self.assertTrue(del_res.json().get("ok"))

        # Verify deletion
        verify_res = self.client.post(
            "/api/v1/database/query",
            json={"query": f"SELECT id FROM category_rules WHERE id = {created_id}"}
        )
        self.assertEqual(verify_res.status_code, 200)
        self.assertEqual(len(verify_res.json().get("rows", [])), 0)

    def test_04_execute_sql_query(self):
        query_payload = {
            "query": "SELECT COUNT(*) as total_txns FROM transactions"
        }
        response = self.client.post("/api/v1/database/query", json=query_payload)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data.get("ok"))
        self.assertIn("columns", data)
        self.assertIn("rows", data)
        self.assertIn("count", data)
        self.assertIn("elapsed_ms", data)
        self.assertEqual(data["columns"], ["total_txns"])

    def test_05_invalid_table_handling(self):
        response = self.client.get("/api/v1/database/tables/non_existent_table_xyz")
        self.assertEqual(response.status_code, 404)


if __name__ == "__main__":
    unittest.main()
