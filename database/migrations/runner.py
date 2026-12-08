"""
Database Migration Runner
Applies sequential SQL or Python migrations in an ordered, idempotent fashion.
"""

import os
import sqlite3
from datetime import datetime, timezone
from typing import Optional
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


def _legacy_micro_to_unified(
    micro_cat: Optional[str],
    parent_txn_category: Optional[str],
    norm_to_cat: dict,
    for_bill_item: bool = False,
) -> tuple:
    """
    Map legacy micro_category strings into unified categories during migration 009.
    Returns (canonical_category_name, needs_uncertain_review).
    """
    from backend.core.categories import normalize_category_name

    norm = normalize_category_name(micro_cat)
    if not norm:
        return "Misc", False

    # Direct match if already valid in unified categories
    if norm in norm_to_cat and norm not in {"snacks", "fees"}:
        return norm_to_cat[norm][1], False

    if norm == "snacks":
        if for_bill_item and normalize_category_name(parent_txn_category) == "groceries":
            return norm_to_cat.get("groceries", ("cat_groceries", "Groceries"))[1], False
        return norm_to_cat.get("food", ("cat_food", "Food"))[1], False

    grocery_micros = {
        "dairy",
        "fruits & veg",
        "fruits and veg",
        "meat & seafood",
        "meat and seafood",
        "pantry",
        "bakery",
    }
    if norm in grocery_micros:
        return norm_to_cat.get("groceries", ("cat_groceries", "Groceries"))[1], False

    if norm == "dining":
        return norm_to_cat.get("food", ("cat_food", "Food"))[1], False

    if norm == "personal care":
        return norm_to_cat.get("personal / family", ("cat_personal_family", "Personal / Family"))[1], False

    if norm == "fees":
        return norm_to_cat.get("misc", ("cat_misc", "Misc"))[1], True

    if norm == "misc":
        return norm_to_cat.get("misc", ("cat_misc", "Misc"))[1], False

    return norm_to_cat.get("misc", ("cat_misc", "Misc"))[1], True


def _verify_and_backup_before_v9(conn: sqlite3.Connection) -> Optional[str]:
    """Create and verify a timestamped SQLite backup before running destructive v9 cleanup."""
    from pathlib import Path

    cur = conn.cursor()
    db_list = cur.execute("PRAGMA database_list;").fetchall()
    db_file = db_list[0][2] if db_list and len(db_list[0]) >= 3 else ""
    if not db_file or db_file == ":memory:" or not os.path.exists(db_file):
        return None
    if os.path.getsize(db_file) == 0:
        return None

    # Only create backup if legacy structures exist or tables contain rows
    has_data = False
    for tbl in ("transactions", "bill_items", "products", "budgets"):
        exists = cur.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name=?;", (tbl,)
        ).fetchone()
        if exists:
            cnt = cur.execute(f"SELECT COUNT(*) FROM {tbl};").fetchone()[0]
            if cnt > 0:
                has_data = True
                break
    if not has_data:
        return None

    backups_dir = Path(db_file).parent / "backups"
    backups_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
    backup_path = str(backups_dir / f"pre_v9_migration_{ts}.db")

    dst = sqlite3.connect(backup_path)
    try:
        conn.backup(dst)
        chk = dst.execute("PRAGMA integrity_check;").fetchone()
        if not chk or chk[0] != "ok":
            raise RuntimeError(f"Pre-migration backup failed integrity check: {chk}")
    finally:
        dst.close()
    return backup_path


def migration_009_unified_categories_and_overall_budget(conn: sqlite3.Connection):
    """
    Phase 2/3/4/7 Safe Idempotent Migration:
    1. Backup and verify existing SQLite DB before DDL/DML changes.
    2. Create authoritative `categories` and `monthly_budgets` tables and seed 10 defaults.
    3. Preserve any custom legacy category names used in existing data.
    4. Migrate transactions, receipts, category_rules, bill_items, products, product_aliases
       to unified `category` and `category_id` FK references (preserving verified edits and original_ai_json).
    5. Consolidate per-category `budgets` into `monthly_budgets`.
    6. Drop legacy `micro_category` columns/indexes and `budgets` table.
    7. Reconcile row counts and verify PRAGMA foreign_key_check + integrity_check.
    """
    from backend.core.categories import (
        clean_category_display_name,
        is_non_spend_category_marker,
        make_category_id,
        normalize_category_name,
        seed_default_categories_sqlite,
    )

    _verify_and_backup_before_v9(conn)

    cur = conn.cursor()
    now_iso = datetime.now(timezone.utc).isoformat()

    def _table_exists(tbl: str) -> bool:
        return bool(
            cur.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?;", (tbl,)
            ).fetchone()
        )

    def _table_cols(tbl: str) -> set:
        return {r[1] for r in cur.execute(f"PRAGMA table_info({tbl});").fetchall()}

    # Pre-migration counts for reconciliation
    tracked = ["transactions", "bill_items", "products", "product_aliases", "receipts"]
    pre_counts = {
        tbl: (cur.execute(f"SELECT COUNT(*) FROM {tbl};").fetchone()[0] if _table_exists(tbl) else 0)
        for tbl in tracked
    }

    # 1. Ensure authoritative categories and monthly_budgets tables exist
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS categories (
            category_id TEXT PRIMARY KEY,
            category_name TEXT NOT NULL,
            normalized_name TEXT UNIQUE NOT NULL,
            is_system INTEGER NOT NULL DEFAULT 0,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """
    )
    cur.execute("CREATE INDEX IF NOT EXISTS idx_categories_active ON categories(is_active);")

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS monthly_budgets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            month_key TEXT UNIQUE NOT NULL,
            budget_amount REAL NOT NULL,
            notes TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """
    )
    cur.execute("CREATE INDEX IF NOT EXISTS idx_monthly_budgets_month ON monthly_budgets(month_key);")

    seed_default_categories_sqlite(conn)

    def _refresh_cat_map() -> dict:
        rows = cur.execute("SELECT category_id, category_name, normalized_name FROM categories;").fetchall()
        return {r[2]: (r[0], r[1]) for r in rows}

    norm_to_cat = _refresh_cat_map()

    def _ensure_category(raw_name: Optional[str]) -> tuple:
        cleaned = clean_category_display_name(raw_name)
        if not cleaned or is_non_spend_category_marker(cleaned):
            return norm_to_cat["misc"]
        norm = normalize_category_name(cleaned)
        if norm in norm_to_cat:
            return norm_to_cat[norm]
        cid = make_category_id(cleaned)
        cur.execute(
            """
            INSERT OR IGNORE INTO categories
                (category_id, category_name, normalized_name, is_system, is_active, created_at, updated_at)
            VALUES (?, ?, ?, 0, 1, ?, ?);
            """,
            (cid, cleaned, norm, now_iso, now_iso),
        )
        norm_to_cat.update(_refresh_cat_map())
        return norm_to_cat[norm]

    # Seed any historical non-system category names referenced in transactions/receipts/rules
    if _table_exists("transactions"):
        for (cat_val,) in cur.execute(
            "SELECT DISTINCT category FROM transactions WHERE category IS NOT NULL AND TRIM(category) != '';"
        ).fetchall():
            if not is_non_spend_category_marker(cat_val):
                _ensure_category(cat_val)
    if _table_exists("receipts"):
        for (cat_val,) in cur.execute(
            "SELECT DISTINCT transaction_category FROM receipts WHERE transaction_category IS NOT NULL AND TRIM(transaction_category) != '';"
        ).fetchall():
            if not is_non_spend_category_marker(cat_val):
                _ensure_category(cat_val)
    if _table_exists("category_rules"):
        for (cat_val,) in cur.execute(
            "SELECT DISTINCT default_category FROM category_rules WHERE default_category IS NOT NULL AND TRIM(default_category) != '';"
        ).fetchall():
            if not is_non_spend_category_marker(cat_val):
                _ensure_category(cat_val)

    # 2. Ensure unified category & category_id columns exist on referencing tables
    if _table_exists("transactions"):
        t_cols = _table_cols("transactions")
        if "category_id" not in t_cols:
            cur.execute("ALTER TABLE transactions ADD COLUMN category_id TEXT REFERENCES categories(category_id) ON UPDATE CASCADE;")

    if _table_exists("bill_items"):
        bi_cols = _table_cols("bill_items")
        if "category" not in bi_cols:
            cur.execute("ALTER TABLE bill_items ADD COLUMN category TEXT;")
        if "category_id" not in bi_cols:
            cur.execute("ALTER TABLE bill_items ADD COLUMN category_id TEXT REFERENCES categories(category_id) ON UPDATE CASCADE;")

    if _table_exists("products"):
        p_cols = _table_cols("products")
        if "category" not in p_cols:
            cur.execute("ALTER TABLE products ADD COLUMN category TEXT;")
        if "category_id" not in p_cols:
            cur.execute("ALTER TABLE products ADD COLUMN category_id TEXT REFERENCES categories(category_id) ON UPDATE CASCADE;")

    if _table_exists("product_aliases"):
        pa_cols = _table_cols("product_aliases")
        if "category" not in pa_cols:
            cur.execute("ALTER TABLE product_aliases ADD COLUMN category TEXT;")
        if "category_id" not in pa_cols:
            cur.execute("ALTER TABLE product_aliases ADD COLUMN category_id TEXT REFERENCES categories(category_id) ON UPDATE CASCADE;")

    if _table_exists("category_rules"):
        cr_cols = _table_cols("category_rules")
        if "category_id" not in cr_cols:
            cur.execute("ALTER TABLE category_rules ADD COLUMN category_id TEXT REFERENCES categories(category_id) ON UPDATE CASCADE;")

    if _table_exists("receipts"):
        r_cols = _table_cols("receipts")
        if "category_id" not in r_cols:
            cur.execute("ALTER TABLE receipts ADD COLUMN category_id TEXT REFERENCES categories(category_id) ON UPDATE CASCADE;")

    # 3. Backfill transactions.category_id while preserving IGNORED / non-spend semantics
    txn_cat_map = {}
    if _table_exists("transactions"):
        for txn_id, cat_val, status_val, is_spend_val in cur.execute(
            "SELECT txn_id, category, status, is_spend FROM transactions;"
        ).fetchall():
            cleaned = clean_category_display_name(cat_val)
            if cleaned and not is_non_spend_category_marker(cleaned):
                cid, cname = _ensure_category(cleaned)
                cur.execute(
                    "UPDATE transactions SET category = ?, category_id = ? WHERE txn_id = ?;",
                    (cname, cid, txn_id),
                )
                txn_cat_map[txn_id] = cname
            elif str(status_val or "").upper() == "IGNORED" or int(is_spend_val or 0) == 0 or is_non_spend_category_marker(cleaned):
                cur.execute(
                    "UPDATE transactions SET category_id = NULL WHERE txn_id = ?;",
                    (txn_id,),
                )
                txn_cat_map[txn_id] = cleaned or ""
            else:
                cid, cname = norm_to_cat["misc"]
                cur.execute(
                    "UPDATE transactions SET category = ?, category_id = ? WHERE txn_id = ?;",
                    (cname, cid, txn_id),
                )
                txn_cat_map[txn_id] = cname

    # 4. Migrate bill_items micro_category -> category + category_id (preserving existing user choices)
    if _table_exists("bill_items"):
        bi_cols = _table_cols("bill_items")
        has_bi_micro = "micro_category" in bi_cols
        item_type_expr = "item_type" if "item_type" in bi_cols else "'PRODUCT'"
        verified_expr = "verified_by_user" if "verified_by_user" in bi_cols else "0"
        uncertain_expr = "uncertain_flag" if "uncertain_flag" in bi_cols else "0"
        select_sql = (
            "SELECT item_id, txn_id, category, "
            + ("micro_category" if has_bi_micro else "NULL")
            + f", {item_type_expr}, {verified_expr}, {uncertain_expr} FROM bill_items;"
        )
        for item_id, txn_id, cur_cat, micro_cat, item_type, verified, uncertain in cur.execute(select_sql).fetchall():
            cur_norm = normalize_category_name(cur_cat)
            if cur_cat and str(cur_cat).strip() and cur_norm in norm_to_cat:
                cid, cname = norm_to_cat[cur_norm]
                new_uncertain = int(uncertain or 0)
            elif has_bi_micro and micro_cat:
                mapped_name, mark_uncertain = _legacy_micro_to_unified(
                    micro_cat, txn_cat_map.get(txn_id), norm_to_cat, for_bill_item=True
                )
                cid, cname = _ensure_category(mapped_name)
                if mark_uncertain and str(item_type or "PRODUCT").upper() == "PRODUCT" and not verified:
                    new_uncertain = 1
                else:
                    new_uncertain = int(uncertain or 0)
            else:
                cid, cname = norm_to_cat["misc"]
                new_uncertain = int(uncertain or 0)

            if "uncertain_flag" in bi_cols:
                cur.execute(
                    "UPDATE bill_items SET category = ?, category_id = ?, uncertain_flag = ? WHERE item_id = ?;",
                    (cname, cid, new_uncertain, item_id),
                )
            else:
                cur.execute(
                    "UPDATE bill_items SET category = ?, category_id = ? WHERE item_id = ?;",
                    (cname, cid, item_id),
                )

    # 5. Migrate products and product_aliases micro_category -> category + category_id
    if _table_exists("products"):
        p_cols = _table_cols("products")
        has_p_micro = "micro_category" in p_cols
        select_p = (
            "SELECT product_id, category, "
            + ("micro_category" if has_p_micro else "NULL")
            + " FROM products;"
        )
        for pid, cur_cat, micro_cat in cur.execute(select_p).fetchall():
            cur_norm = normalize_category_name(cur_cat)
            if cur_cat and str(cur_cat).strip() and cur_norm in norm_to_cat:
                cid, cname = norm_to_cat[cur_norm]
            elif has_p_micro and micro_cat:
                mapped_name, _ = _legacy_micro_to_unified(micro_cat, None, norm_to_cat, for_bill_item=False)
                cid, cname = _ensure_category(mapped_name)
            else:
                cid, cname = norm_to_cat["misc"]
            cur.execute(
                "UPDATE products SET category = ?, category_id = ? WHERE product_id = ?;",
                (cname, cid, pid),
            )

    if _table_exists("product_aliases"):
        pa_cols = _table_cols("product_aliases")
        has_pa_micro = "micro_category" in pa_cols
        select_pa = (
            "SELECT id, category, "
            + ("micro_category" if has_pa_micro else "NULL")
            + " FROM product_aliases;"
        )
        for paid, cur_cat, micro_cat in cur.execute(select_pa).fetchall():
            cur_norm = normalize_category_name(cur_cat)
            if cur_cat and str(cur_cat).strip() and cur_norm in norm_to_cat:
                cid, cname = norm_to_cat[cur_norm]
            elif has_pa_micro and micro_cat:
                mapped_name, _ = _legacy_micro_to_unified(micro_cat, None, norm_to_cat, for_bill_item=False)
                cid, cname = _ensure_category(mapped_name)
            else:
                cid, cname = norm_to_cat["misc"]
            cur.execute(
                "UPDATE product_aliases SET category = ?, category_id = ? WHERE id = ?;",
                (cname, cid, paid),
            )

    # 6. Backfill category_rules and receipts category_id
    if _table_exists("category_rules"):
        for rid, def_cat in cur.execute("SELECT id, default_category FROM category_rules;").fetchall():
            if def_cat and not is_non_spend_category_marker(def_cat):
                cid, cname = _ensure_category(def_cat)
                cur.execute(
                    "UPDATE category_rules SET default_category = ?, category_id = ? WHERE id = ?;",
                    (cname, cid, rid),
                )

    if _table_exists("receipts"):
        for rcpt_id, tcat in cur.execute("SELECT receipt_id, transaction_category FROM receipts;").fetchall():
            if tcat and str(tcat).strip() and not is_non_spend_category_marker(tcat):
                cid, cname = _ensure_category(tcat)
                cur.execute(
                    "UPDATE receipts SET transaction_category = ?, category_id = ? WHERE receipt_id = ?;",
                    (cname, cid, rcpt_id),
                )
            else:
                cid, cname = norm_to_cat["misc"]
                cur.execute(
                    "UPDATE receipts SET transaction_category = ?, category_id = ? WHERE receipt_id = ?;",
                    (cname, cid, rcpt_id),
                )

    # 7. Consolidate legacy per-category budgets into monthly_budgets
    if _table_exists("budgets"):
        rows = cur.execute(
            """
            SELECT month_key, COALESCE(SUM(amount_limit), 0.0), MIN(created_at), MAX(updated_at)
            FROM budgets
            GROUP BY month_key;
            """
        ).fetchall()
        for mk, total_limit, c_at, u_at in rows:
            cur.execute(
                """
                INSERT OR IGNORE INTO monthly_budgets (month_key, budget_amount, notes, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?);
                """,
                (
                    mk,
                    round(float(total_limit or 0.0), 2),
                    "Migrated from legacy per-category budgets",
                    c_at or now_iso,
                    u_at or now_iso,
                ),
            )
        cur.execute("DROP INDEX IF EXISTS idx_budgets_month;")
        cur.execute("DROP INDEX IF EXISTS idx_budgets_category;")
        cur.execute("DROP TABLE IF EXISTS budgets;")

    # 8. Drop legacy micro_category indexes and columns, create unified indexes
    cur.execute("DROP INDEX IF EXISTS idx_items_category;")
    cur.execute("DROP INDEX IF EXISTS idx_products_micro_cat;")

    if _table_exists("bill_items") and "micro_category" in _table_cols("bill_items"):
        cur.execute("ALTER TABLE bill_items DROP COLUMN micro_category;")
    if _table_exists("products") and "micro_category" in _table_cols("products"):
        cur.execute("ALTER TABLE products DROP COLUMN micro_category;")
    if _table_exists("product_aliases") and "micro_category" in _table_cols("product_aliases"):
        cur.execute("ALTER TABLE product_aliases DROP COLUMN micro_category;")

    if _table_exists("bill_items"):
        cur.execute("CREATE INDEX IF NOT EXISTS idx_items_category ON bill_items(category);")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_items_category_id ON bill_items(category_id);")
    if _table_exists("products"):
        cur.execute("CREATE INDEX IF NOT EXISTS idx_products_category ON products(category);")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_products_category_id ON products(category_id);")
    if _table_exists("product_aliases"):
        cur.execute("CREATE INDEX IF NOT EXISTS idx_product_aliases_cat_id ON product_aliases(category_id);")
    if _table_exists("transactions"):
        cur.execute("CREATE INDEX IF NOT EXISTS idx_txns_category_id ON transactions(category_id);")

    # 9. Reconcile counts and check integrity + FKs
    for tbl in tracked:
        post_cnt = cur.execute(f"SELECT COUNT(*) FROM {tbl};").fetchone()[0] if _table_exists(tbl) else 0
        if post_cnt != pre_counts[tbl]:
            raise RuntimeError(
                f"Migration 009 row count mismatch for {tbl}: pre={pre_counts[tbl]}, post={post_cnt}"
            )

    fk_errors = cur.execute("PRAGMA foreign_key_check;").fetchall()
    if fk_errors:
        raise RuntimeError(f"Migration 009 foreign_key_check failed: {fk_errors[:5]}")

    integrity = cur.execute("PRAGMA integrity_check;").fetchone()
    if not integrity or integrity[0] != "ok":
        raise RuntimeError(f"Migration 009 integrity_check failed: {integrity}")


MIGRATIONS = [
    (1, "001_initial_schema", SCHEMA_SQL),
    (2, "002_monthly_history_details", migration_002_monthly_history_details),
    (3, "003_backup_drive_and_bills", migration_003_backup_drive_and_bills),
    (4, "004_budgets_and_app_settings", migration_004_budgets_and_app_settings),
    (5, "005_product_tracking_and_items", migration_005_product_tracking_and_items),
    (6, "006_complete_receipt_intelligence", migration_006_complete_receipt_intelligence),
    (7, "007_local_ai_ocr_and_product_embeddings", migration_007_local_ai_ocr_and_product_embeddings),
    (8, "008_ai_model_usage_logs", migration_008_ai_model_usage_logs),
    (9, "009_unified_categories_and_overall_budget", migration_009_unified_categories_and_overall_budget),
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
