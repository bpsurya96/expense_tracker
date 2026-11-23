"""
Unit Tests for Multi-Agent AI System & Supervisor
Validates agent registration, supervisor routing, tool safety, and API endpoints.
"""

import sys
import unittest
from pathlib import Path
from fastapi.testclient import TestClient

repo_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(repo_root))

from backend.main import app
from backend.ai.registry import AgentRegistry
from backend.ai.supervisor import AgentSupervisor
from backend.ai.tools.readonly_sql_tool import ReadOnlySQLTool

class TestMultiAgentSystem(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.supervisor = AgentSupervisor()
        cls.sql_tool = ReadOnlySQLTool()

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
            payload={"question": "What is my remaining budget for this month?"}
        )
        self.assertTrue(res.get("ok"))
        self.assertIn("Budget Status", res.get("answer", ""))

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
