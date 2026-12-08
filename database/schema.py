"""
SQLite Schema Definitions for Expense Tracker
Defines tables, constraints, default indexes, and migration primitives.
"""

SCHEMA_SQL = """
-- Schema Migrations Tracking
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    applied_at TEXT NOT NULL
);

-- 0. Authoritative Categories Master Table
CREATE TABLE IF NOT EXISTS categories (
    category_id TEXT PRIMARY KEY,
    category_name TEXT NOT NULL,
    normalized_name TEXT UNIQUE NOT NULL,
    is_system INTEGER NOT NULL DEFAULT 0,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_categories_active ON categories(is_active);

-- 1. Transactions Table
CREATE TABLE IF NOT EXISTS transactions (
    txn_id TEXT PRIMARY KEY,
    sms_timestamp TEXT,
    transaction_date TEXT,
    raw_sms TEXT,
    payment_mode TEXT,
    sms_amount REAL,
    final_amount REAL,
    merchant TEXT,
    bill_amount REAL,
    category TEXT,
    category_id TEXT REFERENCES categories(category_id) ON UPDATE CASCADE,
    description TEXT,
    user_note TEXT,
    bill_file_id TEXT,
    bill_link TEXT,
    is_spend INTEGER DEFAULT 1,
    parse_check TEXT,
    status TEXT DEFAULT 'WAITING_INPUT',
    telegram_msg_id TEXT,
    source TEXT DEFAULT 'android_sms',
    spreadsheet_id TEXT,
    month_key TEXT,
    created_at TEXT,
    updated_at TEXT,
    approved_at TEXT,
    rejected_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_txns_status ON transactions(status);
CREATE INDEX IF NOT EXISTS idx_txns_date ON transactions(transaction_date);
CREATE INDEX IF NOT EXISTS idx_txns_month ON transactions(month_key);
CREATE INDEX IF NOT EXISTS idx_txns_merchant ON transactions(merchant);
CREATE INDEX IF NOT EXISTS idx_txns_category ON transactions(category);
CREATE INDEX IF NOT EXISTS idx_txns_category_id ON transactions(category_id);

-- 2. Bill Items Table
CREATE TABLE IF NOT EXISTS bill_items (
    item_id TEXT PRIMARY KEY,
    txn_id TEXT NOT NULL REFERENCES transactions(txn_id) ON DELETE CASCADE,
    item_name TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'Misc',
    category_id TEXT REFERENCES categories(category_id) ON UPDATE CASCADE,
    quantity REAL DEFAULT 1.0,
    unit TEXT DEFAULT 'pcs',
    line_price REAL NOT NULL,
    bill_link TEXT,
    created_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_items_txn_id ON bill_items(txn_id);
CREATE INDEX IF NOT EXISTS idx_items_name ON bill_items(item_name);
CREATE INDEX IF NOT EXISTS idx_items_category ON bill_items(category);
CREATE INDEX IF NOT EXISTS idx_items_category_id ON bill_items(category_id);

-- 3. AI Extraction Logs Table
CREATE TABLE IF NOT EXISTS ai_extraction_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    txn_id TEXT NOT NULL,
    model_name TEXT NOT NULL,
    model_version TEXT,
    extraction_version TEXT DEFAULT 'v1',
    prompt_version TEXT DEFAULT 'v1',
    input_reference TEXT,
    input_payload TEXT,
    raw_response TEXT,
    structured_output TEXT,
    confidence_score REAL,
    execution_status TEXT NOT NULL,
    error_message TEXT,
    execution_time_ms INTEGER,
    token_usage TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ai_ext_txn_id ON ai_extraction_logs(txn_id);
CREATE INDEX IF NOT EXISTS idx_ai_ext_model ON ai_extraction_logs(model_name);
CREATE INDEX IF NOT EXISTS idx_ai_ext_status ON ai_extraction_logs(execution_status);

-- 4. AI Query Logs Table
CREATE TABLE IF NOT EXISTS ai_query_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    query_id TEXT UNIQUE NOT NULL,
    user_question TEXT NOT NULL,
    model_name TEXT,
    model_version TEXT,
    prompt_version TEXT DEFAULT 'v1',
    generated_sql TEXT,
    query_parameters TEXT,
    execution_status TEXT NOT NULL,
    execution_time_ms INTEGER,
    result_count INTEGER,
    result_snapshot TEXT,
    error_message TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ai_query_created ON ai_query_logs(created_at);
CREATE INDEX IF NOT EXISTS idx_ai_query_status ON ai_query_logs(execution_status);

-- 5. Approval History Table
CREATE TABLE IF NOT EXISTS approval_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    txn_id TEXT NOT NULL,
    previous_status TEXT,
    new_status TEXT NOT NULL,
    approval_action TEXT NOT NULL,
    comments TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_approval_txn_id ON approval_history(txn_id);

-- 6. Synchronization Logs Table
CREATE TABLE IF NOT EXISTS sync_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    txn_id TEXT,
    operation TEXT NOT NULL,
    direction TEXT NOT NULL,
    status TEXT NOT NULL,
    retry_count INTEGER DEFAULT 0,
    error_message TEXT,
    created_at TEXT NOT NULL,
    completed_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_sync_txn_id ON sync_logs(txn_id);

-- 7. Monthly Sheet History Table
CREATE TABLE IF NOT EXISTS monthly_sheet_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    month_key TEXT UNIQUE NOT NULL,
    active_spreadsheet_id TEXT NOT NULL,
    backup_spreadsheet_id TEXT,
    new_spreadsheet_id TEXT,
    sqlite_backup_path TEXT,
    pending_copied_count INTEGER DEFAULT 0,
    error_details TEXT,
    is_active INTEGER DEFAULT 0,
    rollover_status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    completed_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_monthly_sheet_month ON monthly_sheet_history(month_key);

-- 8. Category Rules Table
CREATE TABLE IF NOT EXISTS category_rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    keyword_or_vpa TEXT UNIQUE NOT NULL,
    default_category TEXT NOT NULL,
    category_id TEXT REFERENCES categories(category_id) ON UPDATE CASCADE,
    auto_ignore INTEGER DEFAULT 0,
    enabled INTEGER DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_cat_rules_kw ON category_rules(keyword_or_vpa);

-- 9. Overall Monthly Budgets Table
CREATE TABLE IF NOT EXISTS monthly_budgets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    month_key TEXT UNIQUE NOT NULL,
    budget_amount REAL NOT NULL,
    notes TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_monthly_budgets_month ON monthly_budgets(month_key);

-- 9. Application Logs Table
CREATE TABLE IF NOT EXISTS application_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_type TEXT NOT NULL,
    module TEXT NOT NULL,
    message TEXT NOT NULL,
    severity TEXT DEFAULT 'INFO',
    payload TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_app_logs_sev ON application_logs(severity);
CREATE INDEX IF NOT EXISTS idx_app_logs_mod ON application_logs(module);

-- 10. AI Model Usage Logs Table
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

CREATE INDEX IF NOT EXISTS idx_ai_usage_req_id ON ai_model_usage_logs(request_id);
CREATE INDEX IF NOT EXISTS idx_ai_usage_model ON ai_model_usage_logs(actual_model_name);
CREATE INDEX IF NOT EXISTS idx_ai_usage_agent ON ai_model_usage_logs(agent_name);
CREATE INDEX IF NOT EXISTS idx_ai_usage_role ON ai_model_usage_logs(model_role);
CREATE INDEX IF NOT EXISTS idx_ai_usage_completed ON ai_model_usage_logs(completed_at);
"""
