# Current Architecture Assessment: Expense Tracker (ezExpense)

## Executive Summary

The existing Expense Tracker is a hybrid, automated personal finance platform connecting Android bank SMS ingestion, Google Apps Script webhooks, Telegram interactive cards, local role-based Ollama AI (via `ModelAdapter` and `ModelRegistry`), permanent SQLite storage, two-tab Google Sheets operational relay, and a decoupled FastAPI + React web application.

This document presents a comprehensive, read-only architectural evaluation of the current system, mapping all components, dependencies, data flows, reusable modules, and critical bottlenecks.

---

## 1. System Dependency Map

The diagram below illustrates how all components in the existing architecture communicate:

```mermaid
flowchart TD
    subgraph Ingestion["1. Mobile & Cloud Ingestion"]
        Android["Android Device (MacroDroid)"] -->|"HTTP POST (JSON + SMS_SECRET)"| GAS["Google Apps Script Web App\n(scripts/apps_script.js)"]
        GAS -->|"Append 'WAITING_INPUT'"| GSheetInbox["Google Sheet: 'Inbox Queue'"]
        GAS -->|"Send Alert & Prompt"| TelegramBot["Telegram Bot API\n(User Chat)"]
        UserTelegram["User Mobile / Telegram"] -->|"Send Receipt Photo / Note"| TelegramBot
        TelegramBot -->|"Webhook Callback"| GAS
        GAS -->|"Upload Receipt Image"| GDriveInbox["Google Drive: 'Bills/Inbox'"]
        GAS -->|"Update Status: 'READY_FOR_AI'"| GSheetInbox
    end

    subgraph Worker["2. Local Python Worker (worker.py)"]
        PCPoll["Polling Loop (Every 180s)"] -->|"gspread: Read 'READY_FOR_AI'"| GSheetInbox
        PCPoll -->|"Lock: 'PROCESSING'"| GSheetInbox
        PCPoll -->|"Download & Resize (1280x1280)"| GDriveInbox
        PCPoll -->|"File Image: Bills/YYYY/MM/Week/"| GDriveBills["Google Drive: Hierarchical Bills"]
        PCPoll -->|"Inference Request (Ollama)"| OllamaLocal["Ollama Service (localhost:11434)\nRoles: fast_classifier / vision"]
        PCPoll -->|"Check Keywords / VPA"| SQLiteRules["SQLite: category_rules"]
        PCPoll -->|"Write AI Results & Line Items"| SQLiteDB[("SQLite Database\n(data/expense_tracker.db)")]
        PCPoll -->|"Update 'PENDING_APPROVAL'"| GSheetInbox
        PCPoll -->|"Trigger Catch-up Digest"| GAS
    end

    subgraph Approval["3. Approval Workflow"]
        GAS -->|"Send Telegram Review Card"| TelegramBot
        UserTelegram -->|"Click [✅ Add Spend] / Edit"| TelegramBot
        TelegramBot -->|"Callback Query"| GAS
        GAS -->|"Copy Row"| GSheetApproved["Google Sheet: 'Approved'"]
        GAS -->|"Update Status: 'APPROVED'"| GSheetInbox
        PCPoll -->|"Reconcile Approved Items"| GSheetApproved
        PCPoll -->|"Update status = 'APPROVED'"| SQLiteDB
    end

    subgraph Analytics["4. Streamlit UI (app.py)"]
        StreamlitApp["Streamlit Frontend Hub\n(app.py)"] -->|"Direct SQL via pandas"| SQLiteDB
        StreamlitApp -->|"gspread / GoogleSheetsService"| GSheetInbox
        StreamlitApp -->|"AI Queries (NL-to-SQL)"| OllamaLocal
        StreamlitApp -->|"Monthly Management & Backup"| BackupService["Monthly Backup Orchestrator\n(services/monthly_backup_service.py)"]
    end

    subgraph BackupSystem["5. Backup & Archival Engine"]
        BackupService -->|"Make Copy Spreadsheet"| GDriveBackups["Google Drive: Backups Folder"]
        BackupService -->|"Save JSON Snapshot"| LocalBackups["Local Disk: data/backups/*.json"]
        BackupService -->|"Online conn.backup() + SHA256"| LocalDBBackup["Local Disk: data/backups/*.db"]
        BackupService -->|"ZIP Archive + manifest.json"| GDriveZip["Google Drive: Bills_Archive_*.zip"]
        BackupService -->|"Safe Clear (Preserve Pending)"| GSheetApproved
        BackupService -->|"Send Summary Card"| TelegramBot
    end
```

---

## 2. Component-by-Component Assessment

### 2.1 Frontend & User Interface (`app.py`, `streamlit_pages/`)

| File / Component | Purpose | Current Implementation | Technical Limitations |
| :--- | :--- | :--- | :--- |
| **`app.py`** (964 lines) | Visual Analytics Hub | Monolithic Streamlit script. Direct SQLite data loading, date grouping, KPIs, Plotly treemaps, progress bars, and calendar heatmaps. | • Complete page reruns on any widget interaction.<br>• Heavy CSS injection (`<style>` blocks) to force light mode and fight dark-mode browser overrides.<br>• No responsive mobile navigation or drawer.<br>• Zero support for manual transaction creation, editing, or deletion.<br>• Synchronous execution blocks when running queries. |
| **`streamlit_pages/ai_insights.py`** (313 lines) | AI Query & Extraction Explorer | Tabs for NL Query, Extraction Logs audit, and Query History. | • Tightly coupled with Streamlit state.<br>• Visualizations are auto-rendered based on simple column heuristics.<br>• No conversational multi-turn dialogue. |
| **`streamlit_pages/monthly_management.py`** (240 lines) | Backup & Archival Hub | UI for active spreadsheet metrics, manual sync, backup triggers, and sheet clearing safeguards. | • Exposes internal spreadsheet IDs and raw counts.<br>• Long operations cause browser timeouts in Streamlit without true background task status streaming. |

### 2.2 Backend & Business Logic (`worker.py`, `services/`, `analytics/`)

| Module / Service | Purpose | Source Quality & Reusability |
| :--- | :--- | :--- |
| **`worker.py`** (495 lines) | Background polling, AI inference, Drive filing, and reconciliation. | **Refactor needed:** Mixes Google API auth, image handling, Ollama HTTP calls, DB persistence, Sheets writing, and Telegram webhooks in a procedural script. Core business rules (status reconciliation, Pydantic extraction schema, image resizing) are solid and reusable. |
| **`services/google_sheets_service.py`** | Two-tab sheet abstraction (`Inbox Queue`, `Approved`), Drive folder creation, sheet lookups. | **Highly Reusable:** Well-structured wrapper around `gspread` and `googleapiclient`. Handles header validation and worksheet retrieval. |
| **`services/sync_service.py`** | Bi-directional reconciliation between Google Sheets and SQLite. | **Highly Reusable:** Implements safe status progression (e.g., preserving `APPROVED` status from reverting to pending), amount immutability, and concurrency row locking. |
| **`services/ai_query_service.py`** | NL-to-SQL generation, strict SQL safety authorizer, visualization advisor. | **Reusable with Refactoring:** Robust AST and regex SQL sanitizer (blocks mutations, enforce table whitelist, limits to 100 rows, handles date intents). Currently hardcoded to Ollama and monolithic prompt. Needs decoupling into an agent tool. |
| **`services/monthly_backup_service.py`** (706 lines) | Tri-component backup: Drive sheet copy + JSON snapshot, SQLite online backup (`PRAGMA quick_check`, SHA-256), bill ZIP archive (`manifest.json`, CRC32 `testzip`), safe operational clearing. | **Highly Reusable:** Production-grade backup engine with strict verification before any operational row clearing. File locking (`backup_service.lock`) prevents race conditions. |
| **`services/monthly_backup_orchestrator.py`** | Period auto-detection and Telegram backup notifications. | **Highly Reusable:** Formats markdown telegram cards and handles automated month-end execution. |
| **`services/monthly_rollover_service.py`** | Legacy month-end sheet rollover creating new Google Spreadsheets. | **Partially Reusable:** Retained for backward compatibility when user prefers new spreadsheet per month over two-tab operational clearing. |
| **`services/active_sheet_manager.py`** | Single source of truth for active Spreadsheet ID (DB -> Cache -> Env). | **Highly Reusable:** Prevents hardcoding or stale ID drift across processes. |
| **`services/date_helper.py`** | Indian Standard Time (IST) date manipulation and natural language temporal parsing. | **Highly Reusable:** Robust parsing for "today", "yesterday", "this month", "last month", "W47-2026". |
| **`analytics/expense_analytics.py`** | Direct SQLite data queries into pandas DataFrames. | **Refactor:** Good SQL queries, but couples domain data fetching with pandas transformations. Should be moved to repository layer. |
| **`analytics/merchant_normalizer.py`** | Merchant alias dictionary, corporate suffix cleaner, SQL query builder. | **Highly Reusable:** Handles Indian merchant aliases (Blinkit, Zepto, Swiggy Instamart, Amazon Pay, BigBasket, Starbucks, etc.). |

### 2.3 Database Architecture & Schema (`database/`)

The SQLite database (`data/expense_tracker.db`) serves as the permanent local historical repository.

**Schema Highlights:**
1. **`schema_migrations`**: Tracks applied schema versions.
2. **`transactions`**: 25 columns covering SMS ingestion, approval status, payment modes, amounts, Drive links, and timestamps.
3. **`bill_items`**: Line items parsed from receipt photos (`txn_id` foreign key with cascade delete).
4. **`ai_extraction_logs`**: Complete audit log of every extraction attempt (model, prompt, raw response, latency, token usage).
5. **`ai_query_logs`**: Audit trail of user questions, generated SQL, latency, result count, and errors.
6. **`approval_history`**: State transition audit log.
7. **`sync_logs`**: Records sheet <-> SQLite sync events.
8. **`monthly_sheet_history`**: History of monthly rollovers and backup IDs.
9. **`category_rules`**: Fast-path deterministic keyword/VPA mapping.
10. **`application_logs`**: System error and warning log.

**Database Strengths:**
- Thread-safe WAL mode (`PRAGMA journal_mode = WAL;`).
- Foreign key constraints enabled (`PRAGMA foreign_keys = ON;`).
- Normal synchronous mode (`PRAGMA synchronous = NORMAL;`).
- Comprehensive indexes on query columns (`status`, `date`, `month_key`, `merchant`, `category`).

**Database Limitations:**
- Uses raw `sqlite3` driver and raw SQL strings throughout repositories.
- Custom migration runner (`database/migrations/runner.py`) uses custom Python functions rather than standard Alembic migrations.
- Lacks connection pooling for high-concurrency API workloads (though sufficient for single-user local use).
- SQLite-specific functions in queries (`SUBSTR`, `strftime`, `COLLATE NOCASE`) that would require adjustment when migrating to PostgreSQL.

### 2.4 Cloud & Hardware Integrations

1. **Android MacroDroid & Google Apps Script (`scripts/apps_script.js` - 1,025 lines)**
   - Acts as an always-on serverless relay.
   - Listens to HTTP POST from MacroDroid when bank SMS arrives.
   - Generates deterministic hash `txn_id`.
   - Sends Telegram alert with inline action buttons (`[Approve]`, `[Reject]`, `[Add Note/Photo]`).
   - Receives Telegram webhook callbacks and handles user photo uploads directly to Google Drive `Inbox`.
   - **Crucial finding:** The Apps Script and Telegram bot are already tested, operational, and reliable. Rewriting them would break mobile SMS ingestion. They must be preserved.

2. **Ollama Local AI Inference (Role-Based 5-Model Registry)**
   - Host: `http://localhost:11434`
   - Logical roles configured via `backend/ai/model_registry.py` & `ModelAdapter` (`qwen2.5:7b` main chat, `deepseek-r1:8b` reasoning, `qwen3.5:4b` fast classifier, `qwen2.5vl:7b` vision, `qwen3-embedding:0.6b` embedding), with `OLLAMA_MODEL` retained as legacy fallback.
   - Runs sequentially (`OLLAMA_NUM_PARALLEL=1`, `OLLAMA_MAX_LOADED_MODELS=1`) on RTX 4050 (6 GB VRAM) with safe model unloading (`keep_alive=0`) when switching roles.
   - Downsizes receipt images to 1280x1280 via Pillow before sending to Vision / PaddleOCR.
   - Uses strict Pydantic schema validation (`format=schema.model_json_schema()`), DeepSeek thinking-token sanitization, and central observability logging (`ai_model_usage_logs`).

3. **Disaster Recovery & CLI Utilities (`scripts/`)**
   - `scripts/restore_from_backup.py`: Dry-run validation, SQLite DB restoration, Google Sheets repopulation, ZIP receipt unpacking.
   - `scripts/monthly_backup_cli.py`: Automated CLI for cron or systemd.
   - `scripts/clear_data.py`: Direct script to wipe SQLite tables (dangerous if run accidentally).

---

## 3. Reusable, Refactorable, and Replaceable Matrix

```text
┌─────────────────────────────────────────────────────────────────────────────┐
│                       COMPONENT DISPOSITION MATRIX                          │
├─────────────────────────┬─────────────────────────┬─────────────────────────┤
│    KEEP & REUSE (90%)   │     REFACTOR (60%)      │      REPLACE (100%)     │
├─────────────────────────┼─────────────────────────┼─────────────────────────┤
│ • Google Apps Script    │ • worker.py             │ • Streamlit (app.py)    │
│   (scripts/apps_script) │   (Split into worker &  │   (Replace with React + │
│ • Android MacroDroid    │    service layers)      │    Vite + Tailwind +    │
│ • Telegram Bot & Cards  │ • ai_query_service.py   │    shadcn/ui)           │
│ • Two-Tab Sheet Design  │   (Convert to Agent tool│ • Custom Migration      │
│ • Drive Bills Hierarchy │    with model switch)   │   Runner                │
│ • Backup Service & DR   │ • SQLite Repositories   │   (Replace with         │
│   (monthly_backup_svc)  │   (Standardize to       │    Alembic)             │
│ • Merchant Normalizer   │    SQLAlchemy 2.0)      │ • Monolithic Ollama     │
│ • IST Date Helpers      │ • config.py             │   prompting             │
│ • SQLite Schema & Data  │   (Upgrade to Pydantic  │   (Replace with multi-  │
│                         │    BaseSettings)        │    agent architecture)  │
└─────────────────────────┴─────────────────────────┴─────────────────────────┘
```

---

## 4. Technical Limitations of the Current Architecture

1. **Frontend Experience Deficit**:
   - Streamlit is built for data science dashboards, not interactive consumer web apps.
   - Reruns the whole script on every filter click or tab switch.
   - Forms and popups are clunky; there is no intuitive manual expense entry form.
   - Inability to edit an expense inline or fix a miscategorized transaction from the UI.
   - Custom CSS injected via `st.markdown("<style>...")` frequently breaks or looks inconsistent across screen sizes.

2. **AI Role Specialization (Resolved)**:
   - Previously, receipt extraction and financial queries shared a single `qwen3.5:4b` model.
   - Now, tasks route across 5 logical roles (`qwen2.5:7b`, `deepseek-r1:8b`, `qwen3.5:4b`, `qwen2.5vl:7b`, `qwen3-embedding:0.6b`) through `ModelAdapter` with deterministic-first fast-paths.

3. **Absence of a Formal API Layer**:
   - `app.py` directly connects to `data/expense_tracker.db` using `sqlite3.connect()`.
   - Business logic, chart configuration, and SQL queries are intermingled inside UI rendering routines.
   - Impossible to build a mobile app, desktop wrapper, or webhooks without an API.

4. **Single-User / Single-Thread Concurrency Limits**:
   - While SQLite is in WAL mode, Streamlit workers and `worker.py` can compete for write locks during heavy batch syncs.
   - No standardized connection pool or async query management.

5. **Operational Data Exposure**:
   - `scripts/clear_data.py` exists as an un-gated script that executes `DELETE FROM transactions` without enforcing prior backup verification.
   - Settings and active spreadsheet IDs are managed through environment files and Streamlit debug widgets rather than a cohesive Settings UI.
