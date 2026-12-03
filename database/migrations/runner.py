"""
Database Migration Runner
Applies sequential SQL or Python migrations in an ordered, idempotent fashion.
"""

import sqlite3
from datetime import datetime, timezone
from database.schema import SCHEMA_SQL

def migration_002_monthly_history_details(conn: sqlite3.Connection):
    """Adds sqlite_backup_path, pending_copied_count, error_details, is_active to monthly_sheet_history safely."""
    cur = conn.cursor()
    cur.execute("PRAGMA table_info(monthly_sheet_history);")
    existing_cols = {row[1] for row in cur.fetchall()}

    columns_to_add = [
        ("sqlite_backup_path", "TEXT"),
        ("pending_copied_count", "INTEGER DEFAULT 0"),
        ("error_details", "TEXT"),
        ("is_active", "INTEGER DEFAULT 0"),
    ]

    for col_name, col_type in columns_to_add:
        if col_name not in existing_cols:
            cur.execute(f"ALTER TABLE monthly_sheet_history ADD COLUMN {col_name} {col_type};")
    conn.commit()

def migration_003_backup_drive_and_bills(conn: sqlite3.Connection):
    """Adds bills_backup_path, bills_backup_drive_id, sqlite_backup_drive_id, backup_manifest to monthly_sheet_history safely."""
    cur = conn.cursor()
    cur.execute("PRAGMA table_info(monthly_sheet_history);")
    existing_cols = {row[1] for row in cur.fetchall()}

    columns_to_add = [
        ("bills_backup_path", "TEXT"),
        ("bills_backup_drive_id", "TEXT"),
        ("sqlite_backup_drive_id", "TEXT"),
        ("backup_manifest", "TEXT"),
    ]

    for col_name, col_type in columns_to_add:
        if col_name not in existing_cols:
            cur.execute(f"ALTER TABLE monthly_sheet_history ADD COLUMN {col_name} {col_type};")
    conn.commit()

def migration_004_budgets_and_app_settings(conn: sqlite3.Connection):
    """Non-destructively ensures budgets and app_settings tables exist."""
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS budgets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            month_key TEXT NOT NULL,
            category TEXT NOT NULL,
            amount_limit REAL NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
    """)
    cur.execute("CREATE INDEX IF NOT EXISTS idx_budgets_month ON budgets(month_key);")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_budgets_category ON budgets(category);")
    cur.execute("""
        CREATE TABLE IF NOT EXISTS app_settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
    """)
    conn.commit()


def migration_005_product_tracking_and_items(conn: sqlite3.Connection):
    """Non-destructively adds product master, product aliases, and extended receipt item/reconciliation columns."""
    cur = conn.cursor()

    # 1. Extend transactions with receipt reconciliation columns
    cur.execute("PRAGMA table_info(transactions);")
    txn_cols = {row[1] for row in cur.fetchall()}
    txn_additions = [
        ("receipt_items_total", "REAL"),
        ("receipt_fees_total", "REAL"),
        ("receipt_discount_total", "REAL"),
        ("receipt_mismatch_amount", "REAL"),
        ("receipt_mismatch_flag", "INTEGER DEFAULT 0"),
    ]
    for col_name, col_type in txn_additions:
        if col_name not in txn_cols:
            cur.execute(f"ALTER TABLE transactions ADD COLUMN {col_name} {col_type};")

    # 2. Extend bill_items with product normalization, brand, variant, unit price, and verification columns
    cur.execute("PRAGMA table_info(bill_items);")
    item_cols = {row[1] for row in cur.fetchall()}
    item_additions = [
        ("original_description", "TEXT"),
        ("normalized_name", "TEXT"),
        ("product_id", "TEXT"),
        ("brand", "TEXT"),
        ("variant", "TEXT"),
        ("normalized_quantity", "REAL"),
        ("normalized_unit", "TEXT"),
        ("unit_price", "REAL"),
        ("item_type", "TEXT DEFAULT 'PRODUCT'"),
        ("ai_confidence", "REAL"),
        ("verified_by_user", "INTEGER DEFAULT 0"),
        ("updated_at", "TEXT"),
    ]
    for col_name, col_type in item_additions:
        if col_name not in item_cols:
            cur.execute(f"ALTER TABLE bill_items ADD COLUMN {col_name} {col_type};")

    # 3. Products Master Table
    cur.execute("""
        CREATE TABLE IF NOT EXISTS products (
            product_id TEXT PRIMARY KEY,
            canonical_name TEXT NOT NULL,
            variant TEXT NOT NULL DEFAULT '',
            brand TEXT NOT NULL DEFAULT '',
            micro_category TEXT NOT NULL DEFAULT 'Misc',
            default_unit TEXT NOT NULL DEFAULT 'pcs',
            needs_review INTEGER DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
    """)

    # 4. Product Aliases & User Correction Memory Table
    cur.execute("""
        CREATE TABLE IF NOT EXISTS product_aliases (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            alias_text TEXT NOT NULL,
            normalized_alias TEXT UNIQUE NOT NULL,
            product_id TEXT NOT NULL REFERENCES products(product_id) ON DELETE CASCADE,
            brand TEXT,
            variant TEXT,
            micro_category TEXT,
            source TEXT DEFAULT 'system',
            confidence REAL DEFAULT 1.0,
            usage_count INTEGER DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
    """)

    cur.execute("CREATE INDEX IF NOT EXISTS idx_bill_items_product_id ON bill_items(product_id);")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_bill_items_norm_name ON bill_items(normalized_name);")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_bill_items_item_type ON bill_items(item_type);")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_products_name ON products(canonical_name);")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_products_micro_cat ON products(micro_category);")
    cur.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_products_name_variant ON products(LOWER(canonical_name), LOWER(variant));")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_product_aliases_norm ON product_aliases(normalized_alias);")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_product_aliases_pid ON product_aliases(product_id);")

    conn.commit()


def migration_006_complete_receipt_intelligence(conn: sqlite3.Connection):
    """Non-destructively adds receipts table and extended receipt/item discount, tax, and audit columns."""
    cur = conn.cursor()

    # 1. Extend transactions with receipt reference & stored local file path
    cur.execute("PRAGMA table_info(transactions);")
    txn_cols = {row[1] for row in cur.fetchall()}
    for col_name, col_type in [
        ("receipt_id", "TEXT"),
        ("receipt_number", "TEXT"),
        ("receipt_image_path", "TEXT"),
    ]:
        if col_name not in txn_cols:
            cur.execute(f"ALTER TABLE transactions ADD COLUMN {col_name} {col_type};")

    # 2. Extend bill_items with original_amount, item_discount, item_tax, extraction_source, uncertain_flag, receipt_id
    cur.execute("PRAGMA table_info(bill_items);")
    item_cols = {row[1] for row in cur.fetchall()}
    for col_name, col_type in [
        ("original_amount", "REAL"),
        ("item_discount", "REAL DEFAULT 0.0"),
        ("item_tax", "REAL"),
        ("extraction_source", "TEXT DEFAULT 'ai_receipt'"),
        ("uncertain_flag", "INTEGER DEFAULT 0"),
        ("receipt_id", "TEXT"),
    ]:
        if col_name not in item_cols:
            cur.execute(f"ALTER TABLE bill_items ADD COLUMN {col_name} {col_type};")

    # 3. Receipts master & immutable extraction audit trail
    cur.execute("""
        CREATE TABLE IF NOT EXISTS receipts (
            receipt_id TEXT PRIMARY KEY,
            txn_id TEXT REFERENCES transactions(txn_id) ON DELETE SET NULL,
            status TEXT NOT NULL DEFAULT 'EXTRACTED_PREVIEW',
            file_paths TEXT,
            original_filename TEXT,
            mime_type TEXT,
            content_hash TEXT,
            raw_extracted_text TEXT,
            original_ai_json TEXT,
            confirmed_json TEXT,
            merchant_name TEXT,
            merchant_address TEXT,
            receipt_number TEXT,
            invoice_date TEXT,
            invoice_time TEXT,
            gstin TEXT,
            payment_method TEXT,
            linked_account_or_card TEXT,
            transaction_category TEXT,
            subtotal REAL,
            total_discount REAL,
            taxable_amount REAL,
            cgst REAL,
            sgst REAL,
            igst REAL,
            other_taxes REAL,
            tax_inclusive INTEGER,
            delivery_charge REAL,
            handling_charge REAL,
            packaging_charge REAL,
            platform_fee REAL,
            other_charges REAL,
            round_off REAL,
            grand_total REAL,
            amount_paid REAL,
            balance_due REAL,
            discount_breakdown_json TEXT,
            item_discounts_total REAL DEFAULT 0.0,
            receipt_discounts_total REAL DEFAULT 0.0,
            computed_expected_total REAL,
            reconciliation_diff REAL,
            reconciliation_ok INTEGER DEFAULT 1,
            ai_confidence REAL,
            review_required INTEGER DEFAULT 0,
            flags_json TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            confirmed_at TEXT
        );
    """)

    cur.execute("CREATE INDEX IF NOT EXISTS idx_receipts_txn_id ON receipts(txn_id);")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_receipts_hash ON receipts(content_hash);")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_receipts_merchant_num ON receipts(merchant_name, receipt_number);")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_bill_items_receipt_id ON bill_items(receipt_id);")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_txns_receipt_id ON transactions(receipt_id);")
    conn.commit()


def _snapshot_table_counts(conn: sqlite3.Connection, tables: list[str]) -> dict[str, int]:
    cur = conn.cursor()
    counts = {}
    for tbl in tables:
        cur.execute(f"SELECT COUNT(*) FROM '{tbl}';")
        counts[tbl] = int(cur.fetchone()[0])
    return counts


def migration_007_local_ai_ocr_and_product_embeddings(conn: sqlite3.Connection):
    """
    Non-destructively adds:
    - products: pack_size, embedding_json, embedding_model, embedding_updated_at
    - bill_items: pack_size, match_confidence, match_reason, matching_candidates_json
    - receipts: ocr_status, ocr_json, field_sources_json, reconciliation_details_json
    - transactions: bank_name, masked_account, sms_txn_type, sms_txn_time
    Validates table row counts before and after migration.
    """
    tracked_tables = ["transactions", "bill_items", "receipts", "products", "product_aliases"]
    before_counts = _snapshot_table_counts(conn, tracked_tables)
    cur = conn.cursor()

    additions = {
        "products": [
            ("pack_size", "TEXT DEFAULT ''"),
            ("embedding_json", "TEXT"),
            ("embedding_model", "TEXT"),
            ("embedding_updated_at", "TEXT"),
        ],
        "bill_items": [
            ("pack_size", "TEXT"),
            ("match_confidence", "REAL"),
            ("match_reason", "TEXT"),
            ("matching_candidates_json", "TEXT"),
        ],
        "receipts": [
            ("ocr_status", "TEXT"),
            ("ocr_json", "TEXT"),
            ("field_sources_json", "TEXT"),
            ("reconciliation_details_json", "TEXT"),
        ],
        "transactions": [
            ("bank_name", "TEXT"),
            ("masked_account", "TEXT"),
            ("sms_txn_type", "TEXT"),
            ("sms_txn_time", "TEXT"),
        ],
    }

    for table_name, cols in additions.items():
        cur.execute(f"PRAGMA table_info({table_name});")
        existing = {row[1] for row in cur.fetchall()}
        for col_name, col_type in cols:
            if col_name not in existing:
                cur.execute(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_type};")

    conn.commit()
    after_counts = _snapshot_table_counts(conn, tracked_tables)
    if before_counts != after_counts:
        raise RuntimeError(f"Migration 007 row count mismatch: before={before_counts}, after={after_counts}")


def downgrade_007_local_ai_ocr_and_product_embeddings(conn: sqlite3.Connection):
    """Reversible rollback helper for migration 007 (SQLite >= 3.35 DROP COLUMN)."""
    cur = conn.cursor()
    removals = {
        "products": ["pack_size", "embedding_json", "embedding_model", "embedding_updated_at"],
        "bill_items": ["pack_size", "match_confidence", "match_reason", "matching_candidates_json"],
        "receipts": ["ocr_status", "ocr_json", "field_sources_json", "reconciliation_details_json"],
        "transactions": ["bank_name", "masked_account", "sms_txn_type", "sms_txn_time"],
    }
    for table_name, cols in removals.items():
        cur.execute(f"PRAGMA table_info({table_name});")
        existing = {row[1] for row in cur.fetchall()}
        for col_name in cols:
            if col_name in existing:
                cur.execute(f"ALTER TABLE {table_name} DROP COLUMN {col_name};")
    cur.execute("DELETE FROM schema_migrations WHERE version = 7;")
    conn.commit()


def migration_008_ai_model_usage_logs(conn: sqlite3.Connection):
    """Non-destructively creates ai_model_usage_logs table for central model observability."""
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS ai_model_usage_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            request_id TEXT NOT NULL,
            agent_name TEXT NOT NULL,
            model_role TEXT NOT NULL,
            actual_model_name TEXT NOT NULL,
            configured_model_name TEXT,
            task_type TEXT NOT NULL,
            requested_at TEXT NOT NULL,
            completed_at TEXT NOT NULL,
            duration_ms INTEGER NOT NULL,
            success INTEGER NOT NULL,
            error_category TEXT,
            error_message TEXT,
            retry_count INTEGER DEFAULT 0,
            input_tokens INTEGER,
            output_tokens INTEGER,
            fallback_used INTEGER DEFAULT 0
        );
    """)
    cur.execute("CREATE INDEX IF NOT EXISTS idx_ai_usage_req_id ON ai_model_usage_logs(request_id);")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_ai_usage_model ON ai_model_usage_logs(actual_model_name);")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_ai_usage_agent ON ai_model_usage_logs(agent_name);")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_ai_usage_role ON ai_model_usage_logs(model_role);")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_ai_usage_completed ON ai_model_usage_logs(completed_at);")
    conn.commit()


MIGRATIONS = [
    (1, "001_initial_schema", SCHEMA_SQL),
    (2, "002_monthly_history_details", migration_002_monthly_history_details),
    (3, "003_backup_drive_and_bills", migration_003_backup_drive_and_bills),
    (4, "004_budgets_and_app_settings", migration_004_budgets_and_app_settings),
    (5, "005_product_tracking_and_items", migration_005_product_tracking_and_items),
    (6, "006_complete_receipt_intelligence", migration_006_complete_receipt_intelligence),
    (7, "007_local_ai_ocr_and_product_embeddings", migration_007_local_ai_ocr_and_product_embeddings),
    (8, "008_ai_model_usage_logs", migration_008_ai_model_usage_logs),
]

def run_migrations(db_path: str):
    """Executes all pending migrations in order."""
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        cursor = conn.cursor()

        # Ensure schema_migrations exists
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                applied_at TEXT NOT NULL
            );
        """)
        conn.commit()

        # Get list of applied migrations
        cursor.execute("SELECT version FROM schema_migrations ORDER BY version ASC;")
        applied_versions = {row[0] for row in cursor.fetchall()}

        for version, name, script in MIGRATIONS:
            if version not in applied_versions:
                print(f"Applying migration {version}: {name}...")
                if callable(script):
                    script(conn)
                else:
                    cursor.executescript(script)
                cursor.execute(
                    "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?);",
                    (version, name, datetime.now(timezone.utc).isoformat())
                )
                conn.commit()
                print(f"Migration {version} applied successfully.")
    finally:
        conn.close()
