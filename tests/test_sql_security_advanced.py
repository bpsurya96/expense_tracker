"""
Unit Tests for Advanced AI SQL Security, Authorizer Protections, and Error Sanitization
"""

import os
import sys
import unittest
import tempfile
import sqlite3
from pathlib import Path

# Add project root to sys.path
repo_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(repo_root))

from database.connection import get_db_connection, init_db
from database.repositories.query_repository import QueryRepository
from services.ai_query_service import AIQueryService, sanitize_error_message

class TestSQLSecurityAdvanced(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test_sql_sec.db")
        init_db(self.db_path)
        self.conn = get_db_connection(self.db_path)
        self.query_repo = QueryRepository(self.conn, db_path=self.db_path)
        self.ai_svc = AIQueryService(db_path=self.db_path)

    def tearDown(self):
        self.query_repo.conn.close()
        self.ai_svc.close()
        self.temp_dir.cleanup()

    def test_engine_level_authorizer_blocks_schema_migrations_and_logs(self):
        """Verifies SQLite engine-level authorizer rejects queries against internal/sensitive tables."""
        sensitive_tables = [
            "schema_migrations", "application_logs", "ai_query_logs",
            "sync_logs", "monthly_sheet_history"
        ]
        for tbl in sensitive_tables:
            with self.assertRaises(sqlite3.DatabaseError):
                self.query_repo.execute_read_only_query(f"SELECT * FROM {tbl};")

    def test_engine_level_authorizer_blocks_dangerous_functions(self):
        """Verifies SQLite authorizer blocks dangerous extension/system functions."""
        dangerous_calls = [
            "SELECT readfile('foo');",
            "SELECT load_extension('foo');"
        ]
        for query in dangerous_calls:
            with self.assertRaises(sqlite3.DatabaseError):
                self.query_repo.execute_read_only_query(query)

    def test_engine_level_authorizer_blocks_mutation(self):
        """Verifies INSERT/UPDATE/DELETE/DROP fail at the SQLite authorizer level."""
        mutations = [
            "INSERT INTO transactions (txn_id) VALUES ('hack');",
            "UPDATE transactions SET merchant = 'hacked';",
            "DELETE FROM transactions;",
            "DROP TABLE transactions;"
        ]
        for sql in mutations:
            with self.assertRaises(sqlite3.DatabaseError):
                self.query_repo.execute_read_only_query(sql)

    def test_validation_blocks_comments(self):
        """Verifies that SQL comments are rejected."""
        comment_queries = [
            "SELECT * FROM transactions -- comment at end",
            "SELECT * /* inline comment */ FROM transactions"
        ]
        for q in comment_queries:
            is_valid, _, reason = self.ai_svc.validate_sql(q)
            self.assertFalse(is_valid)
            self.assertIn("comments", reason.lower())

    def test_validation_blocks_multi_statements(self):
        """Verifies multiple statements separated by semicolon are blocked."""
        multi_q = "SELECT 1; SELECT * FROM transactions;"
        is_valid, _, reason = self.ai_svc.validate_sql(multi_q)
        self.assertFalse(is_valid)
        self.assertIn("multiple statements", reason.lower())

    def test_validation_blocks_cte_mutation_bypass(self):
        """Verifies CTE queries attempting mutation are rejected."""
        cte_hack = "WITH cte AS (SELECT * FROM transactions) DELETE FROM transactions;"
        is_valid, _, reason = self.ai_svc.validate_sql(cte_hack)
        self.assertFalse(is_valid)

    def test_validation_blocks_quoted_unauthorized_tables(self):
        """Verifies quoted or bracketed unauthorized table names are caught."""
        quoted_attempts = [
            'SELECT * FROM "schema_migrations"',
            'SELECT * FROM `application_logs`',
            'SELECT * FROM [sync_logs]'
        ]
        for q in quoted_attempts:
            is_valid, _, reason = self.ai_svc.validate_sql(q)
            self.assertFalse(is_valid, f"Should reject {q}")

    def test_limit_enforcement_caps_large_limits(self):
        """Verifies LIMIT > 100 is automatically capped to 100."""
        q = "SELECT * FROM transactions LIMIT 500;"
        is_valid, safe_sql, _ = self.ai_svc.validate_sql(q)
        self.assertTrue(is_valid)
        self.assertIn("LIMIT 100", safe_sql)
        self.assertNotIn("LIMIT 500", safe_sql)

    def test_error_message_sanitization(self):
        """Verifies internal filesystem paths and usernames are stripped from error messages."""
        raw_error = "OperationalError: unable to open database file at /home/bpsurya96/projects/Expense_tracker/data/test.db"
        clean = sanitize_error_message(raw_error)
        self.assertNotIn("/home/bpsurya96", clean)
        self.assertNotIn("bpsurya96", clean)
        self.assertIn("<internal_path>", clean)

if __name__ == "__main__":
    unittest.main()
