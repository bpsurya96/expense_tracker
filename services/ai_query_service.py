"""
AI Query Service
Handles natural-language-to-SQL generation, strict read-only safety validation,
parameterized execution against SQLite, visualization recommendation, and
diagnostic result interpretation (distinguishing Case A: no matches,
Case B: NULL amounts, and Case C: valid spending totals).
"""

import re
import time
import uuid
import json
import sqlite3
import pandas as pd
from datetime import datetime, timezone
from typing import Tuple, Dict, Any, List, Optional, Union

from config import DB_PATH
from database.connection import get_db_connection
from database.repositories.query_repository import QueryRepository
from backend.ai.model_registry import classify_query_model_role
from backend.ai.tools.readonly_sql_tool import (
    ALLOWED_TABLES,
    FORBIDDEN_KEYWORDS,
    sanitize_sql_error,
    validate_readonly_sql,
)
from services.date_helper import (
    get_ist_now,
    get_ist_today,
    get_ist_yesterday,
    get_ist_this_month,
    get_ist_this_week_range,
    parse_temporal_intent,
    build_sql_date_filter
)
from analytics.merchant_normalizer import (
    clean_merchant_name,
    get_canonical_merchant,
    build_sql_merchant_filter,
    matches_merchant
)
from backend.core.categories import TRANSACTION_CATEGORIES, MICRO_CATEGORIES

sanitize_error_message = sanitize_sql_error


def _extract_sql_from_llm_output(raw_text: str) -> str:
    txt = str(raw_text or "").strip()
    fenced = re.search(r"```(?:sql)?\s*([\s\S]*?)\s*```", txt, re.IGNORECASE)
    if fenced:
        return fenced.group(1).strip()
    stmt = re.search(r"((?:WITH|SELECT)\b[\s\S]*)", txt, re.IGNORECASE)
    if stmt:
        return stmt.group(1).strip()
    return txt

def build_schema_context() -> str:
    today_str = get_ist_today()
    yesterday_str = get_ist_yesterday()
    month_str = get_ist_this_month()
    week_start, week_end = get_ist_this_week_range()

    return f"""
SQLite Schema for Personal Expense Tracker:

Current Timezone: Asia/Kolkata (Indian Standard Time)
- Today's Date (Current Date): '{today_str}'
- Yesterday's Date: '{yesterday_str}'
- Current Month: '{month_str}'
- Current Week (Monday to Sunday): '{week_start}' to '{week_end}'

Table 1: transactions
Columns:
- txn_id TEXT PRIMARY KEY
- sms_timestamp TEXT (ISO format: e.g. '2026-11-22T10:07:31+05:30')
- transaction_date TEXT (Clean date format: 'YYYY-MM-DD')
- payment_mode TEXT ('UPI', 'Card')
- sms_amount REAL
- final_amount REAL (The actual approved expense amount in INR)
- merchant TEXT (Payee / shop name, e.g. 'Blinkit', 'BLINKIT', 'Swiggy', 'Amazon', 'Zepto')
- bill_amount REAL
- category TEXT ({', '.join(repr(c) for c in TRANSACTION_CATEGORIES)})
- description TEXT (1-line description of spend)
- is_spend INTEGER (1 for spend, 0 for transfer/credit card payment)
- status TEXT ('APPROVED', 'PENDING_APPROVAL', 'WAITING_INPUT', 'IGNORED')
- month_key TEXT (YYYY-MM, e.g. '2026-11')

Table 2: bill_items (Line items from receipts)
Columns:
- item_id TEXT PRIMARY KEY
- txn_id TEXT (foreign key to transactions.txn_id)
- item_name TEXT (e.g. 'Milk', 'Amul Taaza Milk 500ml', 'Carrot 500g')
- original_description TEXT (raw description printed on receipt)
- normalized_name TEXT (normalized product name e.g. 'Milk', 'Eggs', 'Chicken', 'Rice')
- product_id TEXT (foreign key to products.product_id)
- brand TEXT (optional brand e.g. 'Amul', 'Aashirvaad')
- variant TEXT (optional variant e.g. 'Toned', 'Full Cream', 'Brown', 'Basmati')
- micro_category TEXT ({', '.join(repr(m) for m in MICRO_CATEGORIES)})
- quantity REAL
- unit TEXT ('kg', 'g', 'L', 'ml', 'pcs', 'pack')
- normalized_quantity REAL (standardized in base unit: L, kg, pcs, pack)
- normalized_unit TEXT ('L', 'kg', 'pcs', 'pack')
- unit_price REAL
- line_price REAL (price in INR for this line item)
- item_type TEXT ('PRODUCT', 'FEE', 'TAX', 'DISCOUNT', 'ADJUSTMENT')

Table 3: products (Product Master)
Columns:
- product_id TEXT PRIMARY KEY
- canonical_name TEXT
- variant TEXT
- micro_category TEXT
- default_unit TEXT

CRITICAL RULES FOR SQL GENERATION:
1. ONLY return a valid SQLite SELECT query. Do NOT include markdown code blocks, explanations, or comments.
2. Only query the 'transactions' or 'bill_items' tables.
3. For spending calculations, ALWAYS include: `status = 'APPROVED' AND is_spend = 1`.
4. DATE FILTERING RULES:
   - For 'today', filter by `COALESCE(transaction_date, SUBSTR(sms_timestamp, 1, 10)) = '{today_str}'`.
   - For 'yesterday', filter by `COALESCE(transaction_date, SUBSTR(sms_timestamp, 1, 10)) = '{yesterday_str}'`.
   - For 'this month', filter by `month_key = '{month_str}'`.
   - For 'this week', filter by `COALESCE(transaction_date, SUBSTR(sms_timestamp, 1, 10)) BETWEEN '{week_start}' AND '{week_end}'`.
   - NEVER generate `sms_timestamp LIKE '%T%'`. That is strictly forbidden.
5. MERCHANT FILTERING RULES:
   - Always perform case-insensitive matching using `(merchant COLLATE NOCASE = '<name>' OR merchant LIKE '%<name>%')`.
   - Example for Blinkit: `(merchant COLLATE NOCASE = 'Blinkit' OR merchant LIKE '%Blinkit%')`.
6. AGGREGATE SPENDING QUERIES:
   - When calculating total spent, use:
     `SELECT COUNT(*) as match_count, COALESCE(SUM(final_amount), 0) as total_spent, COUNT(final_amount) as non_null_count ...`
7. Always append `LIMIT 100` if no explicit limit is present.
"""

class AIQueryService:
    def __init__(self, db_path: str = DB_PATH, model_adapter=None):
        self.db_path = db_path
        self.conn = get_db_connection(self.db_path)
        self.query_repo = QueryRepository(self.conn, db_path=self.db_path)
        if model_adapter is not None:
            self.model_adapter = model_adapter
        else:
            from backend.ai.model_adapter import shared_model_adapter
            self.model_adapter = shared_model_adapter
        self.last_model_used: str = "deterministic_sql_fastpath"
        self.last_role_used: str = "deterministic"
        self.last_fallback_used: bool = False

    def validate_sql(self, sql_str: str) -> Tuple[bool, str, str]:
        """Delegate to the single authoritative ReadOnlySQLTool validator."""
        return validate_readonly_sql(sql_str, normalize_date_hallucinations=True)

    def generate_sql(self, question: str) -> Tuple[str, Dict[str, Any], Optional[Dict[str, Any]]]:
        """
        Translates a natural language question into SQL.
        Runs deterministic fast-paths first, then routes simple SQL to `main_chat`
        and complex analytical/comparative SQL to `reasoning`.
        Returns: (sql_query, params_dict, parsed_intent_meta)
        """
        q_lower = question.lower()
        temporal_spec = parse_temporal_intent(question)
        self.last_fallback_used = False

        # 1. Check for specific merchant spending query
        # e.g. "How much I spent in BLINKIT today?", "What did I spend on Swiggy yesterday?"
        known_merchants = [
            "blinkit", "zepto", "swiggy", "instamart", "zomato",
            "amazon", "flipkart", "uber", "ola", "bigbasket", "starbucks"
        ]
        target_merchant = None
        for m in known_merchants:
            if re.search(rf"\b{m}\b", q_lower):
                target_merchant = m
                break

        is_spend_query = any(k in q_lower for k in ["how much", "spent", "spend", "total", "what did i pay"])

        if target_merchant and is_spend_query:
            merch_clause, merch_params = build_sql_merchant_filter(target_merchant, column_name="merchant")
            date_clause, date_params = build_sql_date_filter(temporal_spec)

            all_params = {**merch_params, **date_params}

            sql = f"""
SELECT
    COUNT(*) AS match_count,
    COALESCE(SUM(final_amount), 0) AS total_spent,
    COUNT(final_amount) AS non_null_count
FROM transactions
WHERE {merch_clause}
  AND {date_clause}
  AND status = 'APPROVED'
  AND is_spend = 1
LIMIT 100
            """.strip()

            intent_meta = {
                "type": "merchant_spend",
                "merchant": target_merchant.title(),
                "temporal": temporal_spec,
                "label": temporal_spec["label"] if temporal_spec else "all-time"
            }
            self.last_model_used = "deterministic_sql_fastpath"
            self.last_role_used = "deterministic"
            return sql, all_params, intent_meta

        # Fast-paths for common analytical queries
        if "top" in q_lower and "merchant" in q_lower:
            sql = "SELECT merchant, SUM(final_amount) as total_spent, COUNT(*) as txn_count FROM transactions WHERE status = 'APPROVED' AND is_spend = 1 GROUP BY merchant ORDER BY total_spent DESC LIMIT 10"
            self.last_model_used = "deterministic_sql_fastpath"
            self.last_role_used = "deterministic"
            return sql, {}, {"type": "top_merchants"}

        if "category" in q_lower and ("spend" in q_lower or "breakdown" in q_lower):
            sql = "SELECT category, SUM(final_amount) as total_spent, COUNT(*) as txn_count FROM transactions WHERE status = 'APPROVED' AND is_spend = 1 GROUP BY category ORDER BY total_spent DESC LIMIT 15"
            self.last_model_used = "deterministic_sql_fastpath"
            self.last_role_used = "deterministic"
            return sql, {}, {"type": "category_breakdown"}

        if "grocery" in q_lower and "item" in q_lower:
            sql = "SELECT item_name, micro_category, COUNT(*) as times_bought, SUM(line_price) as total_spent FROM bill_items GROUP BY item_name ORDER BY times_bought DESC LIMIT 15"
            self.last_model_used = "deterministic_sql_fastpath"
            self.last_role_used = "deterministic"
            return sql, {}, {"type": "grocery_items"}

        if "average" in q_lower and "monthly" in q_lower:
            sql = "SELECT month_key, SUM(final_amount) as monthly_total FROM transactions WHERE status = 'APPROVED' AND is_spend = 1 GROUP BY month_key ORDER BY month_key DESC LIMIT 12"
            self.last_model_used = "deterministic_sql_fastpath"
            self.last_role_used = "deterministic"
            return sql, {}, {"type": "monthly_trend"}

        # Ollama LLM Generation with explicit Asia/Kolkata date context
        target_role = classify_query_model_role(question)
        schema_ctx = build_schema_context()
        prompt = (
            f"{schema_ctx}\n\n"
            f"User Question: {question}\n\n"
            "Generate ONLY the SQLite SELECT or WITH query:"
        )

        try:
            res = self.model_adapter.chat_completion(
                messages=[{"role": "user", "content": prompt}],
                role=target_role,
                temperature=0.0,
                think=False if target_role == "main_chat" else None,
                agent_name="agent_financial_insights",
                task_type="complex_sql_generation" if target_role == "reasoning" else "sql_generation",
            )
            if not res.get("ok"):
                raise RuntimeError(res.get("error") or "Ollama query failed")
            raw_sql = _extract_sql_from_llm_output(str(res.get("content") or ""))
            self.last_model_used = str(res.get("model") or self.model_adapter.resolve_model(target_role))
            self.last_role_used = str(res.get("role") or target_role)
            self.last_fallback_used = bool(res.get("fallback_used", False))
            return raw_sql, {}, None
        except Exception as e:
            print(f"Ollama SQL generation fallback: {e}")
            date_filter = f"COALESCE(transaction_date, SUBSTR(sms_timestamp, 1, 10)) = '{get_ist_today()}'" if temporal_spec and temporal_spec.get("type") == "exact_date" else "1=1"
            sql = f"SELECT transaction_date as date, merchant, category, final_amount as amount, description FROM transactions WHERE {date_filter} AND status = 'APPROVED' AND is_spend = 1 ORDER BY transaction_date DESC LIMIT 20"
            self.last_model_used = "deterministic_sql_fallback"
            self.last_role_used = target_role
            return sql, {}, None

    def _synthesize_reasoning_insight(
        self,
        question: str,
        df: pd.DataFrame,
        default_message: str,
    ) -> str:
        """
        For complex analytical queries handled by `reasoning`, summarize the verified SQL rows
        in plain English without ever inventing records or numbers.
        """
        if df.empty or classify_query_model_role(question) != "reasoning":
            return default_message
        try:
            preview_rows = df.head(15).to_dict(orient="records")
            prompt = (
                "Summarize these verified SQLite query results for the user.\n"
                "STRICT RULES:\n"
                "- Use ONLY numbers, merchants, dates, and categories present in the JSON rows below.\n"
                "- NEVER invent transaction IDs, amounts, or records.\n"
                "- Clearly distinguish verified database facts from any analytical observation or estimate.\n"
                "- Keep the response concise (3-5 bullet points or a short paragraph).\n"
                f"Question: {question}\n"
                f"SQL Result Rows ({len(df)} total, showing up to 15): {json.dumps(preview_rows, default=str)}\n"
            )
            res = self.model_adapter.chat_completion(
                messages=[{"role": "user", "content": prompt}],
                role="reasoning",
                temperature=0.2,
                agent_name="agent_financial_insights",
                task_type="insight_synthesis",
            )
            if res.get("ok") and res.get("content"):
                if res.get("model"):
                    self.last_model_used = str(res["model"])
                    self.last_role_used = str(res.get("role") or "reasoning")
                return str(res["content"]).strip()
        except Exception:
            pass
        return default_message

    def execute_natural_language_query(self, question: str) -> Dict[str, Any]:
        """
        Full pipeline: NL question -> Generate SQL -> Validate -> Execute -> Diagnose (Cases A, B, C) -> Recommend Visual -> Log
        """
        t0 = time.time()
        qid = str(uuid.uuid4())[:8]

        generated_sql, query_params, intent_meta = self.generate_sql(question)
        actual_model = self.last_model_used
        is_valid, safe_sql, error_reason = self.validate_sql(generated_sql)

        if not is_valid:
            elapsed_ms = int((time.time() - t0) * 1000)
            self.query_repo.log_query(
                query_id=qid,
                user_question=question,
                model_name=actual_model,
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
                "model_used": actual_model,
                "model_role": self.last_role_used,
                "fallback_used": self.last_fallback_used,
                "error": error_reason,
                "status": "BLOCKED",
                "df": pd.DataFrame(),
                "feedback": {
                    "case": "ERROR",
                    "message": error_reason
                }
            }

        try:
            cols, rows = self.query_repo.execute_read_only_query(safe_sql, query_params)
            elapsed_ms = int((time.time() - t0) * 1000)
            df = pd.DataFrame(rows, columns=cols) if rows else pd.DataFrame(columns=cols)

            # Analyze and diagnose the result (Case A, Case B, Case C)
            diagnosis = self._diagnose_query_result(df, intent_meta, question)
            if intent_meta is None and not df.empty:
                diagnosis["message"] = self._synthesize_reasoning_insight(
                    question, df, diagnosis.get("message", "")
                )
                actual_model = self.last_model_used

            # Recommend chart visualization
            chart_rec = self.recommend_visualization(df, diagnosis)

            # Save query log with ACTUAL model used
            self.query_repo.log_query(
                query_id=qid,
                user_question=question,
                model_name=actual_model,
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
                "model_used": actual_model,
                "model_role": self.last_role_used,
                "fallback_used": self.last_fallback_used,
                "execution_time_ms": elapsed_ms,
                "result_count": len(df),
                "df": df,
                "feedback": diagnosis,
                "chart_rec": chart_rec,
                "status": "SUCCESS"
            }
        except Exception as exec_err:
            elapsed_ms = int((time.time() - t0) * 1000)
            clean_err = sanitize_error_message(exec_err)
            self.query_repo.log_query(
                query_id=qid,
                user_question=question,
                model_name=actual_model,
                generated_sql=safe_sql,
                execution_status="ERROR",
                execution_time_ms=elapsed_ms,
                result_count=0,
                error_message=clean_err
            )
            return {
                "ok": False,
                "query_id": qid,
                "question": question,
                "generated_sql": safe_sql,
                "safe_sql": safe_sql,
                "model_used": actual_model,
                "model_role": self.last_role_used,
                "fallback_used": self.last_fallback_used,
                "error": clean_err,
                "status": "ERROR",
                "df": pd.DataFrame(),
                "feedback": {
                    "case": "ERROR",
                    "message": clean_err
                }
            }

    def _diagnose_query_result(
        self,
        df: pd.DataFrame,
        intent_meta: Optional[Dict[str, Any]],
        question: str
    ) -> Dict[str, Any]:
        """
        Distinguishes:
        Case A: No matching transactions
        Case B: Matching transactions exist, but final_amount is NULL
        Case C: Matching transactions exist with valid amounts
        Also checks adjacent dates to provide helpful context when 0 records match.
        """
        if df.empty:
            return {
                "case": "CASE_A_NO_MATCHES",
                "match_count": 0,
                "total_spent": None,
                "message": "No matching transactions found."
            }

        cols = list(df.columns)

        # Specific merchant aggregate query
        if "match_count" in cols and "total_spent" in cols:
            row = df.iloc[0]
            m_count = int(row.get("match_count", 0))
            tot_spent = row.get("total_spent")
            non_null_cnt = int(row.get("non_null_count", 0))

            merchant_name = intent_meta.get("merchant", "the merchant") if intent_meta else "the merchant"
            date_label = intent_meta.get("label", "the specified period") if intent_meta else "the specified period"

            # Case A: 0 matching transactions
            if m_count == 0:
                alt_info = self._find_alternate_transactions_for_merchant(merchant_name)
                msg = f"No approved {merchant_name} expenses found for {date_label}."
                return {
                    "case": "CASE_A_NO_MATCHES",
                    "match_count": 0,
                    "total_spent": 0.0,
                    "merchant": merchant_name,
                    "date_label": date_label,
                    "message": msg,
                    "alternate_suggestion": alt_info
                }

            # Case B: Matches exist, but final_amount is missing/NULL
            if non_null_cnt == 0 or tot_spent is None:
                return {
                    "case": "CASE_B_NULL_AMOUNTS",
                    "match_count": m_count,
                    "total_spent": None,
                    "merchant": merchant_name,
                    "date_label": date_label,
                    "message": f"Matching transactions were found ({m_count} record(s)), but their final amounts are missing. Please check the transaction records."
                }

            # Case C: Valid transactions with amount
            return {
                "case": "CASE_C_VALID_SPEND",
                "match_count": m_count,
                "total_spent": float(tot_spent),
                "merchant": merchant_name,
                "date_label": date_label,
                "message": f"Total approved spend for {merchant_name} on {date_label}: ₹{float(tot_spent):,.2f} across {m_count} transaction(s)."
            }

        # Single aggregate column (e.g. SELECT SUM(final_amount)...)
        if len(cols) == 1 and any(k in cols[0].lower() for k in ["sum", "total", "spent", "amount"]):
            val = df.iloc[0][cols[0]]
            if pd.isna(val) or val is None:
                # Distinguish whether table has 0 matching rows or rows with NULL
                return {
                    "case": "CASE_A_NO_MATCHES",
                    "match_count": 0,
                    "total_spent": None,
                    "message": "No matching approved expenses found for the specified criteria."
                }
            return {
                "case": "CASE_C_VALID_SPEND",
                "match_count": len(df),
                "total_spent": float(val),
                "message": f"Total: ₹{float(val):,.2f}"
            }

        return {
            "case": "GENERAL_RESULTS",
            "match_count": len(df),
            "total_spent": None,
            "message": f"Found {len(df)} matching record(s)."
        }

    def _find_alternate_transactions_for_merchant(self, merchant_name: str) -> Optional[str]:
        """
        When 0 matches are found on 'today', inspects if the merchant has recent approved transactions
        on other dates (e.g. yesterday) so the user gets helpful context instead of an empty dead-end.
        """
        try:
            sql = """
                SELECT
                    COALESCE(transaction_date, SUBSTR(sms_timestamp, 1, 10)) AS txn_date,
                    COUNT(*) as cnt,
                    SUM(final_amount) as total
                FROM transactions
                WHERE (merchant COLLATE NOCASE = :m OR merchant LIKE :m_like)
                  AND status = 'APPROVED'
                  AND is_spend = 1
                GROUP BY txn_date
                ORDER BY txn_date DESC
                LIMIT 3
            """
            cols, rows = self.query_repo.execute_read_only_query(
                sql,
                {"m": merchant_name, "m_like": f"%{merchant_name}%"}
            )
            if rows:
                lines = []
                for r in rows:
                    lines.append(f"• {r['txn_date']}: ₹{r['total']:,.2f} ({r['cnt']} transaction{'s' if r['cnt'] > 1 else ''})")
                return f"Found {merchant_name} transactions on other dates:\n" + "\n".join(lines)
        except Exception:
            pass
        return None

    def recommend_visualization(self, df: pd.DataFrame, diagnosis: Dict[str, Any]) -> Dict[str, Any]:
        """
        Selects best visual display for the query results:
        - 'metric' for single spending aggregate (Case C)
        - 'notice' for Case A / Case B
        - 'bar', 'line', 'pie' for tabular trends and distributions
        """
        case = diagnosis.get("case")
        if case in ("CASE_A_NO_MATCHES", "CASE_B_NULL_AMOUNTS"):
            return {"type": "notice", "diagnosis": diagnosis}

        if case == "CASE_C_VALID_SPEND":
            return {
                "type": "metric",
                "col": "total_spent",
                "val": diagnosis.get("total_spent"),
                "count": diagnosis.get("match_count"),
                "label": f"{diagnosis.get('merchant', 'Total Spend')} ({diagnosis.get('date_label', '')})"
            }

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

        # Time series line chart
        time_cols = [c for c in cat_cols if any(k in c.lower() for k in ["date", "month", "week", "year"])]
        if time_cols:
            return {
                "type": "line",
                "x": time_cols[0],
                "y": num_cols[0],
                "title": f"{num_cols[0].replace('_', ' ').title()} over {time_cols[0].replace('_', ' ').title()}"
            }

        # Small categorical distribution (pie chart)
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

    def close(self):
        """Closes underlying SQLite connection."""
        if hasattr(self, "conn") and self.conn:
            try:
                self.conn.close()
            except Exception:
                pass

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
