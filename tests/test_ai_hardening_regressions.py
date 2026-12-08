"""
Regression, Security & Adversarial Tests for Hardened 5-Role AI Model Architecture:
- Settings API transaction atomicity & runtime config rollback
- Strict role validation (unknown/misspelled roles never fall back to main_chat)
- SQLite engine-level table allowlist & adversarial SQL protections
- Safe SQL generation fallback (no misleading generic transactions on AI failure)
- Ollama model capability validation (beyond mere tag presence)
- Legacy OLLAMA_MODEL configuration precedence & safety
- Concurrency, cancellation, model switching, and AI usage logging accuracy
"""

from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.core.config import settings, apply_persisted_settings
from backend.core.database import Base, get_db
from backend.ai.model_adapter import ModelAdapter, _GLOBAL_AI_MONITOR, shared_model_adapter
from backend.ai.model_registry import (
    InvalidModelRoleError,
    ModelRegistry,
    ModelRole,
    check_role_model_compatibility,
    normalize_role,
)
from backend.ai.ollama_health import OllamaHealthService
from backend.ai.tools.readonly_sql_tool import ReadOnlySQLTool
from backend.ai.usage_logger import ModelUsageTracker
from backend.main import app
from database.connection import get_db_connection, init_db
from database.repositories.query_repository import QueryRepository
from database.repositories.transaction_repository import TransactionRepository
from services.ai_query_service import AIQueryService


class _OutSchema(BaseModel):
    label: str


def _make_chat_resp(content: str, in_tok: int = 10, out_tok: int = 5):
    msg = MagicMock()
    msg.content = content
    resp = MagicMock()
    resp.message = msg
    resp.prompt_eval_count = in_tok
    resp.eval_count = out_tok
    return resp


class TestSettingsAtomicity(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "settings_atomic.db")
        init_db(self.db_path)
        self.engine = create_engine(
            f"sqlite:///{Path(self.db_path).as_posix()}",
            connect_args={"check_same_thread": False},
        )
        Base.metadata.create_all(bind=self.engine)
        self.Session = sessionmaker(bind=self.engine)

        def _override_db():
            db = self.Session()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = _override_db
        self.client = TestClient(app)
        apply_persisted_settings({})

    def tearDown(self):
        app.dependency_overrides.clear()
        self.engine.dispose()
        apply_persisted_settings({})
        shared_model_adapter.invalidate_model_cache()
        self.tmp.cleanup()

    def test_valid_multi_setting_update_and_shared_adapter_sync(self):
        res = self.client.put(
            "/api/v1/settings",
            json={
                "currency": "$",
                "ollama_chat_model": "qwen2.5:14b",
                "ollama_reasoning_model": "deepseek-r1:14b",
                "ollama_fast_model": "qwen3.5:4b",
                "ollama_timeout_seconds": 240,
            },
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["settings"]["currency"], "$")
        self.assertEqual(shared_model_adapter.resolve_model("main_chat"), "qwen2.5:14b")
        self.assertEqual(shared_model_adapter.resolve_model("reasoning"), "deepseek-r1:14b")
        self.assertEqual(shared_model_adapter.timeout_seconds, 240.0)

    def test_invalid_final_field_rolls_back_all_changes(self):
        # Seed initial known valid state
        ok_res = self.client.put(
            "/api/v1/settings",
            json={"currency": "₹", "ollama_chat_model": "qwen2.5:7b"},
        )
        self.assertEqual(ok_res.status_code, 200)

        # Send multi-field payload where first fields are valid and final field is invalid
        bad_res = self.client.put(
            "/api/v1/settings",
            json={
                "currency": "€",
                "ollama_chat_model": "custom-chat:7b",
                "ollama_host": "ftp://invalid-host",
            },
        )
        self.assertEqual(bad_res.status_code, 400)

        # Neither DB nor runtime settings should have partial updates
        self.assertEqual(settings.DEFAULT_CURRENCY, "₹")
        self.assertEqual(settings.OLLAMA_CHAT_MODEL, "qwen2.5:7b")
        self.assertEqual(shared_model_adapter.resolve_model("main_chat"), "qwen2.5:7b")

        conn = sqlite3.connect(self.db_path)
        rows = dict(conn.execute("SELECT key, value FROM app_settings").fetchall())
        conn.close()
        self.assertEqual(rows.get("currency"), "₹")
        self.assertEqual(rows.get("ollama_chat_model"), "qwen2.5:7b")

    def test_invalid_fallback_prevents_all_earlier_changes(self):
        self.client.put("/api/v1/settings", json={"currency": "₹", "ollama_fast_model": "qwen3.5:4b"})

        bad_res = self.client.put(
            "/api/v1/settings",
            json={
                "currency": "£",
                "ollama_fast_model": "custom-fast:3b",
                "ollama_reasoning_fallback_model": "custom-fast:3b",
            },
        )
        self.assertEqual(bad_res.status_code, 400)
        self.assertEqual(settings.DEFAULT_CURRENCY, "₹")
        self.assertEqual(settings.OLLAMA_FAST_MODEL, "qwen3.5:4b")

    def test_database_error_rolls_back_and_leaves_runtime_unchanged(self):
        self.client.put("/api/v1/settings", json={"currency": "₹", "ollama_chat_model": "qwen2.5:7b"})

        def _failing_commit_session():
            db = self.Session()
            db.commit = MagicMock(side_effect=RuntimeError("simulated disk full"))
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = _failing_commit_session
        res = self.client.put(
            "/api/v1/settings",
            json={"currency": "$", "ollama_chat_model": "qwen2.5:14b"},
        )
        self.assertEqual(res.status_code, 500)
        self.assertEqual(settings.DEFAULT_CURRENCY, "₹")
        self.assertEqual(settings.OLLAMA_CHAT_MODEL, "qwen2.5:7b")

        conn = sqlite3.connect(self.db_path)
        rows = dict(conn.execute("SELECT key, value FROM app_settings").fetchall())
        conn.close()
        self.assertEqual(rows.get("currency"), "₹")
        self.assertEqual(rows.get("ollama_chat_model"), "qwen2.5:7b")


class TestStrictRoleValidation(unittest.TestCase):
    def test_all_five_canonical_roles_and_legacy_aliases_resolve(self):
        self.assertEqual(normalize_role("main_chat"), ModelRole.MAIN_CHAT)
        self.assertEqual(normalize_role("reasoning"), ModelRole.REASONING)
        self.assertEqual(normalize_role("fast_classifier"), ModelRole.FAST_CLASSIFIER)
        self.assertEqual(normalize_role("vision"), ModelRole.VISION)
        self.assertEqual(normalize_role("embedding"), ModelRole.EMBEDDING)

        expected_aliases = {
            "chat": ModelRole.MAIN_CHAT,
            "dialogue": ModelRole.MAIN_CHAT,
            "auditor": ModelRole.MAIN_CHAT,
            "default": ModelRole.MAIN_CHAT,
            "complex_reasoning": ModelRole.REASONING,
            "analyst": ModelRole.REASONING,
            "sql_reasoning": ModelRole.REASONING,
            "fast": ModelRole.FAST_CLASSIFIER,
            "classifier": ModelRole.FAST_CLASSIFIER,
            "categorisation": ModelRole.FAST_CLASSIFIER,
            "extraction": ModelRole.FAST_CLASSIFIER,
            "receipt_vision": ModelRole.VISION,
            "ocr_vision": ModelRole.VISION,
            "embed": ModelRole.EMBEDDING,
            "embeddings": ModelRole.EMBEDDING,
        }
        for alias, target in expected_aliases.items():
            self.assertEqual(normalize_role(alias), target)

    def test_unknown_and_misspelled_roles_raise_and_never_call_ollama(self):
        for bad_role in ("reasonig", "unknown_role", "", "   ", None):
            with self.assertRaises((InvalidModelRoleError, ValueError)):
                normalize_role(bad_role)

        mock_client = MagicMock()
        adapter = ModelAdapter(usage_tracker=ModelUsageTracker(), db_path=":memory:")
        adapter._cached_client = mock_client
        adapter._cached_client_key = (adapter.host, adapter.timeout_seconds)

        for method_call in (
            lambda: adapter.resolve_model("reasonig"),
            lambda: adapter.chat_completion([{"role": "user", "content": "hi"}], role="reasonig"),
            lambda: adapter.chat_structured([{"role": "user", "content": "hi"}], _OutSchema, role="reasonig"),
            lambda: adapter.chat_structured([{"role": "user", "content": "hi"}], _OutSchema, role=""),
            lambda: adapter.embed(["milk"], role="reasonig"),
        ):
            with self.assertRaises(InvalidModelRoleError):
                method_call()

        mock_client.list.assert_not_called()
        mock_client.chat.assert_not_called()
        mock_client.embed.assert_not_called()

    def test_api_test_model_rejects_unknown_role_with_400(self):
        client = TestClient(app)
        res = client.post("/api/v1/settings/ollama/test-model", json={"role": "reasonig"})
        self.assertEqual(res.status_code, 400)
        self.assertIn("Unknown model role", res.json()["detail"])


class TestSQLTableAllowlistAdversarial(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "sql_allowlist.db")
        init_db(self.db_path)
        self.conn = get_db_connection(self.db_path)
        TransactionRepository(self.conn).upsert({
            "txn_id": "tx_sql_1",
            "transaction_date": "2026-11-10",
            "sms_amount": 250.0,
            "final_amount": 250.0,
            "merchant": "BigBasket",
            "category": "Groceries",
            "status": "APPROVED",
            "is_spend": 1,
            "month_key": "2026-11",
        })
        self.conn.execute(
            "INSERT INTO monthly_budgets (month_key, budget_amount, created_at, updated_at) "
            "VALUES ('2026-11', 5000.0, '2026-11-01', '2026-11-01')"
        )
        self.conn.commit()
        self.repo = QueryRepository(self.conn, db_path=self.db_path)
        self.tool = ReadOnlySQLTool(db_path=self.db_path)

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def test_allowed_tables_and_valid_joins_succeed(self):
        for tbl in ("categories", "transactions", "bill_items", "category_rules", "products", "product_aliases", "receipts", "monthly_budgets"):
            res = self.tool.execute(f"SELECT COUNT(*) AS c FROM {tbl}")
            self.assertTrue(res["ok"], res.get("error"))

        join_sql = (
            "WITH cte AS (SELECT txn_id, merchant, final_amount FROM transactions WHERE status = 'APPROVED') "
            "SELECT c.merchant, b.item_name FROM cte c "
            "LEFT JOIN bill_items b ON b.txn_id = c.txn_id "
            "LEFT JOIN products p ON p.product_id = b.product_id"
        )
        res_join = self.tool.execute(join_sql)
        self.assertTrue(res_join["ok"], res_join.get("error"))
        self.assertEqual(res_join["rows"][0]["merchant"], "BigBasket")

    def test_disallowed_tables_blocked_at_authorizer_and_validator(self):
        disallowed = [
            "SELECT * FROM sync_logs",
            "SELECT * FROM ai_extraction_logs",
            "SELECT * FROM approval_history",
            "SELECT * FROM ai_model_usage_logs",
            "SELECT * FROM app_settings",
            "SELECT * FROM sqlite_master",
            "SELECT * FROM sqlite_schema",
            'SELECT * FROM "monthly_sheet_history"',
            "SELECT * FROM `app_settings`",
            "SELECT * FROM [ai_extraction_logs]",
            "WITH x AS (SELECT * FROM sync_logs) SELECT * FROM x",
            "SELECT * FROM transactions WHERE txn_id IN (SELECT txn_id FROM approval_history)",
            "SELECT t.* FROM (SELECT txn_id FROM transactions) t, app_settings b",
        ]
        for sql in disallowed:
            ok, _, _ = self.tool.validate_sql(sql)
            self.assertFalse(ok, f"Validator should reject: {sql}")
            with self.assertRaises(sqlite3.DatabaseError):
                self.repo.execute_read_only_query(sql)

    def test_mutations_ddl_attach_multistmt_and_dangerous_functions_fail(self):
        bad_stmts = [
            "INSERT INTO transactions (txn_id) VALUES ('evil')",
            "UPDATE transactions SET final_amount = 0",
            "DELETE FROM transactions",
            "DROP TABLE transactions",
            "ALTER TABLE transactions ADD COLUMN evil TEXT",
            "CREATE TABLE evil (x INT)",
            "ATTACH DATABASE ':memory:' AS evil",
            "DETACH DATABASE main",
            "SELECT * FROM transactions; DELETE FROM transactions;",
            "SELECT readfile('/etc/passwd')",
            "SELECT writefile('/tmp/x', 'y')",
            "SELECT load_extension('evil')",
            "SELECT randomblob(1000)",
            "SELECT zeroblob(1000)",
            "SELECT sqlite_version()",
        ]
        for sql in bad_stmts:
            res = self.tool.execute(sql)
            self.assertFalse(res["ok"], f"Tool should reject: {sql}")
            with self.assertRaises(sqlite3.DatabaseError):
                self.repo.execute_read_only_query(sql)


class TestSQLFallbackCorrectness(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "sql_fallback.db")
        init_db(self.db_path)
        conn = get_db_connection(self.db_path)
        TransactionRepository(conn).upsert({
            "txn_id": "tx_fb1",
            "transaction_date": "2026-11-10",
            "sms_amount": 320.0,
            "final_amount": 320.0,
            "merchant": "Swiggy",
            "category": "Food",
            "status": "APPROVED",
            "is_spend": 1,
            "month_key": "2026-11",
        })
        conn.close()

        self.mock_client = MagicMock()
        self.adapter = ModelAdapter(usage_tracker=ModelUsageTracker(), max_retries=0)
        self.adapter._cached_client = self.mock_client
        self.adapter._cached_client_key = (self.adapter.host, self.adapter.timeout_seconds)

    def tearDown(self):
        self.tmp.cleanup()

    def test_simple_supported_spending_query_uses_deterministic_fastpath(self):
        svc = AIQueryService(db_path=self.db_path, model_adapter=self.adapter)
        try:
            res = svc.execute_natural_language_query("How much did I spend this month?")
            self.assertTrue(res["ok"])
            self.assertEqual(res["outcome"], "deterministic_sql")
            self.assertEqual(res["sql_source"], "deterministic")
            self.assertEqual(res["model_used"], "deterministic_sql_fastpath")
            self.mock_client.chat.assert_not_called()
        finally:
            svc.close()

    def test_unsupported_complex_questions_never_return_generic_transactions(self):
        self.mock_client.list.return_value = {"models": [{"model": "deepseek-r1:8b"}]}
        self.mock_client.chat.side_effect = ConnectionError("Connection refused")

        complex_questions = [
            "What is my grocery spending across six months?",
            "Compare current and previous month spending",
            "Show me unusual spending this quarter",
            "What is my average monthly expenditure?",
        ]
        svc = AIQueryService(db_path=self.db_path, model_adapter=self.adapter)
        try:
            for q in complex_questions:
                res = svc.execute_natural_language_query(q)
                self.assertFalse(res["ok"], f"Expected failure for '{q}'")
                self.assertEqual(res["status"], "GENERATION_FAILED")
                self.assertEqual(res["outcome"], "query_generation_failed")
                self.assertEqual(res["safe_sql"], "")
                self.assertTrue(res["df"].empty)
                self.assertNotEqual(res["model_used"], "deterministic_sql_fallback")
                self.assertIn("AI SQL generation failed", res["error"])
        finally:
            svc.close()

    def test_sql_validation_failure_never_executes_query(self):
        self.mock_client.list.return_value = {"models": [{"model": "qwen2.5:7b"}]}
        self.mock_client.chat.return_value = _make_chat_resp("SELECT * FROM app_settings")

        svc = AIQueryService(db_path=self.db_path, model_adapter=self.adapter)
        try:
            with patch.object(svc.query_repo, "execute_read_only_query") as exec_spy:
                res = svc.execute_natural_language_query("List my category budgets")
                self.assertFalse(res["ok"])
                self.assertEqual(res["status"], "BLOCKED")
                self.assertEqual(res["outcome"], "sql_validation_failed")
                exec_spy.assert_not_called()
        finally:
            svc.close()

    def test_sql_execution_failure_is_reported_accurately(self):
        self.mock_client.list.return_value = {"models": [{"model": "qwen2.5:7b"}]}
        self.mock_client.chat.return_value = _make_chat_resp(
            "SELECT nonexistent_column FROM transactions LIMIT 5"
        )
        svc = AIQueryService(db_path=self.db_path, model_adapter=self.adapter)
        try:
            res = svc.execute_natural_language_query("Show nonexistent column")
            self.assertFalse(res["ok"])
            self.assertEqual(res["status"], "ERROR")
            self.assertEqual(res["outcome"], "sql_execution_failed")
            self.assertIn("nonexistent_column", res["error"])
        finally:
            svc.close()


class TestModelCapabilityValidation(unittest.TestCase):
    def _build_capability_mock_client(self):
        mock_client = MagicMock()
        mock_client.list.return_value = {
            "models": [
                {"model": "custom-chat-name:latest"},
                {"model": "custom-embed-name:latest"},
                {"model": "custom-vision-name:latest"},
                {"model": "custom-vision-nocomp:latest"},
            ]
        }
        caps_by_model = {
            "custom-chat-name:latest": {"capabilities": ["completion"]},
            "custom-embed-name:latest": {"capabilities": ["embedding"]},
            "custom-vision-name:latest": {"capabilities": ["completion", "vision"]},
            "custom-vision-nocomp:latest": {"capabilities": ["vision"]},
        }
        mock_client.show.side_effect = lambda m: caps_by_model.get(m, {})
        return mock_client

    def test_capability_matrix_without_name_assumptions(self):
        # Even with opaque names, capabilities come strictly from Ollama metadata
        self.assertFalse(
            check_role_model_compatibility("main_chat", {"capabilities": ["embedding"]}, "m")["compatible"]
        )
        self.assertFalse(
            check_role_model_compatibility("vision", {"capabilities": ["completion"]}, "m")["compatible"]
        )
        self.assertFalse(
            check_role_model_compatibility("vision", {"capabilities": ["vision"]}, "m")["compatible"]
        )
        self.assertFalse(
            check_role_model_compatibility("embedding", {"capabilities": ["completion"]}, "m")["compatible"]
        )
        self.assertTrue(
            check_role_model_compatibility("vision", {"capabilities": ["completion", "vision"]}, "m")["compatible"]
        )
        self.assertTrue(
            check_role_model_compatibility("embedding", {"capabilities": ["embedding"]}, "m")["compatible"]
        )

    def test_adapter_rejects_incompatible_primary_and_incompatible_fallback(self):
        mock_client = self._build_capability_mock_client()
        adapter = ModelAdapter(
            chat_model="custom-embed-name:latest",
            vision_model="custom-chat-name:latest",
            embed_model="custom-chat-name:latest",
            fallback_models={"vision": "custom-vision-nocomp:latest"},
            usage_tracker=ModelUsageTracker(),
        )
        adapter._cached_client = mock_client
        adapter._cached_client_key = (adapter.host, adapter.timeout_seconds)

        res_chat = adapter.validate_model_for_role("main_chat")
        self.assertFalse(res_chat["ok"])
        self.assertEqual(res_chat["error_type"], "model_incompatible")

        res_vis = adapter.validate_model_for_role("vision")
        self.assertFalse(res_vis["ok"])
        self.assertEqual(res_vis["error_type"], "model_incompatible")

        res_emb = adapter.validate_model_for_role("embedding")
        self.assertFalse(res_emb["ok"])
        self.assertEqual(res_emb["error_type"], "model_incompatible")

        # Compatible vision primary succeeds
        adapter_ok = ModelAdapter(
            vision_model="custom-vision-name:latest",
            usage_tracker=ModelUsageTracker(),
        )
        adapter_ok._cached_client = mock_client
        adapter_ok._cached_client_key = (adapter_ok.host, adapter_ok.timeout_seconds)
        res_vis_ok = adapter_ok.validate_model_for_role("vision")
        self.assertTrue(res_vis_ok["ok"])
        self.assertTrue(res_vis_ok["compatible"])

    def test_health_reports_missing_separate_from_incompatible(self):
        mock_client = self._build_capability_mock_client()
        adapter = ModelAdapter(
            timeout_seconds=5.0,
            chat_model="custom-embed-name:latest",  # installed but incompatible
            reasoning_model="missing-reason:8b",    # missing
            fast_model="custom-chat-name:latest",   # installed & compatible
            vision_model="custom-vision-name:latest",  # installed & compatible
            embed_model="custom-embed-name:latest",    # installed & compatible
            db_path=":memory:",
        )
        adapter._cached_client = mock_client
        adapter._cached_client_key = (adapter.host, adapter.timeout_seconds)

        health = OllamaHealthService(adapter).check_health(timeout_seconds=5.0)
        self.assertTrue(health["connected"])
        self.assertEqual(health["status"], "Incompatible Model")
        self.assertEqual(health["missing_install_commands"], ["ollama pull missing-reason:8b"])
        self.assertEqual(len(health["incompatible_roles"]), 1)
        self.assertEqual(health["incompatible_roles"][0]["role"], "main_chat")
        self.assertEqual(health["roles"]["main_chat"]["status"], "Incompatible")
        self.assertEqual(health["roles"]["reasoning"]["status"], "Model not installed")

    def test_settings_api_rejects_incompatible_primary_and_fallback_before_save(self):
        tmp = tempfile.TemporaryDirectory()
        db_path = os.path.join(tmp.name, "cap_settings.db")
        init_db(db_path)
        engine = create_engine(f"sqlite:///{Path(db_path).as_posix()}", connect_args={"check_same_thread": False})
        Base.metadata.create_all(bind=engine)
        Session = sessionmaker(bind=engine)

        def _override_db():
            db = Session()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = _override_db
        mock_client = self._build_capability_mock_client()
        old_cached = shared_model_adapter._cached_client
        old_key = shared_model_adapter._cached_client_key
        shared_model_adapter._cached_client = mock_client
        shared_model_adapter._cached_client_key = (shared_model_adapter.host, shared_model_adapter.timeout_seconds)
        try:
            client = TestClient(app)
            # Embedding model assigned as main_chat -> rejected
            bad1 = client.put("/api/v1/settings", json={"ollama_chat_model": "custom-embed-name:latest"})
            self.assertEqual(bad1.status_code, 400)
            # Text-only model assigned as vision fallback -> rejected
            bad2 = client.put(
                "/api/v1/settings",
                json={
                    "ollama_vision_model": "custom-vision-name:latest",
                    "ollama_vision_fallback_model": "custom-chat-name:latest",
                },
            )
            self.assertEqual(bad2.status_code, 400)
            # Compatible models accepted
            good = client.put(
                "/api/v1/settings",
                json={
                    "ollama_chat_model": "custom-chat-name:latest",
                    "ollama_vision_model": "custom-vision-name:latest",
                    "ollama_embed_model": "custom-embed-name:latest",
                },
            )
            self.assertEqual(good.status_code, 200)
        finally:
            shared_model_adapter._cached_client = old_cached
            shared_model_adapter._cached_client_key = old_key
            shared_model_adapter.invalidate_model_cache()
            app.dependency_overrides.clear()
            engine.dispose()
            apply_persisted_settings({})
            tmp.cleanup()


class TestLegacyConfigPrecedence(unittest.TestCase):
    def tearDown(self):
        apply_persisted_settings({})

    def test_only_legacy_ollama_model_configured(self):
        env_patch = {
            "OLLAMA_MODEL": "legacy-chat:7b",
            "OLLAMA_CHAT_MODEL": "",
            "OLLAMA_REASONING_MODEL": "",
            "OLLAMA_FAST_MODEL": "",
            "OLLAMA_VISION_MODEL": "",
            "OLLAMA_EMBED_MODEL": "",
        }
        with patch.dict(os.environ, env_patch, clear=False):
            apply_persisted_settings({})
            reg = ModelRegistry()
            self.assertEqual(reg.resolve("main_chat")["resolved_model"], "legacy-chat:7b")
            self.assertEqual(reg.resolve("main_chat")["source"], "legacy_fallback")
            self.assertEqual(reg.resolve("fast_classifier")["resolved_model"], "legacy-chat:7b")
            self.assertEqual(reg.resolve("reasoning")["resolved_model"], "deepseek-r1:8b")
            self.assertEqual(reg.resolve("vision")["resolved_model"], "qwen2.5vl:7b")
            self.assertEqual(reg.resolve("embedding")["resolved_model"], "qwen3-embedding:0.6b")

    def test_role_env_vars_not_overridden_by_legacy_and_db_overrides_env(self):
        env_patch = {
            "OLLAMA_MODEL": "legacy-old:3b",
            "OLLAMA_CHAT_MODEL": "env-chat:7b",
            "OLLAMA_REASONING_MODEL": "env-reason:8b",
            "OLLAMA_FAST_MODEL": "env-fast:4b",
            "OLLAMA_VISION_MODEL": "env-vision:7b",
            "OLLAMA_EMBED_MODEL": "env-embed:0.6b",
        }
        with patch.dict(os.environ, env_patch, clear=False):
            apply_persisted_settings({})
            reg = ModelRegistry()
            self.assertEqual(reg.resolve("main_chat")["resolved_model"], "env-chat:7b")
            self.assertEqual(reg.resolve("main_chat")["source"], "env")
            self.assertEqual(reg.resolve("fast_classifier")["resolved_model"], "env-fast:4b")

            # DB overrides env, while empty DB setting falls back cleanly to env
            apply_persisted_settings({
                "ollama_chat_model": "db-chat:14b",
                "ollama_fast_model": "",
            })
            self.assertEqual(reg.resolve("main_chat")["resolved_model"], "db-chat:14b")
            self.assertEqual(reg.resolve("main_chat")["source"], "db")
            self.assertEqual(reg.resolve("fast_classifier")["resolved_model"], "env-fast:4b")
            self.assertEqual(reg.resolve("fast_classifier")["source"], "env")

            # Explicit per-call override wins
            call_res = reg.resolve("main_chat", model_override="call-chat:32b")
            self.assertEqual(call_res["resolved_model"], "call-chat:32b")
            self.assertEqual(call_res["source"], "call_override")

    def test_incompatible_legacy_fallback_is_rejected(self):
        mock_client = MagicMock()
        mock_client.list.return_value = {"models": [{"model": "embed-only:latest"}]}
        mock_client.show.return_value = {"capabilities": ["embedding"]}
        with patch.dict(os.environ, {"OLLAMA_MODEL": "embed-only:latest", "OLLAMA_CHAT_MODEL": ""}, clear=False):
            apply_persisted_settings({})
            adapter = ModelAdapter()
            adapter._cached_client = mock_client
            adapter._cached_client_key = (adapter.host, adapter.timeout_seconds)
            val = adapter.validate_model_for_role("main_chat")
            self.assertFalse(val["ok"])
            self.assertEqual(val["error_type"], "model_incompatible")


class TestConcurrencyAndUsageLogging(unittest.TestCase):
    def test_cancellation_releases_lock_and_records_cancelled_usage(self):
        mock_client = MagicMock()
        mock_client.list.return_value = {"models": [{"model": "qwen2.5:7b"}]}
        tracker = ModelUsageTracker()
        adapter = ModelAdapter(usage_tracker=tracker, db_path=":memory:")
        adapter._cached_client = mock_client
        adapter._cached_client_key = (adapter.host, adapter.timeout_seconds)

        cancel_ev = threading.Event()
        cancel_ev.set()
        res = adapter.chat_completion(
            [{"role": "user", "content": "hi"}],
            role="main_chat",
            agent_name="test_agent",
            task_type="cancel_test",
            cancel_event=cancel_ev,
        )
        self.assertFalse(res["ok"])
        self.assertEqual(res["error_type"], "cancelled")
        snap = _GLOBAL_AI_MONITOR.snapshot()
        self.assertEqual(snap["active_count"], 0)
        self.assertFalse(snap["busy"])
        summary = tracker.get_summary(db_path=":memory:")
        self.assertEqual(summary["failure_count"], 1)
        self.assertEqual(summary["recent_errors"][0]["error_category"], "cancelled")

    def test_failed_fallback_and_logging_failure_resilience(self):
        mock_client = MagicMock()
        mock_client.list.return_value = {
            "models": [{"model": "qwen2.5:7b"}]
        }
        mock_client.show.return_value = {"capabilities": ["completion"]}
        mock_client.chat.side_effect = RuntimeError("inference crashed")

        tracker = ModelUsageTracker()
        adapter = ModelAdapter(
            reasoning_model="deepseek-r1:8b",
            fallback_models={"reasoning": "qwen2.5:7b"},
            max_retries=1,
            usage_tracker=tracker,
            db_path=":memory:",
        )
        adapter._cached_client = mock_client
        adapter._cached_client_key = (adapter.host, adapter.timeout_seconds)

        res = adapter.chat_completion(
            [{"role": "user", "content": "Analyze"}],
            role="reasoning",
            agent_name="agent_financial_insights",
        )
        self.assertFalse(res["ok"])
        self.assertTrue(res["fallback_used"])
        self.assertEqual(res["model"], "qwen2.5:7b")
        self.assertEqual(res["configured_model"], "deepseek-r1:8b")

        obs = tracker.get_summary(db_path=":memory:")
        self.assertEqual(obs["success_count"], 0)
        self.assertEqual(obs["failure_count"], 1)

        # Logging failure must never break a successful inference
        broken_tracker = MagicMock()
        broken_tracker.record.side_effect = RuntimeError("telemetry db failure")
        mock_client.chat.side_effect = None
        mock_client.chat.return_value = _make_chat_resp("All good")
        adapter_ok = ModelAdapter(
            chat_model="qwen2.5:7b",
            usage_tracker=broken_tracker,
            db_path=":memory:",
        )
        adapter_ok._cached_client = mock_client
        adapter_ok._cached_client_key = (adapter_ok.host, adapter_ok.timeout_seconds)
        res_ok = adapter_ok.chat_completion([{"role": "user", "content": "hi"}], role="main_chat")
        self.assertTrue(res_ok["ok"])
        self.assertEqual(res_ok["content"], "All good")

    def test_parallel_unload_guard_does_not_unload_during_active_peer_request(self):
        mock_client = MagicMock()
        mock_client.list.return_value = {
            "models": [{"model": "qwen2.5:7b"}, {"model": "deepseek-r1:8b"}]
        }
        mock_client.show.return_value = {"capabilities": ["completion"]}
        mock_client.chat.side_effect = lambda **kw: (time.sleep(0.05), _make_chat_resp("ok"))[1]

        adapter = ModelAdapter(usage_tracker=ModelUsageTracker(), db_path=":memory:")
        adapter._cached_client = mock_client
        adapter._cached_client_key = (adapter.host, adapter.timeout_seconds)
        _GLOBAL_AI_MONITOR.mark_loaded_model("qwen2.5:7b")

        with patch.object(settings, "OLLAMA_NUM_PARALLEL", 2), \
             patch.object(settings, "OLLAMA_MAX_LOADED_MODELS", 1):
            t1 = threading.Thread(target=lambda: adapter.chat_completion([{"role": "user", "content": "1"}], role="main_chat"))
            t2 = threading.Thread(target=lambda: adapter.chat_completion([{"role": "user", "content": "2"}], role="reasoning"))
            t1.start()
            time.sleep(0.01)
            t2.start()
            t1.join()
            t2.join()

        # Because active_count > 1 when the 2nd request entered, unload was safely skipped
        mock_client.generate.assert_not_called()
        _GLOBAL_AI_MONITOR.clear_loaded_model()


if __name__ == "__main__":
    unittest.main()
