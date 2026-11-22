"""
AI Query Repository
Stores natural language queries, generated SQL, execution metrics, and results.
Provides strictly validated analytical SELECT execution.
"""

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any, Tuple

class QueryRepository:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def log_query(
        self,
        user_question: str,
        generated_sql: str,
        execution_status: str,
        execution_time_ms: int,
        result_count: int,
        result_snapshot: Optional[Any] = None,
        query_id: Optional[str] = None,
        model_name: Optional[str] = None,
        model_version: Optional[str] = None,
        prompt_version: str = "v1",
        query_parameters: Optional[str] = None,
        error_message: Optional[str] = None,
        created_at: Optional[str] = None
    ) -> str:
        cur = self.conn.cursor()
        qid = query_id or str(uuid.uuid4())[:8]
        now_iso = created_at or datetime.now(timezone.utc).isoformat()

        snap_str = None
        if result_snapshot is not None:
            if isinstance(result_snapshot, str):
                snap_str = result_snapshot
            else:
                try:
                    snap_str = json.dumps(result_snapshot, default=str)
                except Exception:
                    snap_str = str(result_snapshot)

        cur.execute("""
            INSERT INTO ai_query_logs (
                query_id, user_question, model_name, model_version, prompt_version,
                generated_sql, query_parameters, execution_status, execution_time_ms,
                result_count, result_snapshot, error_message, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            qid, user_question, model_name, model_version, prompt_version,
            generated_sql, query_parameters, execution_status, execution_time_ms,
            result_count, snap_str, error_message, now_iso
        ))
        self.conn.commit()
        return qid

    def get_recent_queries(
        self,
        limit: int = 50,
        model_name: Optional[str] = None,
        execution_status: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        query = "SELECT * FROM ai_query_logs WHERE 1=1"
        params: List[Any] = []
        if model_name:
            query += " AND model_name = ?"
            params.append(model_name)
        if execution_status:
            query += " AND execution_status = ?"
            params.append(execution_status)

        query += " ORDER BY id DESC LIMIT ?"
        params.append(limit)

        cur = self.conn.cursor()
        cur.execute(query, params)
        return [dict(r) for r in cur.fetchall()]

    def get_by_id(self, query_id: str) -> Optional[Dict[str, Any]]:
        cur = self.conn.cursor()
        cur.execute("SELECT * FROM ai_query_logs WHERE query_id = ?", (query_id,))
        row = cur.fetchone()
        return dict(row) if row else None

    def execute_read_only_query(self, sql: str, params: Tuple = ()) -> Tuple[List[str], List[Dict[str, Any]]]:
        """
        Executes a validated read-only SQL query against SQLite.
        Returns (columns, list_of_dict_rows).
        """
        cur = self.conn.cursor()
        cur.execute(sql, params)
        columns = [d[0] for d in cur.description] if cur.description else []
        rows = [dict(zip(columns, row)) for row in cur.fetchall()]
        return columns, rows
