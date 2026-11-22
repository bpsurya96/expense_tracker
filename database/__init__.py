"""
Expense Tracker Database Package
Provides clean connection management, schema initialization, migrations, and repositories.
"""

from database.connection import get_db_connection, init_db, DB_PATH
from database.schema import SCHEMA_SQL

__all__ = ["get_db_connection", "init_db", "DB_PATH", "SCHEMA_SQL"]
