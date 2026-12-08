# Expense Tracker — Codebase Refactor Audit Report

**Audit Date:** 2026-12-08  
**Pre-Refactor DB Backup:** `data/backups/pre_refactor_backup_20261208.db` (737,280 bytes, `PRAGMA integrity_check = ok`)

---

## 1. Executive Summary

The repository implements an end-to-end personal expense tracking pipeline combining:
- Android SMS ingestion (MacroDroid -> Google Apps Script relay -> Google Sheets `Inbox Queue` / `Approved` + Telegram Bot interactive triage).
- Python background sync worker (`worker.py` -> `backend/workers/sync_worker.py` + `services/sync_service.py`) persisting transactions and extracted receipt line items to SQLite (`data/expense_tracker.db`).
- FastAPI REST backend (`backend/main.py` launched via `run.py`) serving a React 18 + TypeScript + Vite + Tailwind CSS v4 SPA (`frontend/`).
- Local Ollama / PaddleOCR multi-agent AI architecture (`backend/ai/` + `backend/ocr/` + `services/ai_query_service.py`).
- Monthly backup & rollover pipeline (`services/monthly_backup_service.py`, `services/monthly_rollover_service.py`, `services/monthly_backup_orchestrator.py`).

### Architectural Complexity Being Removed
1. **Two-tier category split (`TRANSACTION_CATEGORIES` vs `MICRO_CATEGORIES`)**: Hardcoded tuples in `backend/core/categories.py` and `frontend/src/lib/categories.ts` force transactions into 10 macro categories while forcing receipt items (`bill_items`) and normalized products (`products`, `product_aliases`) into a separate 10-value `micro_category` taxonomy (`Dairy`, `Fruits & Veg`, `Meat & Seafood`, `Snacks`, `Pantry`, `Bakery`, `Fees`, `Dining`, `Personal Care`, `Misc`). Users cannot add, rename, deactivate, or safely delete categories.
2. **Product default overriding receipt item category in analytics**: `backend/services/product_analytics_service.py` resolves analytics category via `(prod.micro_category if prod else None) or itm.micro_category`, causing product defaults to override explicit item-level categories.
3. **Per-category monthly budgets**: `budgets(id, month_key, category, amount_limit, created_at, updated_at)` and `BudgetsScreen.tsx` / `BudgetPlanningAgent` track individual limits per transaction category instead of a single overall monthly budget.
4. **Repository hygiene & test DB isolation defects**:
   - Zero-byte legacy `expenses.db` and 10 personal receipt images (`data/receipts/*`) are tracked in Git.
   - `tests/test_database_api.py`, `tests/test_fastapi_endpoints.py`, and `tests/test_multi_agent_system.py` instantiate `TestClient(app)` against the live `data/expense_tracker.db` without temporary DB isolation (observed mutating `budgets.updated_at` in `data/expense_tracker.db` during test runs).

---

## 2. Existing Implementation Inventory

### 2.1 Database State (`data/expense_tracker.db`, schema version 8)
| Table | Current Rows | Refactor Impact |
|---|---:|---|
| `transactions` | 69 | 40 `APPROVED` (`is_spend=1`), 29 `IGNORED` (`is_spend=0`, `category=''`). Add `category_id` FK -> `categories(category_id)`. |
| `bill_items` | 67 | Currently uses `micro_category` (`Fruits & Veg`: 21, `Misc`: 11, `Pantry`: 7, `Snacks`: 7, `Dairy`: 6, `Meat & Seafood`: 6, `Personal Care`: 4, `Fees`: 3, `Bakery`: 1, `Dining`: 1). Migrate to unified `category_id` + `category`, drop `micro_category`. |
| `products` | 65 | Uses `micro_category` across the same 10 microcategories. Migrate to unified default `category_id` + `category`, drop `micro_category`. |
| `product_aliases` | 65 | Uses `micro_category`. Migrate to unified `category_id` + `category`, drop `micro_category`. |
| `receipts` | 5 | `transaction_category` (`Groceries`, `Misc`), immutable `original_ai_json`, `confirmed_json`. Add `category_id` FK, preserve `original_ai_json`. |
| `budgets` | 9 | Nine per-category rows for `2026-11` totalling ₹40,000 (`Groceries`: 15000, `Food`: 5000, `Travel`: 4000, `Entertainment`: 3000, `Shopping`: 3000, `Health`: 3000, `Misc`: 3000, `Utilities`: 3000, `Bills & Subscriptions`: 1000). Consolidate into `monthly_budgets(id, month_key, budget_amount, notes, created_at, updated_at)`. |
| `category_rules` | 0 | Add `category_id` FK referencing `categories(category_id)` alongside `default_category`. |
| `app_settings` | 0 | Retained (currency, sheet/backup prefs, etc.). |
| `ai_extraction_logs` / `ai_query_logs` / `ai_model_usage_logs` / `approval_history` / `sync_logs` / `monthly_sheet_history` / `application_logs` | Present | Retained intact. |

### 2.2 References Found Across Codebase
Static scan identified:
- **Microcategory references across 44 files** (17 backend `.py` files, `worker.py`, 4 database `.py` files, 12 frontend `.ts`/`.tsx` files, 4 service `.py` files, 7 test files).
- **Budget references across 31 files** (`backend/ai/agents/budget_agent.py`, `conversational_agent.py`, `supervisor.py`, `backend/api/schemas/schemas.py`, `backend/api/v1/budgets.py`, `backend/models/models.py`, `backend/repositories/budget_repository.py`, `backend/services/budget_service.py`, `analytics_service.py`, `database/migrations/runner.py`, `database/repositories/query_repository.py`, frontend budget components, and 6 test files).

---

## 3. Files Affected by Refactoring

### 3.1 Database & Core Config
- `database/schema.py` — Add `categories` and `monthly_budgets` DDL; replace `micro_category` with `category_id` + `category` on `bill_items`, `products`, `product_aliases`; add `category_id` FK columns on `transactions`, `category_rules`, `receipts`.
- `database/migrations/runner.py` — Add idempotent **Migration 009** (`009_unified_categories_and_overall_budget`) with pre-migration verified backup, category seeding, transaction/receipt/rule backfill, context-aware `bill_items` & `products`/`product_aliases` microcategory mapping, `budgets` -> `monthly_budgets` aggregation, index/column cleanup, row reconciliation, and `PRAGMA foreign_key_check` + `integrity_check`.
- `backend/core/categories.py` — Remove `TRANSACTION_CATEGORIES`, `MICRO_CATEGORIES`, `resolve_ai_micro_category`, `validate_micro_category_strict`. Replace with unified `DEFAULT_CATEGORIES`, `normalize_category_name`, DB-backed category lookup/validation, and non-spend markers.
- `backend/models/models.py` & `backend/models/__init__.py` — Add `Category` and `MonthlyBudget` ORM models; update `Transaction`, `BillItem`, `Product`, `ProductAlias`, `CategoryRule`, `ReceiptRecord`; retire per-category `Budget`.

### 3.2 Backend Repositories, Services, APIs & Workers
- **New**: `backend/repositories/category_repository.py`, `backend/services/category_service.py`, `backend/api/v1/categories.py`.
- `backend/repositories/budget_repository.py`, `backend/services/budget_service.py`, `backend/api/v1/budgets.py` — Refactor to overall monthly budget CRUD (`GET /api/v1/budgets`, `POST /api/v1/budgets`, `GET /api/v1/budgets/history`), monthly trend, and strict exclusion rules.
- `backend/repositories/transaction_repository.py`, `backend/repositories/bill_item_repository.py`, `database/repositories/transaction_repository.py`, `database/repositories/bill_item_repository.py`, `database/repositories/query_repository.py` — Use unified `category` / `category_id`; allow readonly queries on `categories` and `monthly_budgets` while keeping internal tables blocked.
- `backend/services/analytics_service.py`, `backend/services/product_analytics_service.py`, `backend/services/product_service.py`, `backend/services/product_normalizer.py`, `backend/services/embedding_service.py`, `backend/services/receipt_service.py`, `backend/services/approval_service.py`, `backend/services/transaction_service.py` — Remove `micro_category`; assign unified category directly to receipt items (`bill_items`); use `item.category` (with fallback to product default only when item category is missing) in analytics; update merchant/product/monthly/dashboard aggregations.
- `backend/api/schemas/schemas.py`, `backend/main.py`, `backend/api/v1/transactions.py`, `inbox.py`, `receipts.py`, `products.py`, `settings.py`, `dashboard.py`, `database.py` — Mount `/api/v1/categories`, update DTO validation and endpoints to unified categories and overall monthly budget.
- `backend/workers/sync_worker.py`, `worker.py`, `services/sync_service.py`, `services/google_sheets_service.py`, `services/migration_service.py` — Preserve Two-Tab Google Sheets sync (`Inbox Queue`, `Approved`) and optional `Receipt Items` tab using unified `category`.

### 3.3 AI Agents & Query Service
- `backend/ai/contracts.py`, `backend/ai/supervisor.py` — Update contracts and routing.
- `backend/ai/agents/categorisation_agent.py` — Use active `categories` from DB; forbid auto-creating categories; fall back to `Misc`.
- `backend/ai/agents/receipt_agent.py` — Assign unified active `category` per item; remove `MICRO_CATEGORIES` and microcategory fields/prompts.
- `backend/ai/agents/budget_agent.py` — Refactor to deterministic overall monthly budget status, remaining amount, utilization %, and multi-month comparison from DB.
- `backend/ai/agents/insights_agent.py`, `backend/ai/agents/conversational_agent.py`, `services/ai_query_service.py` — Update SQL schema context, few-shot examples, and query fastpaths to `categories`, `monthly_budgets`, and unified `category`.

### 3.4 Frontend (`frontend/src/`)
- `types/index.ts`, `lib/api.ts`, `lib/categories.ts`, `App.tsx` — Unified `CategoryItem`, `OverallBudgetOverview`, category CRUD & overall budget API clients, remove all `micro_category` types/props.
- `components/layout/Sidebar.tsx`, `Header.tsx`, `MobileNav.tsx` — Add/integrate `Categories` navigation/management and overall Monthly Budget copy.
- **New**: `components/screens/CategoriesScreen.tsx` (or integrated Category Manager view) supporting list, add, rename, activate/deactivate, usage/spending view, and safe deletion with category reassignment.
- `components/screens/BudgetsScreen.tsx`, `DashboardScreen.tsx` — Replace per-category budget table/cards with overall Monthly Budget card (Budget, Spent, Remaining, Utilization %, progress bar, over-budget warning) and historical monthly budget vs actual trend chart/table.
- `components/screens/ProductsScreen.tsx`, `InboxScreen.tsx`, `ExpensesScreen.tsx`, `ReportsScreen.tsx`, `AssistantScreen.tsx`, `DatabaseScreen.tsx`, `SettingsScreen.tsx` & `components/modals/UploadReceiptModal.tsx`, `ReceiptDrawer.tsx`, `AddExpenseModal.tsx`, `EditExpenseModal.tsx` — Replace microcategory dropdowns/filters/charts with unified active category selectors; update SQL Studio sample queries.

---

## 4. Components to Remove vs. Retain

### 4.1 Code Symbols & Legacy Planning Artifacts to Remove
- **Backend category symbols**: `MICRO_CATEGORIES`, `resolve_ai_micro_category`, `validate_micro_category_strict`, `get_micro_categories`, `is_valid_transaction_category`, `is_valid_micro_category` in `backend/core/categories.py`.
- **Database columns / legacy tables**: `bill_items.micro_category`, `products.micro_category`, `product_aliases.micro_category`, per-category `budgets` table (migrated into `monthly_budgets`).
- **Frontend symbols**: `DEFAULT_MICRO_CATEGORIES` (`frontend/src/lib/categories.ts`), all `micro_category` fields/filters/badges/dropdowns, per-category `BudgetForm` / allocation breakdown UI.
- **Tracked runtime/sensitive artifacts in Git index**:
  - `expenses.db` (0-byte unreferenced SQLite placeholder in repo root — remove from repo & ignore in `.gitignore`).
  - `data/receipts/*` (10 personal JPEG files tracked in Git — untrack with `git rm --cached` while preserving files on disk; add `data/receipts/` and `data/restored_bills/` to `.gitignore`).
- **Legacy obsolete docs** (verified unreferenced by runtime code):
  - `flow.txt` (superseded by `README.md` and `docs/CURRENT_ARCHITECTURE.md`).
  - Legacy pre-migration planning docs in `docs/` (`MIGRATION_ROADMAP.md`, `PROPOSED_FOLDER_STRUCTURE.md`, `REPOSITORY_CLEANUP_REPORT.md`, `TARGET_ARCHITECTURE.md`, `TECHNICAL_DECISIONS.md`, `USER_EXPERIENCE_DESIGN.md`) — remove superseded planning snapshots or consolidate so only accurate docs (`CURRENT_ARCHITECTURE.md`, `DATABASE_SCHEMA.md`, `OPERATIONS.md`, `REFACTOR_AUDIT.md`, `AI_AGENT_ARCHITECTURE.md`, `LOCAL_AI_AND_OCR_SETUP.md`, `FEATURES_GUIDE.md`) remain.

### 4.2 Components Explicitly Retained
- **External Integrations**: Android MacroDroid -> `scripts/apps_script.js` relay, Telegram Bot interactive triage, Google Sheets **Two-Tab** (`Inbox Queue`, `Approved`) sync (`services/google_sheets_service.py`, `services/sync_service.py`, `services/active_sheet_manager.py`, `worker.py`).
- **Local OCR & AI Infrastructure**: `backend/ocr/` (PaddleOCR + PyMuPDF PDF processing), Ollama local model registry & health checks (`backend/ai/model_registry.py`, `ollama_health.py`), usage logger (`usage_logger.py`).
- **Product Intelligence**: Canonical `products` catalog, `product_aliases`, 6-tier fuzzy + embedding matcher (`embedding_service.py`, `product_normalizer.py`, `product_service.py`), unit normalization, unit price comparisons, merchant comparisons, historical product price trends (`product_analytics_service.py`).
- **Dual Repository Layer (verified both used)**: `backend/repositories/` (SQLAlchemy session-based repos used by FastAPI services) AND `database/repositories/` (raw `sqlite3` repos used by `sync_worker.py`, `migration_service.py`, `monthly_backup_service.py`, `readonly_sql_tool.py`, `ai_query_service.py`). Both layers are actively used and retained with updated category schemas.
- **Backup, Restore & Operations Scripts**: `services/monthly_backup_service.py`, `services/monthly_backup_orchestrator.py`, `services/monthly_rollover_service.py`, `scripts/monthly_backup_cli.py`, `scripts/restore_from_backup.py`, `scripts/clear_data.py`, `scripts/db_cli.py`, `scripts/check_imports.sh`, `scripts/setup_ocr_env.sh`, systemd unit templates (`scripts/expense-*.service`, `*.timer`).

### 4.3 Dependencies Check
- `requirements.txt` (15 packages): All packages (`ollama`, `pydantic`, `gspread`, `google-api-python-client`, `google-auth`, `Pillow`, `requests`, `pandas`, `fastapi`, `uvicorn`, `sqlalchemy`, `pymupdf`, `pypdf`, `python-multipart`, `psutil`) are actively imported. No unused Python dependencies to drop, and no new frameworks introduced.
- `frontend/package.json`: React 18, Lucide icons, Recharts, Tailwind CSS v4, Vite, TypeScript, oxlint — all actively used; no new UI dependencies needed.

---

## 5. Database Migration & Backward-Compatibility Requirements

1. **Mandatory Backup & Integrity Verification First**: Migration 009 must back up SQLite cleanly (`sqlite3.Connection.backup`) and run `PRAGMA integrity_check` before applying DDL/DML when migrating existing databases.
2. **Unified Category Table (`categories`)**:
   - Schema: `category_id` (TEXT PK), `category_name` (TEXT NOT NULL), `normalized_name` (TEXT UNIQUE NOT NULL), `is_system` (INTEGER DEFAULT 0), `is_active` (INTEGER DEFAULT 1), `created_at` (TEXT NOT NULL), `updated_at` (TEXT NOT NULL).
   - Seed 10 initial defaults (`is_system=1`): `Food`, `Groceries`, `Travel`, `Utilities`, `Shopping`, `Health`, `Entertainment`, `Bills & Subscriptions`, `Personal / Family`, `Misc`.
   - Ensure any non-empty legacy category string already referenced in `transactions`, `category_rules`, or `receipts` is also seeded as an active category if not already present so no historical record loses its association.
3. **Legacy Microcategory Mapping (Context-Aware & Lossless)**:
   - Preserve `bill_items` rows where a valid unified category is already present and `verified_by_user=1`.
   - Map `bill_items.micro_category`, `products.micro_category`, and `product_aliases.micro_category`:
     - `Dairy`, `Fruits & Veg`, `Meat & Seafood`, `Pantry`, `Bakery` -> `Groceries`
     - `Dining` -> `Food`
     - `Personal Care` -> `Personal / Family`
     - `Snacks` -> `Groceries` if parent transaction category is `Groceries`, else `Food` (products default to `Food`)
     - `Fees` -> `Misc` (flag unverified `PRODUCT` items with `uncertain_flag=1` for review)
     - `Misc` or unknown -> `Misc`
   - Preserve `receipts.original_ai_json` unmodified as historical extraction audit trail.
   - Drop indexes referencing `micro_category` (`idx_items_category`, `idx_products_micro_cat`) before dropping `micro_category` columns and create unified indexes (`idx_items_category`, `idx_products_category`, `idx_txns_category_id`).
4. **Budget Consolidation (`budgets` -> `monthly_budgets`)**:
   - Aggregate legacy per-category `budgets` by `month_key` (`SUM(amount_limit)`) into `monthly_budgets` (preserving existing ₹40,000 total for `2026-11`), then drop legacy `budgets`.
   - For historical months without rows, overall budget summary returns `budget_amount: 0.0` (unconfigured) cleanly.
5. **Reconciliation & Integrity Verification**:
   - Verify row counts of `transactions`, `bill_items`, `products`, `product_aliases`, `receipts` before and after migration match 1:1.
   - Verify `PRAGMA foreign_key_check` returns 0 violations and `PRAGMA integrity_check` returns `ok`.

---

## 6. Risks & Mitigations

| Risk | Mitigation |
|---|---|
| Test suite mutating production `data/expense_tracker.db` | Isolate `tests/test_database_api.py`, `tests/test_fastapi_endpoints.py`, `tests/test_multi_agent_system.py` with temp SQLite DBs via `EXPENSE_DB_PATH` / `app.dependency_overrides[get_db]`. |
| SQLite `DROP COLUMN micro_category` failing if indexes remain | Explicitly `DROP INDEX IF EXISTS idx_items_category` and `idx_products_micro_cat` before dropping columns. |
| Orphaning transactions or receipt items upon category deletion | Enforce server-side and DB-level reference check across `transactions`, `bill_items`, `products`, `product_aliases`, `category_rules`, `receipts`; require reassignment target category when references exist. |
| Over-counting or double-counting monthly budget spend | Filter strictly to `status = 'APPROVED'`, `is_spend = 1`, exclude refunds/credits/transfers/CC bill payments via category & non-spend checks, and sum `COALESCE(final_amount, bill_amount, sms_amount)` once per transaction. |
| Git history still holding previously committed DB/receipt binaries | Untracked live copies (`git rm --cached -r data/receipts`), removed `expenses.db`, updated `.gitignore`. Historical commits `0cd324c` ("changes") and `c1f903e` ("added OCR") still reference those paths in Git object history and require optional manual `git filter-repo` scrubbing by the repository owner. |
