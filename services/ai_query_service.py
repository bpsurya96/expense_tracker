"""
AI Query Service
Handles controlled natural-language-to-SQL generation, strict read-only safety validation,
execution against SQLite, visualization recommendation, and persistent logging.
"""

import re
import time
import uuid
import json
import sqlite3
import pandas as pd
from datetime import datetime, timezone
from typing import Tuple, Dict, Any, List, Optional

import ollama
from config import OLLAMA_MODEL, DB_PATH
from database.connection import get_db_connection
from database.repositories.query_repository import QueryRepository

ALLOWED_TABLES = {"transactions", "bill_items", "category_rules"}
FORBIDDEN_KEYWORDS = [
    r"\binsert\b", r"\bupdate\b", r"\bdelete\b", r"\bdrop\b",
    r"\balter\b", r"\btruncate\b", r"\bcreate\b", r"\battach\b",
    r"\bdetach\b", r"\bpragma\b", r"\bexec\b", r"\bexecute\b",
    r"\breplace\b", r"\bupsert\b", r"--", r";\s*\w+"
]

SCHEMA_CONTEXT = """
SQLite Schema for Personal Expense Tracker:

Table 1: transactions
Columns:
- txn_id TEXT PRIMARY KEY
- sms_timestamp TEXT (ISO format: YYYY-MM-DDTHH:MM:SS)
- transaction_date TEXT (Date format: YYYY-MM-DD)
- raw_sms TEXT
- payment_mode TEXT ('UPI', 'Card')
- sms_amount REAL
- final_amount REAL (The actual approved expense amount in INR)
- merchant TEXT (Payee / shop name, e.g. 'Blinkit', 'Zepto', 'Amazon', 'Starbucks')
- bill_amount REAL
- category TEXT ('Food', 'Groceries', 'Travel', 'Utilities', 'Shopping', 'Health', 'Entertainment', 'Bills & Subscriptions', 'Personal / Family', 'Misc')
- description TEXT (1-line description of spend)
- is_spend INTEGER (1 for spend, 0 for transfer/credit card payment)
- status TEXT ('APPROVED', 'PENDING_APPROVAL', 'WAITING_INPUT', 'IGNORED')
- month_key TEXT (YYYY-MM, e.g. '2026-11')

Table 2: bill_items (Line items from receipts)
Columns:
- item_id TEXT PRIMARY KEY
- txn_id TEXT (foreign key to transactions.txn_id)
- item_name TEXT (e.g. 'Amul Taaza Milk 500ml', 'Carrot 500g')
- micro_category TEXT ('Dairy', 'Fruits & Veg', 'Snacks', 'Pantry', 'Bakery', 'Fees')
- quantity REAL
- unit TEXT ('kg', 'g', 'L', 'pcs', 'pack')
- line_price REAL (price in INR for this line item)

Rules for SQL generation:
1. ONLY return a valid SQLite SELECT query. Do NOT include markdown code blocks, explanation, or comments.
2. Only query the 'transactions' or 'bill_items' tables.
3. For spending amounts, use `final_amount` or `sms_amount` and filter by `status = 'APPROVED'` and `is_spend = 1` unless asked otherwise.
4. Always cap result sets with LIMIT 100 if no explicit limit is requested.
"""

class AIQueryService:
    def __init__(self, db_path: str = DB_PATH):
        self.db_path = db_path
        self.conn = get_db_connection(self.db_path)
        self.query_repo = QueryRepository(self.conn)

    def validate_sql(self, sql_str: str) -> Tuple[bool, str, str]:
        """
        Validates that the SQL is strictly a read-only SELECT query.
        Returns: (is_valid, sanitized_sql, error_reason)
        """
        if not sql_str or not sql_str.strip():
            return False, "", "Empty SQL query."

        # Strip markdown syntax if returned by LLM
        clean_sql = re.sub(r"^```(?:sql)?", "", sql_str.strip(), flags=re.IGNORECASE)
        clean_sql = re.sub(r"```$", "", clean_sql.strip()).strip()
        clean_sql = clean_sql.rstrip(";")

        # 1. Must start with SELECT or WITH
        if not re.match(r"^\s*(?:SELECT|WITH)\b", clean_sql, re.IGNORECASE):
            return False, clean_sql, "Only SELECT or WITH (Common Table Expression) queries are permitted."

        # 2. Check for forbidden mutation keywords
        lowered = clean_sql.lower()
        for pattern in FORBIDDEN_KEYWORDS:
            if re.search(pattern, lowered):
                return False, clean_sql, f"Disallowed SQL keyword or syntax detected matching security rule '{pattern}'."

        # 3. Restrict tables to approved list
        tables_found = set(re.findall(r"\bfrom\s+([a-zA-Z_]+)|\bjoin\s+([a-zA-Z_]+)", clean_sql, re.IGNORECASE))
        flattened_tables = {t for tup in tables_found for t in tup if t}
        for t in flattened_tables:
            if t.lower() not in ALLOWED_TABLES:
                return False, clean_sql, f"Access to table '{t}' is restricted. Only {ALLOWED_TABLES} may be queried."

        # 4. Enforce limit if not already present
        if not re.search(r"\blimit\s+\d+", clean_sql, re.IGNORECASE):
            clean_sql += " LIMIT 100"

        return True, clean_sql, ""

    def generate_sql(self, question: str) -> str:
        """
        Translates a natural language question into SQL using Ollama or schema rules.
        """
        # Rule-based fast paths for standard queries
        q_lower = question.lower()
        if "top" in q_lower and "merchant" in q_lower:
            return "SELECT merchant, SUM(final_amount) as total_spent, COUNT(*) as txn_count FROM transactions WHERE status = 'APPROVED' GROUP BY merchant ORDER BY total_spent DESC LIMIT 10"
        if "category" in q_lower and ("spend" in q_lower or "breakdown" in q_lower or "how much" in q_lower):
            return "SELECT category, SUM(final_amount) as total_spent, COUNT(*) as txn_count FROM transactions WHERE status = 'APPROVED' GROUP BY category ORDER BY total_spent DESC LIMIT 15"
        if "grocery" in q_lower and "item" in q_lower:
            return "SELECT item_name, micro_category, COUNT(*) as times_bought, SUM(line_price) as total_spent FROM bill_items GROUP BY item_name ORDER BY times_bought DESC LIMIT 15"
        if "average" in q_lower and "monthly" in q_lower:
            return "SELECT month_key, SUM(final_amount) as monthly_total FROM transactions WHERE status = 'APPROVED' GROUP BY month_key ORDER BY month_key DESC"

        # Ollama LLM Generation
        prompt = (
            f"{SCHEMA_CONTEXT}\n\n"
            f"User Question: {question}\n\n"
            "Return ONLY the SQL SELECT query with no other characters:"
        )

        try:
            resp = ollama.chat(
                model=OLLAMA_MODEL,
                messages=[{"role": "user", "content": prompt}],
                think=False,
                options={"temperature": 0}
            )
            raw_sql = resp.message.content.strip()
            # Clean markdown code block if present
            raw_sql = re.sub(r"^```(?:sql)?\s*", "", raw_sql, flags=re.IGNORECASE)
            raw_sql = re.sub(r"\s*```$", "", raw_sql).strip()
            return raw_sql
        except Exception as e:
            # Fallback query if Ollama is unreachable
            print(f"Ollama SQL generation fallback: {e}")
            return "SELECT transaction_date as date, merchant, category, final_amount as amount, description FROM transactions WHERE status = 'APPROVED' ORDER BY transaction_date DESC LIMIT 20"

    def execute_natural_language_query(self, question: str) -> Dict[str, Any]:
        """
        Full pipeline: NL question -> Generate SQL -> Validate -> Execute -> Recommend Visual -> Log
        """
        t0 = time.time()
        qid = str(uuid.uuid4())[:8]
        generated_sql = self.generate_sql(question)
        
        is_valid, safe_sql, error_reason = self.validate_sql(generated_sql)
        
        if not is_valid:
            elapsed_ms = int((time.time() - t0) * 1000)
            self.query_repo.log_query(
                query_id=qid,
                user_question=question,
                model_name=OLLAMA_MODEL,
                generated_sql=generated_sql,
                execution_status="BLOCKED",
                execution_time_ms=elapsed_ms,
                result_count=0,
                error_message=error_reason
            )
            return {
                "ok": False,
                "query_id": qid,
                "question": question,
                "generated_sql": generated_sql,
                "safe_sql": "",
                "error": error_reason,
                "status": "BLOCKED",
                "df": pd.DataFrame(),
                "chart_type": None
            }

        try:
            cols, rows = self.query_repo.execute_read_only_query(safe_sql)
            elapsed_ms = int((time.time() - t0) * 1000)
            df = pd.DataFrame(rows, columns=cols) if rows else pd.DataFrame(columns=cols)

            # Recommend chart visualization
            chart_rec = self.recommend_visualization(df)

            # Save query log
            self.query_repo.log_query(
                query_id=qid,
                user_question=question,
                model_name=OLLAMA_MODEL,
                generated_sql=safe_sql,
                execution_status="SUCCESS",
                execution_time_ms=elapsed_ms,
                result_count=len(df),
                result_snapshot=rows[:5]
            )

            return {
                "ok": True,
                "query_id": qid,
                "question": question,
                "generated_sql": safe_sql,
                "safe_sql": safe_sql,
                "execution_time_ms": elapsed_ms,
                "result_count": len(df),
                "df": df,
                "chart_rec": chart_rec,
                "status": "SUCCESS"
            }
        except Exception as exec_err:
            elapsed_ms = int((time.time() - t0) * 1000)
            self.query_repo.log_query(
                query_id=qid,
                user_question=question,
                model_name=OLLAMA_MODEL,
                generated_sql=safe_sql,
                execution_status="ERROR",
                execution_time_ms=elapsed_ms,
                result_count=0,
                error_message=str(exec_err)
            )
            return {
                "ok": False,
                "query_id": qid,
                "question": question,
                "generated_sql": safe_sql,
                "safe_sql": safe_sql,
                "error": str(exec_err),
                "status": "ERROR",
                "df": pd.DataFrame(),
                "chart_rec": None
            }

    def recommend_visualization(self, df: pd.DataFrame) -> Dict[str, Any]:
        """
        Analyzes the columns and row count of query results to select the best chart type:
        - 'metric' for single value
        - 'bar' for categories vs amounts
        - 'line' for dates/months vs amounts
        - 'pie' for <= 8 distinct categorical slices
        - None for arbitrary multi-column records (table only)
        """
        if df.empty:
            return {"type": "none"}

        cols = list(df.columns)
        n_rows = len(df)

        if n_rows == 1 and len(cols) == 1:
            return {"type": "metric", "col": cols[0]}

        num_cols = [c for c in cols if pd.api.types.is_numeric_dtype(df[c])]
        cat_cols = [c for c in cols if c not in num_cols]

        if not num_cols:
            return {"type": "table"}

        # Check for time series (date or month in cat_cols)
        time_cols = [c for c in cat_cols if any(k in c.lower() for k in ["date", "month", "week", "year"])]
        if time_cols:
            return {
                "type": "line",
                "x": time_cols[0],
                "y": num_cols[0],
                "title": f"{num_cols[0].replace('_', ' ').title()} over {time_cols[0].replace('_', ' ').title()}"
            }

        # Check for small categorical distribution
        if cat_cols and len(num_cols) >= 1:
            first_cat = cat_cols[0]
            if n_rows <= 8:
                return {
                    "type": "pie",
                    "names": first_cat,
                    "values": num_cols[0],
                    "title": f"Distribution by {first_cat.replace('_', ' ').title()}"
                }
            else:
                return {
                    "type": "bar",
                    "x": first_cat,
                    "y": num_cols[0],
                    "title": f"{num_cols[0].replace('_', ' ').title()} by {first_cat.replace('_', ' ').title()}"
                }

        return {"type": "table"}
