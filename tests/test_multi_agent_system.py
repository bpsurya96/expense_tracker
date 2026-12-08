"""
Unit Tests for Multi-Agent AI System & Supervisor
Validates agent registration, supervisor routing, tool safety, and API endpoints.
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
from backend.ai.registry import AgentRegistry
from backend.ai.supervisor import AgentSupervisor
from backend.ai.tools.readonly_sql_tool import ReadOnlySQLTool
from database.connection import init_db


class TestMultiAgentSystem(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_dir = tempfile.TemporaryDirectory()
        cls.db_path = os.path.join(cls.temp_dir.name, "test_multi_agent.db")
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
        cls.supervisor = AgentSupervisor()
        cls.sql_tool = ReadOnlySQLTool(db_path=cls.db_path)

    @classmethod
    def tearDownClass(cls):
        app.dependency_overrides.clear()
        cls.engine.dispose()
        settings.DB_PATH = cls._orig_db_path
        cls.temp_dir.cleanup()

    def test_01_all_six_agents_registered(self):
        registered = AgentRegistry.list_agents()
        expected = [
            "agent_categorisation",
            "agent_receipt_vision",
            "agent_financial_insights",
            "agent_budget_planner",
            "agent_conversational_assistant",
            "agent_data_health"
        ]
        for agent_id in expected:
            self.assertIn(agent_id, registered, f"Agent {agent_id} must be registered")

    def test_02_readonly_sql_tool_blocks_mutations(self):
        # 1. Blocks INSERT
        res_insert = self.sql_tool.execute("INSERT INTO transactions (txn_id) VALUES ('hack');")
        self.assertFalse(res_insert["ok"])
        self.assertTrue("Only SELECT" in res_insert["error"] or "Disallowed" in res_insert["error"])

        # 2. Blocks DROP
        res_drop = self.sql_tool.execute("DROP TABLE transactions;")
        self.assertFalse(res_drop["ok"])

        # 3. Blocks Unauthorized Table
        res_table = self.sql_tool.execute("SELECT * FROM schema_migrations;")
        self.assertFalse(res_table["ok"])
        self.assertIn("restricted", res_table["error"])

        # 4. Allows valid SELECT on transactions
        res_select = self.sql_tool.execute("SELECT txn_id, merchant, final_amount FROM transactions LIMIT 5;")
        self.assertTrue(res_select["ok"])
        self.assertIsInstance(res_select["rows"], list)

    def test_03_supervisor_budget_fast_path(self):
        res = self.supervisor.route_and_execute(
            request_type="conversational_query",
            payload={"question": "What is my remaining budget for this month?", "db_path": self.db_path}
        )
        self.assertTrue(res.get("ok"))
        self.assertIn("Monthly Budget Status", res.get("answer", ""))

    def test_04_supervisor_data_health_fast_path(self):
        res = self.supervisor.route_and_execute(
            request_type="conversational_query",
            payload={"question": "What is my latest backup status?"}
        )
        self.assertTrue(res.get("ok"))
        self.assertIn("Data Protection Health Summary", res.get("answer", ""))

    def test_05_api_ai_agents_endpoint(self):
        response = self.client.get("/api/v1/ai/agents")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("agents", data)
        self.assertGreaterEqual(len(data["agents"]), 6)

    def test_06_api_ai_query_endpoint(self):
        response = self.client.post("/api/v1/ai/query", json={"question": "Show my budget overview"})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data.get("ok"))
        self.assertIn("answer", data)

if __name__ == "__main__":
    unittest.main()
