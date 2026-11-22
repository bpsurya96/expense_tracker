"""
AI Extraction Repository
Maintains complete, immutable history of all model and rule-based extraction attempts.
"""

import json
import sqlite3
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any

class ExtractionRepository:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def log_extraction(
        self,
        txn_id: str,
        model_name: str,
        execution_status: str,
        raw_response: Optional[str] = None,
        structured_output: Optional[Any] = None,
        model_version: Optional[str] = None,
        extraction_version: str = "v1",
        prompt_version: str = "v1",
        input_reference: Optional[str] = None,
        input_payload: Optional[str] = None,
        confidence_score: Optional[float] = None,
        error_message: Optional[str] = None,
        execution_time_ms: Optional[int] = None,
        token_usage: Optional[str] = None,
        created_at: Optional[str] = None
    ) -> int:
        cur = self.conn.cursor()
        now_iso = created_at or datetime.now(timezone.utc).isoformat()
        
        # Serialize structured output if dict/object
        struct_str = None
        if structured_output is not None:
            if isinstance(structured_output, str):
                struct_str = structured_output
            else:
                try:
                    struct_str = json.dumps(structured_output, default=str)
                except Exception:
                    struct_str = str(structured_output)

        cur.execute("""
            INSERT INTO ai_extraction_logs (
                txn_id, model_name, model_version, extraction_version, prompt_version,
                input_reference, input_payload, raw_response, structured_output,
                confidence_score, execution_status, error_message, execution_time_ms,
                token_usage, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            txn_id, model_name, model_version, extraction_version, prompt_version,
            input_reference, input_payload, raw_response, struct_str,
            confidence_score, execution_status, error_message, execution_time_ms,
            token_usage, now_iso
        ))
        self.conn.commit()
        return cur.lastrowid

    def get_by_txn_id(self, txn_id: str) -> List[Dict[str, Any]]:
        cur = self.conn.cursor()
        cur.execute("SELECT * FROM ai_extraction_logs WHERE txn_id = ? ORDER BY id DESC", (txn_id,))
        return [dict(r) for r in cur.fetchall()]

    def get_recent_logs(
        self,
        limit: int = 100,
        model_name: Optional[str] = None,
        execution_status: Optional[str] = None,
        txn_id: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        query = "SELECT * FROM ai_extraction_logs WHERE 1=1"
        params: List[Any] = []
        if model_name:
            query += " AND model_name = ?"
            params.append(model_name)
        if execution_status:
            query += " AND execution_status = ?"
            params.append(execution_status)
        if txn_id:
            query += " AND txn_id LIKE ?"
            params.append(f"%{txn_id}%")

        query += " ORDER BY id DESC LIMIT ?"
        params.append(limit)

        cur = self.conn.cursor()
        cur.execute(query, params)
        return [dict(r) for r in cur.fetchall()]

    def get_metrics(self) -> Dict[str, Any]:
        cur = self.conn.cursor()
        cur.execute("SELECT COUNT(*) as total FROM ai_extraction_logs")
        total = cur.fetchone()["total"]

        cur.execute("SELECT COUNT(*) as success FROM ai_extraction_logs WHERE execution_status = 'SUCCESS'")
        success = cur.fetchone()["success"]

        cur.execute("SELECT AVG(execution_time_ms) as avg_time FROM ai_extraction_logs WHERE execution_status = 'SUCCESS'")
        avg_time = cur.fetchone()["avg_time"] or 0

        cur.execute("SELECT model_name, COUNT(*) as cnt FROM ai_extraction_logs GROUP BY model_name")
        model_counts = {r["model_name"]: r["cnt"] for r in cur.fetchall()}

        return {
            "total_attempts": total,
            "successful_attempts": success,
            "failed_attempts": total - success,
            "success_rate": round((success / total * 100), 1) if total > 0 else 100.0,
            "avg_execution_time_ms": round(avg_time, 1),
            "model_counts": model_counts
        }
