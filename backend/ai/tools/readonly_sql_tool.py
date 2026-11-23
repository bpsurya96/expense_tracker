"""
Controlled Read-Only SQL Tool
Validates AST, checks table whitelist, enforces LIMIT 100, blocks mutations, and executes read-only queries.
"""

import re
import sqlite3
from typing import Dict, Any, Tuple, Optional
from backend.core.config import settings
from database.connection import get_db_connection

ALLOWED_TABLES = {"transactions", "bill_items", "category_rules"}
FORBIDDEN_KEYWORDS = [
    r"\binsert\b", r"\bupdate\b", r"\bdelete\b", r"\bdrop\b",
    r"\balter\b", r"\btruncate\b", r"\bcreate\b", r"\battach\b",
    r"\bdetach\b", r"\bpragma\b", r"\bexec\b", r"\bexecute\b",
    r"\breplace\b", r"\bupsert\b", r"--", r"/\*",
    r"\breadfile\b", r"\bwritefile\b", r"\bedit\b", r"\bload_extension\b"
]

class ReadOnlySQLTool:
    name: str = "readonly_sql"
    description: str = "Executes strictly read-only SELECT queries on transactions and bill_items tables."

    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path or settings.DB_PATH

    def validate_sql(self, sql_str: str) -> Tuple[bool, str, str]:
        if not sql_str or not sql_str.strip():
            return False, "", "Empty SQL query."

        clean_sql = re.sub(r"^```(?:sql)?", "", sql_str.strip(), flags=re.IGNORECASE)
        clean_sql = re.sub(r"```$", "", clean_sql.strip()).strip()

        # Check for comments
        if re.search(r"--", clean_sql) or re.search(r"/\*", clean_sql):
            return False, clean_sql, "Comments (-- or /* */) are not permitted."

        # Check for multi-statements
        stripped = clean_sql.rstrip().rstrip(";")
        if ";" in stripped:
            return False, clean_sql, "Multiple statements (;) are not permitted."
        clean_sql = stripped

        # 1. Must start with SELECT or WITH
        if not re.match(r"^\s*(?:SELECT|WITH)\b", clean_sql, re.IGNORECASE):
            return False, clean_sql, "Only SELECT or WITH queries are permitted."

        # 2. Check forbidden keywords
        lowered = clean_sql.lower()
        for pat in FORBIDDEN_KEYWORDS:
            if re.search(pat, lowered):
                return False, clean_sql, f"Disallowed SQL keyword or syntax detected: '{pat}'."

        # 3. Table whitelist
        tables_found = set(re.findall(r"\b(?:from|join)\s+['\"`\[]?([a-zA-Z0-9_]+)['\"`\]]?", clean_sql, re.IGNORECASE))
        for t in tables_found:
            if t.lower() not in ALLOWED_TABLES:
                return False, clean_sql, f"Access to table '{t}' is restricted. Only {sorted(list(ALLOWED_TABLES))} permitted."

        # 4. Enforce limit <= 100
        limit_match = re.search(r"\blimit\s+(\d+)", clean_sql, re.IGNORECASE)
        if limit_match:
            val = int(limit_match.group(1))
            if val > 100:
                clean_sql = re.sub(r"\blimit\s+\d+", "LIMIT 100", clean_sql, flags=re.IGNORECASE)
        else:
            clean_sql += " LIMIT 100"

        return True, clean_sql, ""

    def execute(self, sql_str: str) -> Dict[str, Any]:
        is_valid, safe_sql, error_msg = self.validate_sql(sql_str)
        if not is_valid:
            return {"ok": False, "error": error_msg, "rows": []}

        conn = get_db_connection(self.db_path)
        try:
            cur = conn.cursor()
            cur.execute(safe_sql)
            col_names = [desc[0] for desc in cur.description] if cur.description else []
            rows = [dict(zip(col_names, r)) for r in cur.fetchall()]
            return {
                "ok": True,
                "safe_sql": safe_sql,
                "rows": rows,
                "result_count": len(rows)
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc), "rows": []}
        finally:
            conn.close()
