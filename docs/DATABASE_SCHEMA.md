# Database Schema & Migrations

**Engine:** SQLite 3 (WAL mode, `PRAGMA foreign_keys = ON`, synchronous `NORMAL`)  
**Default Path:** `data/expense_tracker.db` (configurable via `EXPENSE_DB_PATH`)  
**Current Schema Version:** `9` (`009_unified_categories_and_overall_budget`)

---

## Core Tables

### 1. `categories` (Authoritative Category Master)
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `category_id` | TEXT | `PRIMARY KEY` | System IDs (`cat_food`, ..., `cat_misc`) or generated `cat_<slug>_<hex>` |
| `category_name` | TEXT | `NOT NULL` | Display name |
| `normalized_name` | TEXT | `UNIQUE NOT NULL` | Case/whitespace-normalized uniqueness guard |
| `is_system` | INTEGER | `NOT NULL DEFAULT 0` | `1` for initial 10 default categories |
| `is_active` | INTEGER | `NOT NULL DEFAULT 1` | Inactive categories kept for historical reporting, omitted from new selections |
| `created_at` | TEXT | `NOT NULL` | ISO-8601 timestamp |
| `updated_at` | TEXT | `NOT NULL` | ISO-8601 timestamp |

### 2. `monthly_budgets` (Single Overall Monthly Expense Budget)
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | INTEGER | `PRIMARY KEY AUTOINCREMENT` | Row ID |
| `month_key` | TEXT | `UNIQUE NOT NULL` | Format `YYYY-MM` |
| `budget_amount` | REAL | `NOT NULL` | Overall monthly cap |
| `notes` | TEXT | Nullable | Optional user note |
| `created_at` | TEXT | `NOT NULL` | ISO-8601 timestamp |
| `updated_at` | TEXT | `NOT NULL` | ISO-8601 timestamp |

### 3. `transactions`
Stores incoming SMS alerts, manual expenses, and receipt-backed transactions.
- **Key columns**: `txn_id` (PK), `sms_timestamp`, `transaction_date`, `raw_sms`, `payment_mode`, `sms_amount`, `final_amount`, `merchant`, `bill_amount`, `category` (TEXT), `category_id` (TEXT FK -> `categories(category_id) ON UPDATE CASCADE`), `description`, `user_note`, `bill_file_id`, `bill_link`, `is_spend`, `parse_check`, `status`, `telegram_msg_id`, `source`, `spreadsheet_id`, `month_key`, `receipt_id`, `receipt_number`, `receipt_image_path`, `receipt_items_total`, `receipt_fees_total`, `receipt_discount_total`, `receipt_mismatch_amount`, `receipt_mismatch_flag`, `bank_name`, `masked_account`, `sms_txn_type`, `sms_txn_time`, `created_at`, `updated_at`, `approved_at`, `rejected_at`.
- Note: `IGNORED` non-spend rows preserve `is_spend=0` and nullable `category_id`.

### 4. `bill_items` (Receipt Line Items)
Stores every parsed product, fee, tax, discount, or adjustment row tied to a transaction.
- **Key columns**: `item_id` (PK), `txn_id` (FK -> `transactions(txn_id) ON DELETE CASCADE`), `item_name`, `original_description`, `normalized_name`, `product_id` (FK -> `products(product_id) ON DELETE SET NULL`), `brand`, `variant`, `pack_size`, `category` (TEXT NOT NULL DEFAULT `'Misc'`), `category_id` (TEXT FK -> `categories(category_id) ON UPDATE CASCADE`), `quantity`, `unit`, `normalized_quantity`, `normalized_unit`, `unit_price`, `original_amount`, `item_discount`, `item_tax`, `line_price`, `item_type`, `ai_confidence`, `extraction_source`, `uncertain_flag`, `verified_by_user`, `receipt_id`, `bill_link`, `match_confidence`, `match_reason`, `matching_candidates_json`, `created_at`, `updated_at`.

### 5. `products` & `product_aliases`
- `products`: `product_id` (PK), `canonical_name`, `variant`, `brand`, `category` (TEXT DEFAULT `'Misc'`), `category_id` (FK -> `categories(category_id)`), `default_unit`, `pack_size`, `needs_review`, `embedding_json`, `embedding_model`, `embedding_updated_at`, `created_at`, `updated_at`. Unique index on `(LOWER(canonical_name), LOWER(variant))`.
- `product_aliases`: `id` (PK), `alias_text`, `normalized_alias` (`UNIQUE`), `product_id` (FK -> `products(product_id) ON DELETE CASCADE`), `brand`, `variant`, `category`, `category_id` (FK -> `categories(category_id)`), `source`, `confidence`, `usage_count`, `created_at`, `updated_at`.

### 6. `receipts`
Stores two-step receipt review state with immutable AI extraction audit trail (`original_ai_json`) and confirmed edits (`confirmed_json`), `transaction_category`, `category_id` (FK -> `categories(category_id)`), reconciliation breakdown (`subtotal`, `cgst`, `sgst`, `igst`, `other_taxes`, `delivery_charge`, `handling_charge`, `packaging_charge`, `platform_fee`, `round_off`, `grand_total`, `amount_paid`, `balance_due`, `computed_expected_total`, `reconciliation_diff`), and OCR metadata (`ocr_status`, `ocr_json`, `field_sources_json`).

### 7. Supporting & Audit Tables
- `category_rules` (`keyword_or_vpa`, `default_category`, `category_id` FK -> `categories(category_id)`, `auto_ignore`, `enabled`)
- `app_settings` (`key`, `value`, `updated_at`)
- `ai_extraction_logs`, `ai_query_logs`, `ai_model_usage_logs`
- `approval_history`, `sync_logs`, `monthly_sheet_history`, `application_logs`, `schema_migrations`

---

## Migration History Highlights (`database/migrations/runner.py`)
- `001`–`008`: Initial schema, monthly rollover columns, backup/receipt paths, legacy category budgets + app settings, product tracking, complete receipt intelligence, OCR/embeddings, AI model usage logs.
- `009_unified_categories_and_overall_budget`:
  1. Takes an online `sqlite3.Connection.backup()` snapshot and runs `PRAGMA integrity_check` before modifying schema/data.
  2. Creates `categories` and `monthly_budgets`, seeds the 10 system categories, and preserves any custom legacy category names.
  3. Maps `bill_items.micro_category`, `products.micro_category`, and `product_aliases.micro_category` to unified categories (`Dairy`/`Fruits & Veg`/`Meat & Seafood`/`Pantry`/`Bakery` -> `Groceries`, `Dining` -> `Food`, `Personal Care` -> `Personal / Family`, `Snacks` -> context-aware `Groceries` or `Food`, `Fees` -> `Misc` with review flag when unverified `PRODUCT`), while preserving existing verified edits and `original_ai_json`.
  4. Consolidates legacy `budgets` by `month_key` (`SUM(amount_limit)`) into `monthly_budgets`, then drops `budgets` and legacy `micro_category` indexes/columns.
  5. Reconciles row counts across tracked tables and asserts empty `PRAGMA foreign_key_check` and `PRAGMA integrity_check = ok`.
