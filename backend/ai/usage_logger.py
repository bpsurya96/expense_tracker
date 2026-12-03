"""
Central Model Usage Observability Logger
Records every Ollama model invocation in `ai_model_usage_logs` (SQLite) without
persisting raw sensitive prompts or full financial records.
"""

from __future__ import annotations

import logging
import sqlite3
import threading
from collections import deque
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional

from backend.core.config import settings

logger = logging.getLogger(__name__)


@dataclass
class ModelUsageEvent:
    request_id: str
    agent_name: str
    model_role: str
    actual_model_name: str
    configured_model_name: Optional[str]
    task_type: str
    requested_at: str
    completed_at: str
    duration_ms: int
    success: bool
    error_category: Optional[str] = None
    error_message: Optional[str] = None
    retry_count: int = 0
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    fallback_used: bool = False


class ModelUsageTracker:
    """Thread-safe recorder and aggregator for AI model invocation telemetry."""

    def __init__(self, max_memory_events: int = 200) -> None:
        self._lock = threading.Lock()
        self._db_lock = threading.Lock()
        self._recent_memory: Deque[Dict[str, Any]] = deque(maxlen=max_memory_events)

    def record(self, event: ModelUsageEvent, db_path: Optional[str] = None) -> None:
        row_dict = asdict(event)
        with self._lock:
            self._recent_memory.appendleft(row_dict)

        target_db = (db_path or getattr(settings, "DB_PATH", "") or "").strip()
        if not target_db or target_db == ":memory:" or not Path(target_db).exists():
            return

        try:
            with self._db_lock:
                conn = sqlite3.connect(target_db, timeout=5.0)
                try:
                    cur = conn.cursor()
                    cur.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name='ai_model_usage_logs';"
                    )
                    if not cur.fetchone():
                        return
                    cur.execute(
                        """
                        INSERT INTO ai_model_usage_logs (
                            request_id, agent_name, model_role, actual_model_name,
                            configured_model_name, task_type, requested_at, completed_at,
                            duration_ms, success, error_category, error_message,
                            retry_count, input_tokens, output_tokens, fallback_used
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            event.request_id,
                            event.agent_name,
                            event.model_role,
                            event.actual_model_name,
                            event.configured_model_name,
                            event.task_type,
                            event.requested_at,
                            event.completed_at,
                            int(event.duration_ms),
                            1 if event.success else 0,
                            event.error_category,
                            (str(event.error_message)[:300] if event.error_message else None),
                            int(event.retry_count),
                            event.input_tokens,
                            event.output_tokens,
                            1 if event.fallback_used else 0,
                        ),
                    )
                    conn.commit()
                finally:
                    conn.close()
        except Exception as exc:
            logger.debug("Model usage log persistence skipped: %s", exc)

    def get_summary(
        self,
        db_path: Optional[str] = None,
        recent_limit: int = 20,
    ) -> Dict[str, Any]:
        target_db = (db_path or getattr(settings, "DB_PATH", "") or "").strip()
        if target_db and target_db != ":memory:" and Path(target_db).exists():
            try:
                conn = sqlite3.connect(target_db, timeout=5.0)
                conn.row_factory = sqlite3.Row
                try:
                    cur = conn.cursor()
                    cur.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name='ai_model_usage_logs';"
                    )
                    if cur.fetchone():
                        return self._aggregate_from_sqlite(cur, recent_limit)
                finally:
                    conn.close()
            except Exception as exc:
                logger.debug("Model usage summary DB read failed: %s", exc)

        with self._lock:
            items = list(self._recent_memory)
        return self._aggregate_from_list(items, recent_limit)

    def _aggregate_from_sqlite(self, cur: sqlite3.Cursor, recent_limit: int) -> Dict[str, Any]:
        cur.execute(
            """
            SELECT
                COUNT(*) AS total_calls,
                COALESCE(SUM(CASE WHEN success = 1 THEN 1 ELSE 0 END), 0) AS success_count,
                COALESCE(SUM(CASE WHEN success = 0 THEN 1 ELSE 0 END), 0) AS failure_count,
                COALESCE(AVG(duration_ms), 0) AS avg_duration_ms,
                COALESCE(SUM(CASE WHEN fallback_used = 1 THEN 1 ELSE 0 END), 0) AS fallback_count
            FROM ai_model_usage_logs
            """
        )
        totals = dict(cur.fetchone())

        cur.execute(
            """
            SELECT
                actual_model_name AS model,
                COUNT(*) AS calls,
                SUM(CASE WHEN success = 1 THEN 1 ELSE 0 END) AS success_count,
                SUM(CASE WHEN success = 0 THEN 1 ELSE 0 END) AS failure_count,
                ROUND(AVG(duration_ms), 1) AS avg_duration_ms,
                COALESCE(SUM(input_tokens), 0) AS input_tokens,
                COALESCE(SUM(output_tokens), 0) AS output_tokens
            FROM ai_model_usage_logs
            GROUP BY actual_model_name
            ORDER BY calls DESC
            """
        )
        calls_by_model = [dict(r) for r in cur.fetchall()]

        cur.execute(
            """
            SELECT
                model_role AS role,
                COUNT(*) AS calls,
                SUM(CASE WHEN success = 1 THEN 1 ELSE 0 END) AS success_count,
                SUM(CASE WHEN success = 0 THEN 1 ELSE 0 END) AS failure_count,
                ROUND(AVG(duration_ms), 1) AS avg_duration_ms
            FROM ai_model_usage_logs
            GROUP BY model_role
            ORDER BY calls DESC
            """
        )
        calls_by_role = [dict(r) for r in cur.fetchall()]

        cur.execute(
            """
            SELECT
                agent_name,
                COUNT(*) AS calls,
                SUM(CASE WHEN success = 1 THEN 1 ELSE 0 END) AS success_count,
                SUM(CASE WHEN success = 0 THEN 1 ELSE 0 END) AS failure_count,
                ROUND(AVG(duration_ms), 1) AS avg_duration_ms
            FROM ai_model_usage_logs
            GROUP BY agent_name
            ORDER BY calls DESC
            """
        )
        calls_by_agent = [dict(r) for r in cur.fetchall()]

        cur.execute(
            """
            SELECT
                request_id, agent_name, model_role, actual_model_name,
                task_type, error_category, error_message, duration_ms,
                retry_count, completed_at
            FROM ai_model_usage_logs
            WHERE success = 0
            ORDER BY id DESC
            LIMIT ?
            """,
            (recent_limit,),
        )
        recent_errors = [dict(r) for r in cur.fetchall()]

        cur.execute(
            """
            SELECT
                request_id, agent_name, model_role, actual_model_name,
                configured_model_name, task_type, requested_at, completed_at,
                duration_ms, success, error_category, retry_count,
                input_tokens, output_tokens, fallback_used
            FROM ai_model_usage_logs
            ORDER BY id DESC
            LIMIT ?
            """,
            (recent_limit,),
        )
        recent_calls = [
            {**dict(r), "success": bool(r["success"]), "fallback_used": bool(r["fallback_used"])}
            for r in cur.fetchall()
        ]

        return {
            "total_calls": int(totals["total_calls"] or 0),
            "success_count": int(totals["success_count"] or 0),
            "failure_count": int(totals["failure_count"] or 0),
            "avg_duration_ms": round(float(totals["avg_duration_ms"] or 0.0), 1),
            "fallback_count": int(totals["fallback_count"] or 0),
            "calls_by_model": calls_by_model,
            "calls_by_role": calls_by_role,
            "calls_by_agent": calls_by_agent,
            "recent_errors": recent_errors,
            "recent_calls": recent_calls,
        }

    def _aggregate_from_list(self, items: List[Dict[str, Any]], recent_limit: int) -> Dict[str, Any]:
        total_calls = len(items)
        success_count = sum(1 for i in items if i.get("success"))
        failure_count = total_calls - success_count
        avg_duration = round(sum(i.get("duration_ms", 0) for i in items) / total_calls, 1) if total_calls else 0.0
        fallback_count = sum(1 for i in items if i.get("fallback_used"))

        by_model: Dict[str, Dict[str, Any]] = {}
        by_role: Dict[str, Dict[str, Any]] = {}
        by_agent: Dict[str, Dict[str, Any]] = {}
        for i in items:
            m = i.get("actual_model_name") or "unknown"
            r = i.get("model_role") or "unknown"
            a = i.get("agent_name") or "unknown"
            ok = bool(i.get("success"))
            dur = int(i.get("duration_ms") or 0)
            for bucket_map, key in ((by_model, m), (by_role, r), (by_agent, a)):
                b = bucket_map.setdefault(
                    key,
                    {"calls": 0, "success_count": 0, "failure_count": 0, "_dur": 0},
                )
                b["calls"] += 1
                b["success_count"] += 1 if ok else 0
                b["failure_count"] += 0 if ok else 1
                b["_dur"] += dur

        def _fmt(bucket_map: Dict[str, Dict[str, Any]], key_name: str) -> List[Dict[str, Any]]:
            out = []
            for k, v in bucket_map.items():
                out.append({
                    key_name: k,
                    "calls": v["calls"],
                    "success_count": v["success_count"],
                    "failure_count": v["failure_count"],
                    "avg_duration_ms": round(v["_dur"] / v["calls"], 1) if v["calls"] else 0.0,
                })
            out.sort(key=lambda x: -x["calls"])
            return out

        recent_errors = [i for i in items if not i.get("success")][:recent_limit]
        return {
            "total_calls": total_calls,
            "success_count": success_count,
            "failure_count": failure_count,
            "avg_duration_ms": avg_duration,
            "fallback_count": fallback_count,
            "calls_by_model": _fmt(by_model, "model"),
            "calls_by_role": _fmt(by_role, "role"),
            "calls_by_agent": _fmt(by_agent, "agent_name"),
            "recent_errors": recent_errors,
            "recent_calls": items[:recent_limit],
        }


shared_usage_tracker = ModelUsageTracker()
