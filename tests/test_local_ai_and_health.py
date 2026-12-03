"""
Unit Tests for Phase 1 & 4:
- ModelAdapter role-based routing, legacy fallback, missing model, timeout, unavailable Ollama, embeddings API
- OllamaHealthService statuses & WSL2 host hint & non-destructive system resource detection
- Migration 007 row-count preservation, idempotency, and reversibility
"""

import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pydantic import BaseModel
from fastapi.testclient import TestClient

from backend.core.config import settings
from backend.ai.model_adapter import ModelAdapter
from backend.ai.ollama_health import OllamaHealthService, inspect_system_resources
from backend.main import app
from database.connection import init_db
from database.migrations.runner import downgrade_007_local_ai_ocr_and_product_embeddings


class _DummySchema(BaseModel):
    answer: str


class TestModelAdapterAndHealth(unittest.TestCase):
    def test_01_role_based_model_selection_and_legacy_fallback(self):
        with patch.object(settings, "OLLAMA_MODEL", "legacy-model:3b"), \
             patch.object(settings, "OLLAMA_CHAT_MODEL", "qwen3.5:4b"), \
             patch.object(settings, "OLLAMA_VISION_MODEL", "qwen3.5:4b"), \
             patch.object(settings, "OLLAMA_EMBED_MODEL", "qwen3-embedding:0.6b"), \
             patch.object(settings, "_CHAT_MODEL_EXPLICIT", True), \
             patch.object(settings, "_VISION_MODEL_EXPLICIT", True):
            adapter = ModelAdapter()
            self.assertEqual(adapter.resolve_model("chat"), "qwen3.5:4b")
            self.assertEqual(adapter.resolve_model("vision"), "qwen3.5:4b")
            self.assertEqual(adapter.resolve_model("embed"), "qwen3-embedding:0.6b")

        # When role-based chat is blank, fall back cleanly to legacy OLLAMA_MODEL,
        # while vision NEVER silently falls back to a text-only legacy OLLAMA_MODEL.
        with patch.object(settings, "OLLAMA_MODEL", "fallback-qwen:4b"), \
             patch.object(settings, "OLLAMA_CHAT_MODEL", ""), \
             patch.object(settings, "OLLAMA_VISION_MODEL", ""), \
             patch.object(settings, "_CHAT_MODEL_EXPLICIT", False), \
             patch.object(settings, "_VISION_MODEL_EXPLICIT", False):
            adapter2 = ModelAdapter()
            self.assertEqual(adapter2.resolve_model("chat"), "fallback-qwen:4b")
            self.assertEqual(adapter2.resolve_model("vision"), "qwen2.5vl:7b")

    def test_02_single_client_reuse_and_embedding_api_usage(self):
        mock_client = MagicMock()
        mock_client.embed.return_value = {"embeddings": [[0.1, 0.2, 0.3]]}

        with patch("backend.ai.model_adapter.ollama.Client", return_value=mock_client) as client_cls:
            adapter = ModelAdapter(host="http://172.22.144.1:11434", timeout_seconds=30.0)
            res1 = adapter.embed(["Amul Taaza Toned Milk 1L"])
            res2 = adapter.embed(["Mother Dairy Milk 1L"])

            self.assertTrue(res1["ok"])
            self.assertTrue(res2["ok"])
            self.assertEqual(res1["model"], settings.OLLAMA_EMBED_MODEL)
            self.assertEqual(res1["embeddings"], [[0.1, 0.2, 0.3]])
            # Client created once and reused!
            self.assertEqual(client_cls.call_count, 1)
            # Embedding uses client.embed(), NEVER client.chat()!
            self.assertEqual(mock_client.embed.call_count, 2)
            mock_client.chat.assert_not_called()

    def test_03_missing_model_timeout_and_ollama_unavailable_handling(self):
        mock_client = MagicMock()
        # 1. Missing model error -> clear pull command
        mock_client.chat.side_effect = RuntimeError("model 'qwen3.5:4b' not found, try pulling it first (404)")
        adapter = ModelAdapter(max_retries=1)
        adapter._cached_client = mock_client
        adapter._cached_client_key = (adapter.host, adapter.timeout_seconds)

        res_missing = adapter.chat_structured([{"role": "user", "content": "hi"}], _DummySchema, role="chat")
        self.assertFalse(res_missing["ok"])
        self.assertEqual(res_missing["error_type"], "model_not_installed")
        self.assertIn("ollama pull", res_missing["install_command"])

        # 2. Timeout error
        mock_client.chat.side_effect = TimeoutError("Read timed out")
        res_timeout = adapter.chat_completion([{"role": "user", "content": "hi"}], role="chat")
        self.assertFalse(res_timeout["ok"])
        self.assertEqual(res_timeout["error_type"], "timeout")

        # 3. Ollama unavailable -> health service reports Disconnected, app health remains healthy!
        mock_client.list.side_effect = ConnectionError("Connection refused")
        health = OllamaHealthService(adapter).check_health(timeout_seconds=adapter.timeout_seconds)
        self.assertEqual(health["status"], "Disconnected")
        self.assertFalse(health["connected"])

        client = TestClient(app)
        app_health = client.get("/api/health")
        self.assertEqual(app_health.status_code, 200)
        self.assertEqual(app_health.json()["status"], "healthy")

    def test_04_health_service_installed_and_missing_models(self):
        mock_client = MagicMock()
        mock_client.list.return_value = {
            "models": [
                {"model": "qwen2.5:7b"},
                {"model": "deepseek-r1:8b"},
                {"model": "qwen3.5:4b"},
                {"model": "qwen2.5vl:7b"},
            ]
        }
        mock_client.ps.return_value = {"models": [{"model": "qwen2.5:7b"}]}

        adapter = ModelAdapter(host="http://172.22.144.1:11434", timeout_seconds=5.0)
        adapter._cached_client = mock_client
        adapter._cached_client_key = (adapter.host, adapter.timeout_seconds)

        with patch.object(settings, "ENABLE_VISION", True), \
             patch.object(settings, "ENABLE_EMBEDDINGS", True), \
             patch.object(settings, "OLLAMA_CHAT_MODEL", "qwen2.5:7b"), \
             patch.object(settings, "OLLAMA_REASONING_MODEL", "deepseek-r1:8b"), \
             patch.object(settings, "OLLAMA_FAST_MODEL", "qwen3.5:4b"), \
             patch.object(settings, "OLLAMA_VISION_MODEL", "qwen2.5vl:7b"), \
             patch.object(settings, "OLLAMA_EMBED_MODEL", "qwen3-embedding:0.6b"):
            health = OllamaHealthService(adapter).check_health(timeout_seconds=5.0)
            self.assertTrue(health["connected"])
            self.assertEqual(health["status"], "Model not installed")
            self.assertTrue(health["roles"]["main_chat"]["installed"])
            self.assertTrue(health["roles"]["reasoning"]["installed"])
            self.assertTrue(health["roles"]["fast_classifier"]["installed"])
            self.assertTrue(health["roles"]["vision"]["installed"])
            self.assertFalse(health["roles"]["embedding"]["installed"])
            self.assertIn("ollama pull qwen3-embedding:0.6b", health["missing_install_commands"])

        # When embed is also installed -> Ready
        mock_client.list.return_value = {
            "models": [
                {"model": "qwen2.5:7b"},
                {"model": "deepseek-r1:8b"},
                {"model": "qwen3.5:4b"},
                {"model": "qwen2.5vl:7b"},
                {"model": "qwen3-embedding:0.6b"},
            ]
        }
        with patch.object(settings, "ENABLE_VISION", True), \
             patch.object(settings, "ENABLE_EMBEDDINGS", True), \
             patch.object(settings, "OLLAMA_CHAT_MODEL", "qwen2.5:7b"), \
             patch.object(settings, "OLLAMA_REASONING_MODEL", "deepseek-r1:8b"), \
             patch.object(settings, "OLLAMA_FAST_MODEL", "qwen3.5:4b"), \
             patch.object(settings, "OLLAMA_VISION_MODEL", "qwen2.5vl:7b"), \
             patch.object(settings, "OLLAMA_EMBED_MODEL", "qwen3-embedding:0.6b"):
            health_ready = OllamaHealthService(adapter).check_health(timeout_seconds=5.0)
            self.assertEqual(health_ready["status"], "Ready")
            self.assertEqual(health_ready["missing_install_commands"], [])

        res_hw = inspect_system_resources()
        self.assertIn("ram_total_gb", res_hw)
        self.assertIn("gpu_available", res_hw)

    def test_05_chat_structured_disables_thinking_and_stops_on_timeout(self):
        mock_client = MagicMock()
        msg = MagicMock()
        msg.content = '{"answer": "ok"}'
        resp = MagicMock()
        resp.message = msg
        mock_client.chat.return_value = resp

        adapter = ModelAdapter(max_retries=2)
        adapter._cached_client = mock_client
        adapter._cached_client_key = (adapter.host, adapter.timeout_seconds)

        res = adapter.chat_structured([{"role": "user", "content": "hi"}], _DummySchema, role="vision")
        self.assertTrue(res["ok"])
        self.assertEqual(mock_client.chat.call_args.kwargs.get("think"), False)

        # Timeout must not retry repeatedly
        mock_client.chat.reset_mock()
        mock_client.chat.side_effect = TimeoutError("Read timed out")
        res_to = adapter.chat_structured([{"role": "user", "content": "hi"}], _DummySchema, role="vision")
        self.assertFalse(res_to["ok"])
        self.assertEqual(res_to["error_type"], "timeout")
        self.assertEqual(mock_client.chat.call_count, 1)


class TestMigration007Safety(unittest.TestCase):
    def test_01_migration_007_preserves_counts_and_is_reversible(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "mig007.db")
            init_db(db_path)

            conn = sqlite3.connect(db_path)
            conn.execute(
                "INSERT INTO budgets (month_key, category, amount_limit, created_at, updated_at) "
                "VALUES ('2026-11', 'Groceries', 8000, '2026-11-01', '2026-11-01')"
            )
            conn.commit()
            versions = [r[0] for r in conn.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()]
            self.assertIn(7, versions)

            # Verify new columns exist
            prod_cols = {r[1] for r in conn.execute("PRAGMA table_info(products)").fetchall()}
            self.assertIn("pack_size", prod_cols)
            self.assertIn("embedding_json", prod_cols)
            rcpt_cols = {r[1] for r in conn.execute("PRAGMA table_info(receipts)").fetchall()}
            self.assertIn("ocr_status", rcpt_cols)
            self.assertIn("field_sources_json", rcpt_cols)

            # Downgrade 007 safely and verify budget row preserved
            downgrade_007_local_ai_ocr_and_product_embeddings(conn)
            prod_cols_after = {r[1] for r in conn.execute("PRAGMA table_info(products)").fetchall()}
            self.assertNotIn("embedding_json", prod_cols_after)
            cnt = conn.execute("SELECT COUNT(*) FROM budgets").fetchone()[0]
            self.assertEqual(cnt, 1)
            conn.close()

            # Re-apply cleanly (idempotency)
            init_db(db_path)
            conn2 = sqlite3.connect(db_path)
            prod_cols_re = {r[1] for r in conn2.execute("PRAGMA table_info(products)").fetchall()}
            self.assertIn("embedding_json", prod_cols_re)
            conn2.close()


if __name__ == "__main__":
    unittest.main()
