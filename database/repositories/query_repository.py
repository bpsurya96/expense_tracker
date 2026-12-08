"""
AI Query Repository
Stores natural language queries, generated SQL, execution metrics, and results.
Provides strictly validated, engine-level read-only analytical SELECT execution with SQLite authorizer.
"""

import json
import sqlite3
import uuid
import time
from pathlib import Path
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any, Tuple, Union, Set

ALLOWED_READONLY_TABLES: Set[str] = {
    "categories",
    "transactions",
    "bill_items",
    "category_rules",
    "products",
    "product_aliases",
    "receipts",
    "monthly_budgets",
}

BLOCKED_INTERNAL_TABLES: Set[str] = {
    "schema_migrations", "application_logs", "ai_query_logs",
    "sync_logs", "monthly_sheet_history", "app_settings",
    "ai_extraction_logs", "approval_history",
    "ai_model_usage_logs",
}

DANGEROUS_FUNCTIONS: Set[str] = {
    "readfile", "writefile", "edit", "load_extension", "eval", "char",
    "fts3_tokenizer", "sqlite_compileoption_get", "sqlite_compileoption_used",
    "sqlite_source_id", "sqlite_version", "sqlite_offset",
    "randomblob", "zeroblob",
}

class QueryRepository:
    def __init__(self, conn: sqlite3.Connection, db_path: Optional[str] = None):
        self.conn = conn
        self.db_path = db_path

    def _get_read_only_conn(self) -> sqlite3.Connection:
        """
        Creates an isolated, engine-level read-only connection with authorizer protection.
        """
        if self.db_path and Path(self.db_path).exists():
            clean_path = Path(self.db_path).resolve().as_posix()
            uri = f"file:{clean_path}?mode=ro"
            ro_conn = sqlite3.connect(uri, uri=True, timeout=5.0, check_same_thread=False)
        else:
            # Fallback to existing connection with PRAGMA query_only
            ro_conn = self.conn

        try:
            ro_conn.execute("PRAGMA query_only = ON;")
        except Exception:
            pass

        def authorizer(action_code, arg1, arg2, db_name, trigger_name):
            # Strictly enforce table allowlist and main schema at the SQLite engine level
            if action_code == sqlite3.SQLITE_READ:
                if db_name is not None and str(db_name).lower() != "main":
                    return sqlite3.SQLITE_DENY
                if not arg1:
                    return sqlite3.SQLITE_DENY
                t_lower = str(arg1).lower()
                if t_lower not in ALLOWED_READONLY_TABLES:
                    return sqlite3.SQLITE_DENY
                return sqlite3.SQLITE_OK

            # Strictly block dangerous functions
            if action_code == sqlite3.SQLITE_FUNCTION:
                if not arg2 or str(arg2).lower() in DANGEROUS_FUNCTIONS:
                    return sqlite3.SQLITE_DENY
                return sqlite3.SQLITE_OK

            # Strictly allow SELECT
            if action_code == sqlite3.SQLITE_SELECT:
                return sqlite3.SQLITE_OK

            # Deny all mutations, DDL, PRAGMA, ATTACH, DETACH, RECURSIVE, transactions
            return sqlite3.SQLITE_DENY

        ro_conn.set_authorizer(authorizer)
        return ro_conn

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

    def execute_read_only_query(
        self,
        sql: str,
        params: Union[Tuple, Dict[str, Any]] = (),
        max_rows: int = 100,
        timeout_seconds: float = 5.0,
    ) -> Tuple[List[str], List[Dict[str, Any]]]:
        """
        Executes a validated read-only SQL query against SQLite using engine-level authorizer.
        Limits results to at most max_rows (capped at 100).
        Halts queries that take longer than timeout_seconds (default 5.0s).
        Returns (columns, list_of_dict_rows).
        """
        eff_max_rows = max(1, min(int(max_rows or 100), 100))
        eff_timeout = max(0.1, float(timeout_seconds or 5.0))
        ro_conn = self._get_read_only_conn()
        try:
            start_time = time.time()

            def progress_handler():
                if (time.time() - start_time) > eff_timeout:
                    return 1  # Interrupts query execution
                return 0

            ro_conn.set_progress_handler(progress_handler, 1000)

            cur = ro_conn.cursor()
            cur.execute(sql, params)
            columns = [d[0] for d in cur.description] if cur.description else []
            raw_rows = cur.fetchmany(eff_max_rows + 1)
            rows = [dict(zip(columns, row)) for row in raw_rows[:eff_max_rows]]
            return columns, rows
        finally:
            if ro_conn is not self.conn:
                ro_conn.close()
            else:
                try:
                    ro_conn.set_authorizer(None)
                    ro_conn.set_progress_handler(None, 0)
                    ro_conn.execute("PRAGMA query_only = OFF;")
                except Exception:
                    pass
