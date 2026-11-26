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

import ollama
from config import OLLAMA_MODEL, DB_PATH
from database.connection import get_db_connection
from database.repositories.query_repository import QueryRepository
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

ALLOWED_TABLES = {"transactions", "bill_items", "category_rules", "products", "product_aliases", "receipts"}
FORBIDDEN_KEYWORDS = [
    r"\binsert\b", r"\bupdate\b", r"\bdelete\b", r"\bdrop\b",
    r"\balter\b", r"\btruncate\b", r"\bcreate\b", r"\battach\b",
    r"\bdetach\b", r"\bpragma\b", r"\bexec\b", r"\bexecute\b",
    r"\breplace\b", r"\bupsert\b", r"--", r"/\*",
    r"\breadfile\b", r"\bwritefile\b", r"\bedit\b", r"\bload_extension\b"
]

def sanitize_error_message(err: Union[str, Exception]) -> str:
    """
    Sanitizes SQL error messages returned to the user, stripping local file paths,
    usernames, SQLite internals, and security exception traces.
    """
    msg = str(err)
    # Strip paths
    msg = re.sub(r"/[a-zA-Z0-9_\-\./]+", "<internal_path>", msg)
    msg = re.sub(r"[a-zA-Z]:\\[a-zA-Z0-9_\-\.\\]+", "<internal_path>", msg)
    # Strip username hints
    msg = re.sub(r"\b(?:bpsurya96|root|home|Users)\b", "user", msg, flags=re.IGNORECASE)
    # Engine authorizer error handling
    if "not authorized" in msg.lower() or "authorizer" in msg.lower():
        return "Security policy violation: query accesses restricted tables, functions, or operations."
    if "interrupted" in msg.lower():
        return "Query execution timed out (maximum execution limit is 5.0 seconds)."
    return msg.strip()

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

    def validate_sql(self, sql_str: str) -> Tuple[bool, str, str]:
        """
        Validates that the SQL is strictly a read-only SELECT query.
        Enforces:
        - Must start with SELECT or CTE WITH (SELECT-only)
        - No multi-statement queries (; delimiter)
        - No comments (-- or /* */)
        - No CTE mutations (INSERT/UPDATE/DELETE)
        - No dangerous functions (readfile, writefile, edit, load_extension)
        - Table whitelist (only transactions, bill_items, category_rules)
        - Enforced LIMIT 100
        """
        if not sql_str or not sql_str.strip():
            return False, "", "Empty SQL query."

        clean_sql = re.sub(r"^```(?:sql)?", "", sql_str.strip(), flags=re.IGNORECASE)
        clean_sql = re.sub(r"```$", "", clean_sql.strip()).strip()

        # Check for comments
        if re.search(r"--", clean_sql) or re.search(r"/\*", clean_sql):
            return False, clean_sql, "Disallowed SQL syntax: comments (-- or /* */) are not permitted."

        # Check for multi-statement queries
        stripped_semicolon = clean_sql.rstrip().rstrip(";")
        if ";" in stripped_semicolon:
            return False, clean_sql, "Disallowed SQL keyword or syntax detected matching security rule: multiple statements (;) are not permitted."
        clean_sql = stripped_semicolon

        # Sanitization: Replace hallucinated `sms_timestamp LIKE '%T%'` with today's date filter
        if re.search(r"sms_timestamp\s+LIKE\s+['\"]%T%['\"]", clean_sql, re.IGNORECASE):
            today_str = get_ist_today()
            clean_sql = re.sub(
                r"sms_timestamp\s+LIKE\s+['\"]%T%['\"]",
                f"COALESCE(transaction_date, SUBSTR(sms_timestamp, 1, 10)) = '{today_str}'",
                clean_sql,
                flags=re.IGNORECASE
            )

        # 1. Must start with SELECT or WITH
        if not re.match(r"^\s*(?:SELECT|WITH)\b", clean_sql, re.IGNORECASE):
            return False, clean_sql, "Only SELECT or WITH (Common Table Expression) queries are permitted."

        # 2. Check for forbidden mutation keywords
        lowered = clean_sql.lower()
        for pattern in FORBIDDEN_KEYWORDS:
            if re.search(pattern, lowered):
                return False, clean_sql, f"Disallowed SQL keyword or syntax detected matching security rule '{pattern}'."

        # 3. Restrict tables to approved list (including quoted/bracketed identifiers)
        tables_found = set(re.findall(r"\b(?:from|join)\s+['\"`\[]?([a-zA-Z0-9_]+)['\"`\]]?", clean_sql, re.IGNORECASE))
        for t in tables_found:
            if t.lower() not in ALLOWED_TABLES:
                return False, clean_sql, f"Access to table '{t}' is restricted. Only {sorted(list(ALLOWED_TABLES))} may be queried."

        # 4. Enforce limit <= 100
        limit_match = re.search(r"\blimit\s+(\d+)", clean_sql, re.IGNORECASE)
        if limit_match:
            val = int(limit_match.group(1))
            if val > 100:
                clean_sql = re.sub(r"\blimit\s+\d+", "LIMIT 100", clean_sql, flags=re.IGNORECASE)
        else:
            clean_sql += " LIMIT 100"

        return True, clean_sql, ""

    def generate_sql(self, question: str) -> Tuple[str, Dict[str, Any], Optional[Dict[str, Any]]]:
        """
        Translates a natural language question into SQL.
        Returns: (sql_query, params_dict, parsed_intent_meta)
        """
        q_lower = question.lower()
        temporal_spec = parse_temporal_intent(question)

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

            # Inline params into safe literal SQL for display & verification, while keeping safe execution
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
            return sql, all_params, intent_meta

        # Fast-paths for common analytical queries
        if "top" in q_lower and "merchant" in q_lower:
            sql = "SELECT merchant, SUM(final_amount) as total_spent, COUNT(*) as txn_count FROM transactions WHERE status = 'APPROVED' AND is_spend = 1 GROUP BY merchant ORDER BY total_spent DESC LIMIT 10"
            return sql, {}, {"type": "top_merchants"}

        if "category" in q_lower and ("spend" in q_lower or "breakdown" in q_lower):
            sql = "SELECT category, SUM(final_amount) as total_spent, COUNT(*) as txn_count FROM transactions WHERE status = 'APPROVED' AND is_spend = 1 GROUP BY category ORDER BY total_spent DESC LIMIT 15"
            return sql, {}, {"type": "category_breakdown"}

        if "grocery" in q_lower and "item" in q_lower:
            sql = "SELECT item_name, micro_category, COUNT(*) as times_bought, SUM(line_price) as total_spent FROM bill_items GROUP BY item_name ORDER BY times_bought DESC LIMIT 15"
            return sql, {}, {"type": "grocery_items"}

        if "average" in q_lower and "monthly" in q_lower:
            sql = "SELECT month_key, SUM(final_amount) as monthly_total FROM transactions WHERE status = 'APPROVED' AND is_spend = 1 GROUP BY month_key ORDER BY month_key DESC LIMIT 12"
            return sql, {}, {"type": "monthly_trend"}

        # Ollama LLM Generation with explicit Asia/Kolkata date context
        schema_ctx = build_schema_context()
        prompt = (
            f"{schema_ctx}\n\n"
            f"User Question: {question}\n\n"
            "Generate ONLY the SQLite SELECT query:"
        )

        try:
            res = self.model_adapter.chat_completion(
                messages=[{"role": "user", "content": prompt}],
                role="chat",
                temperature=0.0,
                think=False,
            )
            if not res.get("ok"):
                raise RuntimeError(res.get("error") or "Ollama query failed")
            raw_sql = str(res.get("content") or "").strip()
            raw_sql = re.sub(r"^```(?:sql)?\s*", "", raw_sql, flags=re.IGNORECASE)
            raw_sql = re.sub(r"\s*```$", "", raw_sql).strip()
            return raw_sql, {}, None
        except Exception as e:
            print(f"Ollama SQL generation fallback: {e}")
            date_filter = f"COALESCE(transaction_date, SUBSTR(sms_timestamp, 1, 10)) = '{get_ist_today()}'" if temporal_spec and temporal_spec.get("type") == "exact_date" else "1=1"
            sql = f"SELECT transaction_date as date, merchant, category, final_amount as amount, description FROM transactions WHERE {date_filter} AND status = 'APPROVED' AND is_spend = 1 ORDER BY transaction_date DESC LIMIT 20"
            return sql, {}, None

    def execute_natural_language_query(self, question: str) -> Dict[str, Any]:
        """
        Full pipeline: NL question -> Generate SQL -> Validate -> Execute -> Diagnose (Cases A, B, C) -> Recommend Visual -> Log
        """
        t0 = time.time()
        qid = str(uuid.uuid4())[:8]

        generated_sql, query_params, intent_meta = self.generate_sql(question)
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

            # Recommend chart visualization
            chart_rec = self.recommend_visualization(df, diagnosis)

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
                model_name=OLLAMA_MODEL,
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
