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
from backend.core.categories import get_active_categories, get_all_categories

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

def build_schema_context(temporal_spec: Optional[Dict[str, Any]] = None) -> str:
    today_str = get_ist_today()
    yesterday_str = get_ist_yesterday()
    month_str = get_ist_this_month()
    week_start, week_end = get_ist_this_week_range()
    active_cats = get_active_categories()
    all_cats = get_all_categories()

    if temporal_spec is None:
        date_context_block = (
            f"Current Timezone: Asia/Kolkata (Indian Standard Time)\n"
            f"- Today's Date (Current Date): '{today_str}'\n"
            f"- Current Month: '{month_str}'"
        )
        date_rules_block = (
            "4. DATE FILTERING RULES:\n"
            "   - NO time period was specified in the user's question. DO NOT add any date-range or month_key filter — query ALL approved records.\n"
            "   - NEVER generate `sms_timestamp LIKE '%T%'`. That is strictly forbidden."
        )
    else:
        date_context_block = (
            f"Current Timezone: Asia/Kolkata (Indian Standard Time)\n"
            f"- Today's Date (Current Date): '{today_str}'\n"
            f"- Yesterday's Date: '{yesterday_str}'\n"
            f"- Current Month: '{month_str}'\n"
            f"- Current Week (Monday to Sunday): '{week_start}' to '{week_end}'"
        )
        date_rules_block = (
            "4. DATE FILTERING RULES:\n"
            f"   - Requested period: {temporal_spec.get('label', 'explicit')}.\n"
            f"   - For 'today', filter by `COALESCE(transaction_date, SUBSTR(sms_timestamp, 1, 10)) = '{today_str}'`.\n"
            f"   - For 'yesterday', filter by `COALESCE(transaction_date, SUBSTR(sms_timestamp, 1, 10)) = '{yesterday_str}'`.\n"
            f"   - For a month (e.g. 'this month' or 'December'), filter by `COALESCE(transaction_date, SUBSTR(sms_timestamp, 1, 10)) LIKE '{temporal_spec.get('month_key', month_str)}%'` (or `month_key = '{temporal_spec.get('month_key', month_str)}'`).\n"
            f"   - For 'this week', filter by `COALESCE(transaction_date, SUBSTR(sms_timestamp, 1, 10)) BETWEEN '{week_start}' AND '{week_end}'`.\n"
            "   - NEVER generate `sms_timestamp LIKE '%T%'`. That is strictly forbidden."
        )

    return f"""
SQLite Schema for Personal Expense Tracker:

{date_context_block}

Table 1: categories (Authoritative User-Managed Categories)
Columns:
- category_id TEXT PRIMARY KEY
- category_name TEXT (e.g. {', '.join(repr(c) for c in all_cats)})
- normalized_name TEXT UNIQUE
- is_system INTEGER (1=default, 0=custom)
- is_active INTEGER (1=active, 0=inactive)

Table 2: transactions
Columns:
- txn_id TEXT PRIMARY KEY
- sms_timestamp TEXT (ISO format: e.g. '2026-11-22T10:07:31+05:30')
- transaction_date TEXT (Clean date format: 'YYYY-MM-DD')
- payment_mode TEXT ('UPI', 'Card')
- sms_amount REAL
- final_amount REAL (The actual approved expense amount in INR)
- merchant TEXT (Payee / shop name, e.g. 'Blinkit', 'Swiggy', 'Amazon', 'Zepto')
- bill_amount REAL
- category TEXT (Active categories: {', '.join(repr(c) for c in active_cats)})
- category_id TEXT (Foreign key to categories.category_id)
- description TEXT (1-line description of spend)
- is_spend INTEGER (1 for spend, 0 for transfer/credit card payment)
- status TEXT ('APPROVED', 'PENDING_APPROVAL', 'WAITING_INPUT', 'IGNORED')
- month_key TEXT (YYYY-MM, e.g. '2026-11')

Table 3: bill_items (Line items from receipts)
Columns:
- item_id TEXT PRIMARY KEY
- txn_id TEXT (foreign key to transactions.txn_id)
- item_name TEXT (e.g. 'Milk', 'Amul Taaza Milk 500ml', 'Carrot 500g')
- original_description TEXT (raw description printed on receipt)
- normalized_name TEXT (normalized product name e.g. 'Milk', 'Eggs', 'Chicken', 'Rice')
- product_id TEXT (foreign key to products.product_id)
- brand TEXT (optional brand e.g. 'Amul', 'Aashirvaad')
- variant TEXT (optional variant e.g. 'Toned', 'Full Cream', 'Brown', 'Basmati')
- category TEXT (Unified item category directly assigned on this receipt item)
- category_id TEXT (Foreign key to categories.category_id)
- quantity REAL
- unit TEXT ('kg', 'g', 'L', 'ml', 'pcs', 'pack')
- normalized_quantity REAL (standardized in base unit: L, kg, pcs, pack)
- normalized_unit TEXT ('L', 'kg', 'pcs', 'pack')
- unit_price REAL
- line_price REAL (price in INR for this line item)
- item_type TEXT ('PRODUCT', 'FEE', 'TAX', 'DISCOUNT', 'ADJUSTMENT')
NOTE: bill_items does NOT have `status`, `is_spend`, `transaction_date`, or `sms_timestamp` columns. ALWAYS `JOIN transactions t ON bi.txn_id = t.txn_id` to filter `t.status = 'APPROVED' AND t.is_spend = 1` and to filter by date.

Table 4: products (Product Master)
Columns:
- product_id TEXT PRIMARY KEY
- canonical_name TEXT (NOTE: products uses `canonical_name`, NOT `normalized_name`, and has NO `status` or date columns)
- variant TEXT
- brand TEXT
- category TEXT (Product default category; bill_items.category may override per purchase)
- category_id TEXT
- default_unit TEXT

Table 5: monthly_budgets (Single Overall Monthly Expense Budget)
Columns:
- id INTEGER PRIMARY KEY
- month_key TEXT UNIQUE (YYYY-MM)
- budget_amount REAL
- notes TEXT

CRITICAL RULES FOR SQL GENERATION:
1. ONLY return a valid SQLite SELECT or WITH query. Do NOT include markdown code blocks, explanations, or comments.
2. Only query allowed read-only tables: categories, transactions, bill_items, products, product_aliases, receipts, category_rules, monthly_budgets.
3. For spending calculations, ALWAYS filter transactions with `status = 'APPROVED' AND is_spend = 1`. When querying `bill_items` or `products`, ALWAYS `JOIN transactions t ON bi.txn_id = t.txn_id`, filter `t.status = 'APPROVED' AND t.is_spend = 1` (and `COALESCE(bi.item_type, 'PRODUCT') = 'PRODUCT'` for products), and ALWAYS sum `bi.line_price` (NEVER `t.final_amount`, which is the full bill total).
{date_rules_block}
5. MERCHANT FILTERING RULES:
   - Always perform case-insensitive matching using `(merchant COLLATE NOCASE = '<name>' OR merchant LIKE '%<name>%')`.
   - Example for Blinkit: `(merchant COLLATE NOCASE = 'Blinkit' OR merchant LIKE '%Blinkit%')`.
6. AGGREGATE SPENDING QUERIES:
   - When calculating total spent, use:
     `SELECT COUNT(*) as match_count, COALESCE(SUM(final_amount), 0) as total_spent, COUNT(final_amount) as non_null_count ...`
7. MULTI-METRIC QUERIES:
   - Never Cartesian-join two independent rankings with `ON 1=1`. Use `UNION ALL` with a label column or scalar `LIMIT 1` subqueries.
8. Always append `LIMIT 100` if no explicit limit is present.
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
        self.last_generation_status: str = "deterministic"
        self.last_generation_error: Optional[str] = None
        self.last_generation_error_type: Optional[str] = None

    def validate_sql(self, sql_str: str) -> Tuple[bool, str, str]:
        """Delegate to the single authoritative ReadOnlySQLTool validator."""
        return validate_readonly_sql(sql_str, normalize_date_hallucinations=True)

    @staticmethod
    def _is_simple_overall_spend_question(question: str, temporal_spec: Optional[Dict[str, Any]]) -> bool:
        """
        Return True ONLY when the question is a straightforward single-period total
        spending request without category, item, or unknown-merchant qualifiers.
        """
        if not temporal_spec:
            return False
        q_low = (question or "").strip().lower()
        if not q_low:
            return False
        if not any(k in q_low for k in ("how much", "spent", "spend", "total")):
            return False

        # Reject if it asks about categories, items, averages, comparisons, or extra qualifiers
        disqualifiers = (
            "category", "categories", "item", "items", "iterm", "iterms",
            "product", "products", "top", "most", "highest", "lowest", "sort",
            "grocery", "groceries",
            "food", "dining", "travel", "shopping", "utilities", "bills",
            "health", "entertainment", "merchant", "average", "avg", "compare",
            "versus", " vs ", "unusual", "anomaly", "spike", "list", "show me all",
        )
        if any(w in q_low for w in disqualifiers):
            return False

        # Reject unrecognized "in/on/at/for/from <target>" phrases not belonging to the temporal expression
        temporal_words = {
            "today", "yesterday", "this", "last", "previous", "current", "week", "month",
            "january", "jan", "february", "feb", "march", "mar", "april", "apr", "may",
            "june", "jun", "july", "jul", "august", "aug", "september", "sep", "sept",
            "october", "oct", "november", "nov", "december", "dec", "total", "all",
            "inr", "rupees", "money", "expenses", "expense",
        }
        for match in re.finditer(r"\b(?:on|at|in|for|from)\s+([a-z0-9_]+)", q_low):
            tok = match.group(1)
            if tok not in temporal_words:
                return False
        return True

    def generate_sql(self, question: str) -> Tuple[str, Dict[str, Any], Optional[Dict[str, Any]]]:
        """
        Translates a natural language question into SQL.
        Runs deterministic fast-paths ONLY for clearly supported unambiguous intents,
        then routes simple SQL to `main_chat` and complex analytical/comparative SQL to `reasoning`.
        Never generates unrelated generic fallback SQL when AI SQL generation fails.
        Returns: (sql_query, params_dict, parsed_intent_meta)
        """
        q_lower = (question or "").lower()
        temporal_spec = parse_temporal_intent(question or "")
        target_role = classify_query_model_role(question or "")
        self.last_fallback_used = False
        self.last_generation_error = None
        self.last_generation_error_type = None

        # 1. Deterministic fast-paths (only when unambiguous and not multi-step reasoning)
        if target_role != "reasoning":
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

            if target_merchant and is_spend_query and "item" not in q_lower:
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
                self.last_generation_status = "deterministic"
                return sql, all_params, intent_meta

            if self._is_simple_overall_spend_question(question, temporal_spec):
                date_clause, date_params = build_sql_date_filter(temporal_spec)
                sql = f"""
SELECT
    COUNT(*) AS match_count,
    COALESCE(SUM(final_amount), 0) AS total_spent,
    COUNT(final_amount) AS non_null_count
FROM transactions
WHERE {date_clause}
  AND status = 'APPROVED'
  AND is_spend = 1
LIMIT 100
                """.strip()
                intent_meta = {
                    "type": "period_spend",
                    "merchant": "all expenses",
                    "temporal": temporal_spec,
                    "label": temporal_spec["label"],
                }
                self.last_model_used = "deterministic_sql_fastpath"
                self.last_role_used = "deterministic"
                self.last_generation_status = "deterministic"
                return sql, date_params, intent_meta

            if "top" in q_lower and "merchant" in q_lower:
                date_clause, date_params = build_sql_date_filter(temporal_spec)
                sql = f"SELECT merchant, SUM(final_amount) as total_spent, COUNT(*) as txn_count FROM transactions WHERE {date_clause} AND status = 'APPROVED' AND is_spend = 1 GROUP BY merchant ORDER BY total_spent DESC LIMIT 10"
                self.last_model_used = "deterministic_sql_fastpath"
                self.last_role_used = "deterministic"
                self.last_generation_status = "deterministic"
                return sql, date_params, {"type": "top_merchants"}

            if "category" in q_lower and ("product" in q_lower or "item" in q_lower) and any(
                k in q_lower for k in ("most", "more", "highest", "top", "max", "spend", "spent", "sped")
            ):
                date_clause_t, date_params = build_sql_date_filter(
                    temporal_spec,
                    date_col="COALESCE(t.transaction_date, SUBSTR(t.sms_timestamp, 1, 10))",
                )
                sql = (
                    "WITH top_cat AS ("
                    " SELECT 'Top Category' AS metric,"
                    " COALESCE(c.category_name, t.category, 'Misc') AS name,"
                    " ROUND(COALESCE(SUM(t.final_amount), 0), 2) AS total_spent,"
                    " COUNT(*) AS item_or_txn_count"
                    " FROM transactions t"
                    " LEFT JOIN categories c ON t.category_id = c.category_id"
                    f" WHERE {date_clause_t} AND t.status = 'APPROVED' AND t.is_spend = 1"
                    " GROUP BY COALESCE(c.category_name, t.category, 'Misc')"
                    " ORDER BY total_spent DESC LIMIT 1"
                    "), top_prod AS ("
                    " SELECT 'Top Product' AS metric,"
                    " COALESCE(p.canonical_name, bi.normalized_name, bi.item_name) AS name,"
                    " ROUND(COALESCE(SUM(bi.line_price), 0), 2) AS total_spent,"
                    " COUNT(*) AS item_or_txn_count"
                    " FROM bill_items bi"
                    " JOIN transactions t ON bi.txn_id = t.txn_id"
                    " LEFT JOIN products p ON bi.product_id = p.product_id"
                    f" WHERE {date_clause_t} AND t.status = 'APPROVED' AND t.is_spend = 1"
                    " AND COALESCE(bi.item_type, 'PRODUCT') = 'PRODUCT'"
                    " GROUP BY COALESCE(p.canonical_name, bi.normalized_name, bi.item_name)"
                    " ORDER BY total_spent DESC LIMIT 1"
                    ")"
                    " SELECT metric, name, total_spent, item_or_txn_count FROM top_cat"
                    " UNION ALL"
                    " SELECT metric, name, total_spent, item_or_txn_count FROM top_prod"
                    " LIMIT 100"
                )
                self.last_model_used = "deterministic_sql_fastpath"
                self.last_role_used = "deterministic"
                self.last_generation_status = "deterministic"
                return sql, date_params, {"type": "top_category_and_product"}

            if "category" in q_lower and any(k in q_lower for k in ("spend", "spent", "sped", "breakdown", "most", "more", "top", "highest")):
                date_clause, date_params = build_sql_date_filter(temporal_spec)
                sql = f"SELECT category, SUM(final_amount) as total_spent, COUNT(*) as txn_count FROM transactions WHERE {date_clause} AND status = 'APPROVED' AND is_spend = 1 GROUP BY category ORDER BY total_spent DESC LIMIT 15"
                self.last_model_used = "deterministic_sql_fastpath"
                self.last_role_used = "deterministic"
                self.last_generation_status = "deterministic"
                return sql, date_params, {"type": "category_breakdown"}

            if "grocery" in q_lower and "item" in q_lower:
                sql = (
                    "SELECT COALESCE(bi.normalized_name, bi.item_name) AS item_name, "
                    "bi.category, COUNT(*) as times_bought, SUM(bi.line_price) as total_spent "
                    "FROM bill_items bi "
                    "JOIN transactions t ON bi.txn_id = t.txn_id "
                    "WHERE t.status = 'APPROVED' AND t.is_spend = 1 "
                    "AND (bi.category = 'Groceries' OR t.category = 'Groceries') "
                    "GROUP BY COALESCE(bi.normalized_name, bi.item_name), bi.category "
                    "ORDER BY times_bought DESC LIMIT 15"
                )
                self.last_model_used = "deterministic_sql_fastpath"
                self.last_role_used = "deterministic"
                self.last_generation_status = "deterministic"
                return sql, {}, {"type": "grocery_items"}

            if any(w in q_lower for w in ("product", "products", "item", "items", "iterm", "iterms")) and any(
                k in q_lower for k in ("top", "most", "more", "highest", "spent", "spend", "sped", "sort", "best", "max")
            ):
                m_top = re.search(r"\btop\s+(\d+)\b", q_lower)
                top_n = max(1, min(50, int(m_top.group(1)))) if m_top else 10
                date_clause_t, date_params = build_sql_date_filter(
                    temporal_spec,
                    date_col="COALESCE(t.transaction_date, SUBSTR(t.sms_timestamp, 1, 10))",
                )
                sql = (
                    "SELECT COALESCE(p.canonical_name, bi.normalized_name, bi.item_name) AS product_name, "
                    "ROUND(COALESCE(SUM(bi.line_price), 0), 2) AS total_spent, "
                    "COUNT(*) AS times_bought "
                    "FROM bill_items bi "
                    "JOIN transactions t ON bi.txn_id = t.txn_id "
                    "LEFT JOIN products p ON bi.product_id = p.product_id "
                    f"WHERE {date_clause_t} AND t.status = 'APPROVED' AND t.is_spend = 1 "
                    "AND COALESCE(bi.item_type, 'PRODUCT') = 'PRODUCT' "
                    "GROUP BY COALESCE(p.canonical_name, bi.normalized_name, bi.item_name) "
                    f"ORDER BY total_spent DESC LIMIT {top_n}"
                )
                self.last_model_used = "deterministic_sql_fastpath"
                self.last_role_used = "deterministic"
                self.last_generation_status = "deterministic"
                return sql, date_params, {"type": "top_products"}

        # 2. Ollama LLM Generation with explicit Asia/Kolkata date context
        schema_ctx = build_schema_context(temporal_spec=temporal_spec)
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
            self.last_model_used = str(res.get("model") or self.model_adapter.resolve_model(target_role))
            self.last_role_used = str(res.get("role") or target_role)
            self.last_fallback_used = bool(res.get("fallback_used", False))

            if not res.get("ok"):
                err_type = str(res.get("error_type") or "generation_failed")
                err_detail = str(res.get("error") or "Local AI model could not generate SQL for this question.")
                self.last_generation_status = "query_generation_failed"
                self.last_generation_error_type = err_type
                self.last_generation_error = (
                    f"Could not answer this query because AI SQL generation failed ({err_detail}). "
                    "No partial or unrelated results were returned."
                )
                return "", {}, {"type": "generation_failed", "error_type": err_type}

            raw_sql = _extract_sql_from_llm_output(str(res.get("content") or ""))
            if not raw_sql.strip():
                self.last_generation_status = "query_generation_failed"
                self.last_generation_error_type = "empty_sql"
                self.last_generation_error = (
                    "Local AI model returned an empty SQL response. "
                    "Please rephrase the question or verify the model is ready in Settings."
                )
                return "", {}, {"type": "generation_failed", "error_type": "empty_sql"}

            self.last_generation_status = "ai_generated"
            return raw_sql, {}, None
        except Exception as e:
            clean_exc = sanitize_sql_error(e)
            self.last_model_used = self.model_adapter.resolve_model(target_role)
            self.last_role_used = target_role
            self.last_fallback_used = False
            self.last_generation_status = "query_generation_failed"
            self.last_generation_error_type = "generation_failed"
            self.last_generation_error = (
                f"Could not answer this query because AI SQL generation failed ({clean_exc}). "
                "No partial or unrelated results were returned."
            )
            return "", {}, {"type": "generation_failed", "error_type": "generation_failed"}

    def _repair_sql_on_error(
        self,
        question: str,
        failed_sql: str,
        error_msg: str,
    ) -> Optional[str]:
        """Attempt one LLM SQL repair when SQLite rejects a column/table/syntax in AI-generated SQL."""
        if not self.model_adapter:
            return None
        target_role = classify_query_model_role(question or "")
        temporal_spec = parse_temporal_intent(question or "")
        schema_ctx = build_schema_context(temporal_spec=temporal_spec)
        repair_prompt = (
            f"{schema_ctx}\n\n"
            f"User Question: {question}\n\n"
            f"Previous SQLite query failed:\n{failed_sql}\n\n"
            f"SQLite error: {error_msg}\n\n"
            "Fix the SQL query strictly following the schema above "
            "(remember: `products` has `canonical_name` not `normalized_name`, and `bill_items` has NO `status` or `transaction_date` — join `transactions t ON bi.txn_id = t.txn_id`).\n"
            "Return ONLY the corrected SQLite SELECT or WITH query:"
        )
        try:
            res = self.model_adapter.chat_completion(
                messages=[{"role": "user", "content": repair_prompt}],
                role=target_role,
                temperature=0.0,
                think=False if target_role == "main_chat" else None,
                agent_name="agent_financial_insights",
                task_type="sql_error_repair",
            )
            if not res.get("ok"):
                return None
            repaired = _extract_sql_from_llm_output(str(res.get("content") or ""))
            return repaired.strip() or None
        except Exception:
            return None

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
        gen_status = self.last_generation_status

        if gen_status == "query_generation_failed":
            elapsed_ms = int((time.time() - t0) * 1000)
            gen_err = self.last_generation_error or "AI SQL generation failed."
            gen_err_type = self.last_generation_error_type or "generation_failed"
            self.query_repo.log_query(
                query_id=qid,
                user_question=question,
                model_name=actual_model,
                generated_sql="",
                execution_status="GENERATION_FAILED",
                execution_time_ms=elapsed_ms,
                result_count=0,
                error_message=gen_err,
            )
            return {
                "ok": False,
                "query_id": qid,
                "question": question,
                "generated_sql": "",
                "safe_sql": "",
                "model_used": actual_model,
                "model_role": self.last_role_used,
                "fallback_used": self.last_fallback_used,
                "sql_source": "none",
                "outcome": "query_generation_failed",
                "error": gen_err,
                "error_type": gen_err_type,
                "status": "GENERATION_FAILED",
                "df": pd.DataFrame(),
                "feedback": {
                    "case": "ERROR",
                    "error_type": gen_err_type,
                    "message": gen_err,
                },
            }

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
                "sql_source": gen_status,
                "outcome": "sql_validation_failed",
                "error": error_reason,
                "error_type": "sql_validation_failed",
                "status": "BLOCKED",
                "df": pd.DataFrame(),
                "feedback": {
                    "case": "ERROR",
                    "error_type": "sql_validation_failed",
                    "message": error_reason
                }
            }

        try:
            try:
                cols, rows = self.query_repo.execute_read_only_query(safe_sql, query_params)
            except Exception as first_err:
                err_low = str(first_err).lower()
                can_repair = (
                    gen_status == "ai_generated"
                    and any(k in err_low for k in ("no such column", "no such table", "ambiguous column", "syntax error"))
                )
                if not can_repair:
                    raise
                repaired_sql = self._repair_sql_on_error(question, safe_sql, str(first_err))
                if not repaired_sql:
                    raise
                rep_valid, rep_safe_sql, _ = self.validate_sql(repaired_sql)
                if not rep_valid:
                    raise
                safe_sql = rep_safe_sql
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

            outcome = "deterministic_sql" if gen_status == "deterministic" else "ai_generated_sql"
            return {
                "ok": True,
                "query_id": qid,
                "question": question,
                "generated_sql": safe_sql,
                "safe_sql": safe_sql,
                "model_used": actual_model,
                "model_role": self.last_role_used,
                "fallback_used": self.last_fallback_used,
                "sql_source": gen_status,
                "outcome": outcome,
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
                "sql_source": gen_status,
                "outcome": "sql_execution_failed",
                "error": clean_err,
                "error_type": "sql_execution_failed",
                "status": "ERROR",
                "df": pd.DataFrame(),
                "feedback": {
                    "case": "ERROR",
                    "error_type": "sql_execution_failed",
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

        if intent_meta and intent_meta.get("type") == "top_category_and_product" and not df.empty:
            parts = []
            for _, r in df.iterrows():
                parts.append(f"{r.get('metric', 'Result')}: {r.get('name', 'Unknown')} (₹{float(r.get('total_spent') or 0):,.2f})")
            return {
                "case": "GENERAL_RESULTS",
                "match_count": len(df),
                "total_spent": None,
                "message": " | ".join(parts),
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
        if "metric" in cols and "name" in cols:
            return {"type": "table"}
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
