"""
Comprehensive Unit & Optional Integration Tests for the 5-Role AI Model Architecture:
1. Five-role model resolution (MAIN_CHAT, REASONING, FAST_CLASSIFIER, VISION, EMBEDDING)
2. Environment configuration & documented DB > env > default > legacy precedence
3. Missing model handling, Ollama connection failure, and explicit safe fallbacks
4. Embedding, Vision, Fast Classifier, Reasoning (with <think> stripping), and Main Chat routing
5. Concurrent request gating, sequential queue, and safe model unloading (keep_alive=0)
6. Consolidated SQL safety (including CTE WITH support) & actual model recorded in ai_query_logs
7. Agent-to-model routing across all 6 agents + observability logging & Settings API
8. Structured output validation & bounded retries
9. Optional live Ollama integration test (RUN_OLLAMA_INTEGRATION=1)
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

from backend.core.config import settings, apply_persisted_settings, sync_settings_from_db
from backend.core.database import Base, get_db
from backend.ai.model_adapter import ModelAdapter, strip_reasoning_tokens
from backend.ai.model_registry import ModelRole
from backend.ai.ollama_health import OllamaHealthService
from backend.ai.supervisor import AgentSupervisor
from backend.ai.tools.readonly_sql_tool import ReadOnlySQLTool
from backend.ai.usage_logger import ModelUsageTracker
from backend.main import app
from database.connection import get_db_connection, init_db
from database.repositories.transaction_repository import TransactionRepository
from services.ai_query_service import AIQueryService, classify_query_model_role


class _SampleStructured(BaseModel):
    label: str
    amount: float = 0.0


def _make_chat_response(content: str, in_tok: int = 12, out_tok: int = 8):
    msg = MagicMock()
    msg.content = content
    resp = MagicMock()
    resp.message = msg
    resp.prompt_eval_count = in_tok
    resp.eval_count = out_tok
    return resp


class TestRoleBasedAIArchitecture(unittest.TestCase):
    def test_01_five_role_resolution_and_defaults(self):
        with patch.object(settings, "OLLAMA_CHAT_MODEL", "qwen2.5:7b"), \
             patch.object(settings, "OLLAMA_REASONING_MODEL", "deepseek-r1:8b"), \
             patch.object(settings, "OLLAMA_FAST_MODEL", "qwen3.5:4b"), \
             patch.object(settings, "OLLAMA_VISION_MODEL", "qwen2.5vl:7b"), \
             patch.object(settings, "OLLAMA_EMBED_MODEL", "qwen3-embedding:0.6b"):
            adapter = ModelAdapter()
            self.assertEqual(adapter.resolve_model(ModelRole.MAIN_CHAT), "qwen2.5:7b")
            self.assertEqual(adapter.resolve_model("chat"), "qwen2.5:7b")
            self.assertEqual(adapter.resolve_model(ModelRole.REASONING), "deepseek-r1:8b")
            self.assertEqual(adapter.resolve_model("reasoning"), "deepseek-r1:8b")
            self.assertEqual(adapter.resolve_model(ModelRole.FAST_CLASSIFIER), "qwen3.5:4b")
            self.assertEqual(adapter.resolve_model("fast_classifier"), "qwen3.5:4b")
            self.assertEqual(adapter.resolve_model(ModelRole.VISION), "qwen2.5vl:7b")
            self.assertEqual(adapter.resolve_model("vision"), "qwen2.5vl:7b")
            self.assertEqual(adapter.resolve_model(ModelRole.EMBEDDING), "qwen3-embedding:0.6b")
            self.assertEqual(adapter.resolve_model("embed"), "qwen3-embedding:0.6b")

    def test_02_db_precedence_and_legacy_fallback_guards(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "settings_prec.db")
            init_db(db_path)
            conn = sqlite3.connect(db_path)
            conn.execute(
                "INSERT INTO app_settings (key, value, updated_at) VALUES (?, ?, ?)",
                ("ollama_reasoning_model", "custom-reason:14b", "2026-12-01T00:00:00Z"),
            )
            conn.execute(
                "INSERT INTO app_settings (key, value, updated_at) VALUES (?, ?, ?)",
                ("ollama_chat_model", "custom-chat:7b", "2026-12-01T00:00:00Z"),
            )
            conn.commit()
            conn.close()

            try:
                sync_settings_from_db(db_path)
                adapter = ModelAdapter()
                self.assertEqual(adapter.resolve_model("reasoning"), "custom-reason:14b")
                self.assertEqual(adapter.resolve_model("main_chat"), "custom-chat:7b")
                self.assertEqual(adapter.resolve_model_details("reasoning")["source"], "db")
            finally:
                apply_persisted_settings({})

        # Legacy OLLAMA_MODEL fallback never hijacks reasoning or embedding
        with patch.object(settings, "OLLAMA_MODEL", "legacy-only:4b"), \
             patch.object(settings, "OLLAMA_CHAT_MODEL", ""), \
             patch.object(settings, "OLLAMA_REASONING_MODEL", ""), \
             patch.object(settings, "OLLAMA_EMBED_MODEL", ""):
            adapter = ModelAdapter()
            self.assertEqual(adapter.resolve_model("main_chat"), "legacy-only:4b")
            self.assertEqual(adapter.resolve_model("reasoning"), "deepseek-r1:8b")
            self.assertEqual(adapter.resolve_model("embedding"), "qwen3-embedding:0.6b")

    def test_03_missing_model_connection_failure_and_explicit_fallback(self):
        mock_client = MagicMock()
        mock_client.list.return_value = {
            "models": [{"model": "qwen2.5:7b"}, {"model": "qwen3.5:4b"}]
        }
        tracker = ModelUsageTracker()
        adapter = ModelAdapter(
            reasoning_model="deepseek-r1:8b",
            fallback_models={"reasoning": "qwen2.5:7b"},
            usage_tracker=tracker,
        )
        adapter._cached_client = mock_client
        adapter._cached_client_key = (adapter.host, adapter.timeout_seconds)

        # Missing reasoning model with explicit safe fallback -> uses qwen2.5:7b and marks fallback_used=True
        mock_client.chat.return_value = _make_chat_response("Analysis complete")
        res = adapter.chat_completion(
            [{"role": "user", "content": "Compare months"}],
            role="reasoning",
            agent_name="agent_financial_insights",
            task_type="complex_sql_generation",
        )
        self.assertTrue(res["ok"])
        self.assertTrue(res["fallback_used"])
        self.assertEqual(res["model"], "qwen2.5:7b")
        self.assertEqual(res["configured_model"], "deepseek-r1:8b")

        # Unsafe fallback: reasoning must NEVER fall back to fast_classifier (qwen3.5:4b)
        with patch.object(settings, "OLLAMA_FAST_MODEL", "qwen3.5:4b"):
            unsafe_adapter = ModelAdapter(
                reasoning_model="deepseek-r1:8b",
                fallback_models={"reasoning": "qwen3.5:4b"},
                usage_tracker=tracker,
            )
            unsafe_adapter._cached_client = mock_client
            unsafe_adapter._cached_client_key = (unsafe_adapter.host, unsafe_adapter.timeout_seconds)
            res_missing = unsafe_adapter.chat_completion(
                [{"role": "user", "content": "Compare months"}],
                role="reasoning",
            )
            self.assertFalse(res_missing["ok"])
            self.assertEqual(res_missing["error_type"], "model_not_installed")
            self.assertIn("ollama pull deepseek-r1:8b", res_missing["install_command"])

        # Embedding must NEVER fall back to chat model
        res_embed_missing = adapter.embed(["Milk 1L"])
        self.assertFalse(res_embed_missing["ok"])
        self.assertEqual(res_embed_missing["error_type"], "model_not_installed")
        mock_client.chat.assert_called_once()  # Only the earlier reasoning fallback call used chat

        # Connection failure
        mock_client.list.side_effect = ConnectionError("Connection refused")
        mock_client.chat.side_effect = ConnectionError("Connection refused")
        adapter.invalidate_model_cache()
        res_conn = adapter.chat_completion([{"role": "user", "content": "hi"}], role="main_chat")
        self.assertFalse(res_conn["ok"])
        self.assertEqual(res_conn["error_type"], "ollama_unavailable")

    def test_04_thinking_token_stripping_and_structured_retry(self):
        cleaned, had_think = strip_reasoning_tokens("<think>internal step 1\nstep 2</think>\nFinal clean answer: ₹450")
        self.assertTrue(had_think)
        self.assertEqual(cleaned, "Final clean answer: ₹450")

        mock_client = MagicMock()
        mock_client.list.return_value = {"models": [{"model": "deepseek-r1:8b"}, {"model": "qwen3.5:4b"}]}
        mock_client.chat.side_effect = [
            _make_chat_response("<think>Wait let me think</think>\nClean summary only."),
            _make_chat_response("NOT VALID JSON"),
            _make_chat_response('{"label": "Groceries", "amount": 120.5}'),
        ]
        adapter = ModelAdapter(max_retries=2, usage_tracker=ModelUsageTracker())
        adapter._cached_client = mock_client
        adapter._cached_client_key = (adapter.host, adapter.timeout_seconds)

        r_chat = adapter.chat_completion([{"role": "user", "content": "Analyze"}], role="reasoning")
        self.assertTrue(r_chat["ok"])
        self.assertEqual(r_chat["content"], "Clean summary only.")
        self.assertTrue(r_chat["thinking_stripped"])

        # Malformed structured output triggers bounded retry and succeeds on 2nd attempt
        r_struct = adapter.chat_structured(
            [{"role": "user", "content": "Categorize"}],
            _SampleStructured,
            role="fast_classifier",
        )
        self.assertTrue(r_struct["ok"])
        self.assertEqual(r_struct["structured"].label, "Groceries")
        self.assertEqual(r_struct["retry_count"], 1)

        # Bounded failure when all retries return invalid JSON
        mock_client.chat.side_effect = [_make_chat_response("bad"), _make_chat_response("still bad")]
        adapter_fail = ModelAdapter(max_retries=1, usage_tracker=ModelUsageTracker())
        adapter_fail._cached_client = mock_client
        adapter_fail._cached_client_key = (adapter_fail.host, adapter_fail.timeout_seconds)
        r_bad = adapter_fail.chat_structured([{"role": "user", "content": "x"}], _SampleStructured, role="fast_classifier")
        self.assertFalse(r_bad["ok"])
        self.assertEqual(r_bad["error_type"], "malformed_output")

    def test_05_concurrency_queue_and_safe_model_unloading(self):
        mock_client = MagicMock()
        mock_client.list.return_value = {
            "models": [{"model": "qwen2.5:7b"}, {"model": "deepseek-r1:8b"}]
        }
        overlap_tracker = {"active": 0, "max_active": 0}
        t_lock = threading.Lock()

        def slow_chat(**kwargs):
            with t_lock:
                overlap_tracker["active"] += 1
                overlap_tracker["max_active"] = max(overlap_tracker["max_active"], overlap_tracker["active"])
            time.sleep(0.08)
            with t_lock:
                overlap_tracker["active"] -= 1
            return _make_chat_response("ok")

        mock_client.chat.side_effect = slow_chat

        adapter = ModelAdapter(usage_tracker=ModelUsageTracker())
        adapter._cached_client = mock_client
        adapter._cached_client_key = (adapter.host, adapter.timeout_seconds)

        with patch.object(settings, "OLLAMA_NUM_PARALLEL", 1), \
             patch.object(settings, "OLLAMA_MAX_LOADED_MODELS", 1):
            results = []

            def worker(role_name: str):
                results.append(adapter.chat_completion([{"role": "user", "content": "hi"}], role=role_name))

            t1 = threading.Thread(target=worker, args=("main_chat",))
            t2 = threading.Thread(target=worker, args=("reasoning",))
            t1.start()
            t2.start()
            t1.join()
            t2.join()

        self.assertEqual(len(results), 2)
        self.assertTrue(all(r["ok"] for r in results))
        self.assertEqual(overlap_tracker["max_active"], 1)
        # Switching between qwen2.5:7b and deepseek-r1:8b triggered safe keep_alive=0 unload
        self.assertGreaterEqual(mock_client.generate.call_count, 1)
        self.assertEqual(mock_client.generate.call_args.kwargs.get("keep_alive"), 0)

    def test_06_agent_routing_and_actual_model_logged_in_query_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "agents_test.db")
            init_db(db_path)
            conn = get_db_connection(db_path)
            TransactionRepository(conn).upsert({
                "txn_id": "tx_r1",
                "transaction_date": "2026-11-15",
                "sms_amount": 500.0,
                "final_amount": 500.0,
                "merchant": "BigBasket",
                "category": "Groceries",
                "status": "APPROVED",
                "is_spend": 1,
                "month_key": "2026-11",
            })
            conn.close()

            mock_client = MagicMock()
            mock_client.list.return_value = {
                "models": [
                    {"model": "qwen2.5:7b"},
                    {"model": "deepseek-r1:8b"},
                    {"model": "qwen3.5:4b"},
                    {"model": "qwen2.5vl:7b"},
                    {"model": "qwen3-embedding:0.6b"},
                ]
            }
            tracker = ModelUsageTracker()
            adapter = ModelAdapter(
                chat_model="qwen2.5:7b",
                reasoning_model="deepseek-r1:8b",
                fast_model="qwen3.5:4b",
                vision_model="qwen2.5vl:7b",
                embed_model="qwen3-embedding:0.6b",
                usage_tracker=tracker,
                db_path=db_path,
            )
            adapter._cached_client = mock_client
            adapter._cached_client_key = (adapter.host, adapter.timeout_seconds)

            sup = AgentSupervisor(model_adapter=adapter)

            # 1. Categorisation Agent -> fast_classifier (qwen3.5:4b)
            mock_client.chat.return_value = _make_chat_response(
                '{"merchant": "Local Bakery", "category": "Food", "is_spend": true, "summary": "Snacks", "confidence": 0.9}'
            )
            res_cat = sup.categorize_sms("Debited Rs 150 at Local Bakery", amount=150.0)
            self.assertTrue(res_cat["ok"])
            self.assertEqual(res_cat["model_used"], "qwen3.5:4b")

            # 2. Receipt Processing Agent (image) -> vision (qwen2.5vl:7b)
            img_path = os.path.join(tmp, "bill.jpg")
            Path(img_path).write_bytes(b"fake-jpeg-data")
            mock_client.chat.return_value = _make_chat_response(
                '{"merchant": "BigBasket", "bill_total": 500.0, "category": "Groceries", "items": [], "confidence": 0.95}'
            )
            res_rcpt = sup.process_receipt(image_path=img_path)
            self.assertTrue(res_rcpt["ok"])
            self.assertEqual(res_rcpt["model_used"], "qwen2.5vl:7b")

            # 3. Receipt Processing Agent (clean OCR text only) -> fast_classifier (qwen3.5:4b)
            res_rcpt_txt = sup.process_receipt(
                raw_text_hint="BigBasket\nGrand Total: 500.00\nMilk 1L 60.00\nEggs 6pcs 50.00\nBread 40.00\nRice 350.00",
                ocr_result={"ok": True, "avg_confidence": 0.95},
            )
            self.assertTrue(res_rcpt_txt["ok"])
            self.assertEqual(res_rcpt_txt["model_used"], "qwen3.5:4b")

            # 4. Financial Insights Agent -> main_chat for simple SQL, reasoning for complex SQL
            self.assertEqual(classify_query_model_role("List my transactions over 400"), "main_chat")
            self.assertEqual(classify_query_model_role("Compare my grocery spending across multiple months and find anomalies"), "reasoning")

            mock_client.chat.return_value = _make_chat_response(
                "SELECT merchant, final_amount FROM transactions WHERE status = 'APPROVED' LIMIT 10"
            )
            svc = AIQueryService(db_path=db_path, model_adapter=adapter)
            try:
                q_simple = svc.execute_natural_language_query("List my transactions over 400")
                self.assertTrue(q_simple["ok"])
                self.assertEqual(q_simple["model_used"], "qwen2.5:7b")

                # Complex query routes to deepseek-r1:8b (with CTE WITH allowed!)
                mock_client.chat.side_effect = [
                    _make_chat_response(
                        "<think>planning CTE</think>WITH monthly AS (SELECT month_key, SUM(final_amount) AS tot FROM transactions WHERE status = 'APPROVED' GROUP BY month_key) SELECT * FROM monthly"
                    ),
                    _make_chat_response("<think>analyzing</think>Verified spend in 2026-11 is ₹500.00."),
                ]
                q_complex = svc.execute_natural_language_query(
                    "Compare my spending across multiple months and highlight unusual spikes"
                )
                self.assertTrue(q_complex["ok"])
                self.assertEqual(q_complex["model_used"], "deepseek-r1:8b")
                self.assertEqual(q_complex["feedback"]["message"], "Verified spend in 2026-11 is ₹500.00.")

                # Verify ai_query_logs stored the actual model used (NOT hardcoded OLLAMA_MODEL)
                logs = svc.query_repo.get_recent_queries(limit=5)
                logged_models = [l["model_name"] for l in logs]
                self.assertIn("deepseek-r1:8b", logged_models)
                self.assertIn("qwen2.5:7b", logged_models)
            finally:
                svc.close()

            # 5. Observability tracker recorded every invocation
            obs = tracker.get_summary(db_path=db_path)
            self.assertGreaterEqual(obs["total_calls"], 5)
            models_seen = {m["model"] for m in obs["calls_by_model"]}
            self.assertTrue({"qwen3.5:4b", "qwen2.5vl:7b", "qwen2.5:7b", "deepseek-r1:8b"}.issubset(models_seen))

    def test_07_sql_safety_cte_and_settings_api_endpoints(self):
        sql_tool = ReadOnlySQLTool()
        ok_cte, safe_cte, err_cte = sql_tool.validate_sql(
            "WITH m AS (SELECT month_key, SUM(final_amount) AS s FROM transactions GROUP BY month_key) SELECT * FROM m"
        )
        self.assertTrue(ok_cte, err_cte)
        self.assertIn("LIMIT 100", safe_cte)

        ok_bad_cte, _, _ = sql_tool.validate_sql(
            "WITH m AS (SELECT * FROM app_settings) SELECT * FROM m"
        )
        self.assertFalse(ok_bad_cte)

        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "api_settings.db")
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
            try:
                client = TestClient(app)
                # Unsafe reasoning fallback rejected cleanly with 400
                bad_put = client.put(
                    "/api/v1/settings",
                    json={"ollama_fast_model": "qwen3.5:4b", "ollama_reasoning_fallback_model": "qwen3.5:4b"},
                )
                self.assertEqual(bad_put.status_code, 400)

                # Save all 5 roles
                good_put = client.put(
                    "/api/v1/settings",
                    json={
                        "ollama_chat_model": "qwen2.5:7b",
                        "ollama_reasoning_model": "deepseek-r1:8b",
                        "ollama_fast_model": "qwen3.5:4b",
                        "ollama_vision_model": "qwen2.5vl:7b",
                        "ollama_embed_model": "qwen3-embedding:0.6b",
                    },
                )
                self.assertEqual(good_put.status_code, 200)
                ai_cfg = good_put.json()["settings"]["ai_config"]
                self.assertEqual(ai_cfg["ollama_reasoning_model"], "deepseek-r1:8b")
                self.assertEqual(ai_cfg["ollama_fast_model"], "qwen3.5:4b")
                self.assertEqual(ai_cfg["role_resolutions"]["vision"]["resolved_model"], "qwen2.5vl:7b")

                # Observability endpoints respond cleanly
                obs_res = client.get("/api/v1/settings/ai-observability")
                self.assertEqual(obs_res.status_code, 200)
                self.assertIn("total_calls", obs_res.json())
                self.assertIn("calls_by_model", obs_res.json())

                usage_res = client.get("/api/v1/ai/usage")
                self.assertEqual(usage_res.status_code, 200)
                self.assertIn("roles", usage_res.json())
            finally:
                app.dependency_overrides.clear()
                engine.dispose()
                apply_persisted_settings({})


@unittest.skipUnless(
    os.getenv("RUN_OLLAMA_INTEGRATION") == "1",
    "Set RUN_OLLAMA_INTEGRATION=1 to run optional live local Ollama integration checks.",
)
class TestLiveOllamaIntegration(unittest.TestCase):
    def test_live_ollama_health_and_models_present(self):
        health = OllamaHealthService().check_health(timeout_seconds=5.0)
        self.assertTrue(health["connected"], health.get("error"))
        self.assertEqual(health["status"], "Ready", f"Missing models: {health.get('missing_install_commands')}")
        for role_key in ("main_chat", "reasoning", "fast_classifier", "vision", "embedding"):
            self.assertTrue(health["roles"][role_key]["installed"], f"Role {role_key} model not installed")


if __name__ == "__main__":
    unittest.main()
