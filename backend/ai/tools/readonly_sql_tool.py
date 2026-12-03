"""
Controlled Read-Only SQL Tool
Single authoritative SQL safety validator and read-only executor.
Validates syntax, strips fences, parses CTE aliases, checks table allowlist,
blocks mutations/comments/multi-statements, enforces LIMIT 100, and sanitizes errors.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Optional, Set, Tuple, Union

from backend.core.config import settings
from database.connection import get_db_connection
from database.repositories.query_repository import ALLOWED_READONLY_TABLES, QueryRepository
from services.date_helper import get_ist_today

ALLOWED_TABLES: Set[str] = ALLOWED_READONLY_TABLES

FORBIDDEN_KEYWORDS = [
    r"\binsert\b",
    r"\bupdate\b",
    r"\bdelete\b",
    r"\bdrop\b",
    r"\balter\b",
    r"\btruncate\b",
    r"\bcreate\b",
    r"\battach\b",
    r"\bdetach\b",
    r"\bpragma\b",
    r"\bexec\b",
    r"\bexecute\b",
    r"\breplace\b",
    r"\bupsert\b",
    r"\bvacuum\b",
    r"\breindex\b",
    r"\bsavepoint\b",
    r"\brelease\b",
    r"\brollback\b",
    r"\bbegin\b",
    r"\bcommit\b",
    r"--",
    r"/\*",
    r"\breadfile\b",
    r"\bwritefile\b",
    r"\bedit\b",
    r"\bload_extension\b",
    r"\beval\b",
    r"\bfts3_tokenizer\b",
    r"\bsqlite_compileoption_get\b",
    r"\bsqlite_compileoption_used\b",
    r"\bsqlite_source_id\b",
    r"\bsqlite_version\b",
    r"\bsqlite_offset\b",
    r"\brandomblob\b",
    r"\bzeroblob\b",
    r"\brecursive\b",
]

_CTE_DEF_RE = re.compile(
    r"(?:\bwith(?:\s+recursive)?\s+|,\s*)([a-zA-Z_][a-zA-Z0-9_]*)\s*(?:\([^)]*\))?\s+as\s*\(",
    re.IGNORECASE,
)


def sanitize_sql_error(err: Union[str, Exception]) -> str:
    """
    Sanitizes SQL error messages returned to callers/frontend, stripping local
    file paths, usernames, SQLite internals, and raw security exception traces.
    """
    msg = str(err)
    msg = re.sub(r"/[a-zA-Z0-9_\-\./]+", "<internal_path>", msg)
    msg = re.sub(r"[a-zA-Z]:\\[a-zA-Z0-9_\-\.\\]+", "<internal_path>", msg)
    msg = re.sub(r"\b(?:bpsurya96|root|home|Users)\b", "user", msg, flags=re.IGNORECASE)
    if "not authorized" in msg.lower() or "authorizer" in msg.lower():
        return "Security policy violation: query accesses restricted tables, functions, or operations."
    if "interrupted" in msg.lower():
        return "Query execution timed out (maximum execution limit is 5.0 seconds)."
    return msg.strip()


def _extract_cte_names(sql_str: str) -> Set[str]:
    if not re.match(r"^\s*WITH\b", sql_str, re.IGNORECASE):
        return set()
    return {m.group(1).lower() for m in _CTE_DEF_RE.finditer(sql_str)}


def _extract_referenced_tables(sql_str: str) -> Set[str]:
    tables: Set[str] = set()
    for match in re.finditer(
        r"\b(?:from|join)\s+['\"`\[]?([a-zA-Z_][a-zA-Z0-9_]*)['\"`\]]?",
        sql_str,
        re.IGNORECASE,
    ):
        tables.add(match.group(1).lower())

    # Catch comma-separated tables in FROM clause: e.g. FROM transactions, sqlite_master
    for from_clause in re.finditer(
        r"\bfrom\s+((?:['\"`\[]?[a-zA-Z_][a-zA-Z0-9_]*['\"`\]]?(?:\s+(?:as\s+)?[a-zA-Z_][a-zA-Z0-9_]*)?\s*,\s*)+['\"`\[]?[a-zA-Z_][a-zA-Z0-9_]*['\"`\]]?)",
        sql_str,
        re.IGNORECASE,
    ):
        for part in from_clause.group(1).split(","):
            tok = part.strip().lstrip("`\"'[").split()[0].rstrip("`\"']")
            if tok:
                tables.add(tok.lower())

    # Catch comma-joined tables following a parenthesized subquery in FROM: e.g. FROM (SELECT ...) s, app_settings
    for post_paren in re.finditer(
        r"\bfrom\s*\([^)]*\)\s*(?:(?:as\s+)?[a-zA-Z_][a-zA-Z0-9_]*)?\s*,\s*['\"`\[]?([a-zA-Z_][a-zA-Z0-9_]*)['\"`\]]?",
        sql_str,
        re.IGNORECASE,
    ):
        tables.add(post_paren.group(1).lower())
    return tables


def validate_readonly_sql(
    sql_str: str,
    normalize_date_hallucinations: bool = True,
    max_limit: int = 100,
) -> Tuple[bool, str, str]:
    """
    Authoritative validator ensuring SQL is a single read-only SELECT/WITH query
    against the explicit table allowlist with enforced LIMIT.
    """
    if not sql_str or not sql_str.strip():
        return False, "", "Empty SQL query."

    clean_sql = re.sub(r"^```(?:sql)?", "", sql_str.strip(), flags=re.IGNORECASE)
    clean_sql = re.sub(r"```$", "", clean_sql.strip()).strip()

    if re.search(r"--", clean_sql) or re.search(r"/\*", clean_sql):
        return False, clean_sql, "Disallowed SQL syntax: comments (-- or /* */) are not permitted."

    stripped_semicolon = clean_sql.rstrip().rstrip(";")
    if ";" in stripped_semicolon:
        return (
            False,
            clean_sql,
            "Disallowed SQL keyword or syntax detected matching security rule: multiple statements (;) are not permitted.",
        )
    clean_sql = stripped_semicolon

    if normalize_date_hallucinations and re.search(
        r"sms_timestamp\s+LIKE\s+['\"]%T%['\"]", clean_sql, re.IGNORECASE
    ):
        today_str = get_ist_today()
        clean_sql = re.sub(
            r"sms_timestamp\s+LIKE\s+['\"]%T%['\"]",
            f"COALESCE(transaction_date, SUBSTR(sms_timestamp, 1, 10)) = '{today_str}'",
            clean_sql,
            flags=re.IGNORECASE,
        )

    if not re.match(r"^\s*(?:SELECT|WITH)\b", clean_sql, re.IGNORECASE):
        return False, clean_sql, "Only SELECT or WITH (Common Table Expression) queries are permitted."

    lowered = clean_sql.lower()
    for pat in FORBIDDEN_KEYWORDS:
        if re.search(pat, lowered):
            return False, clean_sql, f"Disallowed SQL keyword or syntax detected matching security rule '{pat}'."

    cte_names = _extract_cte_names(clean_sql)
    tables_found = _extract_referenced_tables(clean_sql)
    for t in tables_found:
        if t in cte_names:
            continue
        if t not in ALLOWED_TABLES:
            return (
                False,
                clean_sql,
                f"Access to table '{t}' is restricted. Only {sorted(list(ALLOWED_TABLES))} may be queried.",
            )

    limit_match = re.search(r"\blimit\s+(\d+)", clean_sql, re.IGNORECASE)
    if limit_match:
        val = int(limit_match.group(1))
        if val > max_limit:
            clean_sql = re.sub(r"\blimit\s+\d+", f"LIMIT {max_limit}", clean_sql, flags=re.IGNORECASE)
    else:
        clean_sql += f" LIMIT {max_limit}"

    return True, clean_sql, ""


class ReadOnlySQLTool:
    name: str = "readonly_sql"
    description: str = "Executes strictly read-only SELECT/WITH queries against allowlisted expense tables."

    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path or settings.DB_PATH

    def validate_sql(
        self,
        sql_str: str,
        normalize_date_hallucinations: bool = True,
    ) -> Tuple[bool, str, str]:
        return validate_readonly_sql(
            sql_str,
            normalize_date_hallucinations=normalize_date_hallucinations,
        )

    def execute(
        self,
        sql_str: str,
        params: Union[tuple, Dict[str, Any]] = (),
        max_rows: int = 100,
    ) -> Dict[str, Any]:
        is_valid, safe_sql, error_msg = self.validate_sql(sql_str)
        if not is_valid:
            return {"ok": False, "error": error_msg, "rows": [], "columns": [], "safe_sql": ""}

        conn = get_db_connection(self.db_path)
        try:
            q_repo = QueryRepository(conn, db_path=self.db_path)
            cols, rows = q_repo.execute_read_only_query(safe_sql, params=params, max_rows=max_rows)
            return {
                "ok": True,
                "safe_sql": safe_sql,
                "columns": cols,
                "rows": rows,
                "result_count": len(rows),
            }
        except Exception as exc:
            return {"ok": False, "error": sanitize_sql_error(exc), "rows": [], "columns": [], "safe_sql": safe_sql}
        finally:
            conn.close()
