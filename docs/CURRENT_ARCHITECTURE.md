# Current Architecture: Expense Tracker

## 1. System Overview

Expense Tracker is a local-first personal finance application backed by SQLite (WAL mode) with FastAPI REST APIs, a React 18 TypeScript SPA, optional Android SMS -> Google Apps Script -> Telegram -> Google Sheets automation, and local Ollama + PaddleOCR intelligence.

```mermaid
flowchart TD
    subgraph Ingestion["1. Mobile & Cloud Relay (Preserved)"]
        Android["Android MacroDroid SMS"] -->|HTTP POST| GAS["Google Apps Script\n(scripts/apps_script.js)"]
        GAS -->|Append WAITING_INPUT| GSheetInbox["Google Sheet: 'Inbox Queue'"]
        GAS -->|Interactive Card| TelegramBot["Telegram Bot"]
        TelegramBot -->|Callback / Photo| GAS
        GAS -->|Upload Receipt| GDriveInbox["Google Drive Inbox"]
    end

    subgraph Worker["2. Local Python Sync Worker"]
        SyncWorker["SyncWorker\n(backend/workers/sync_worker.py)"] -->|Poll READY_FOR_AI| GSheetInbox
        SyncWorker -->|SMS Parse + Categorize + Receipt AI| Supervisor["AgentSupervisor\n(backend/ai/supervisor.py)"]
        SyncWorker -->|Persist Txns + Bill Items| SQLite[("SQLite WAL\n(data/expense_tracker.db)")]
        SyncWorker -->|Write PENDING_APPROVAL| GSheetInbox
        SyncWorker -->|Commit Approved Rows| GSheetApproved["Google Sheet: 'Approved'"]
    end

    subgraph WebApp["3. Web Application (run.py)"]
        ReactSPA["React 18 + Vite SPA\n(frontend/dist)"] -->|REST /api/v1/*| FastAPI["FastAPI Backend\n(backend/main.py)"]
        FastAPI -->|SQLAlchemy Services| SQLite
        FastAPI -->|AI Queries & Extraction| Supervisor
    end

    subgraph Backups["4. Verified Backup & Rollover"]
        BackupSvc["MonthlyBackupService"] -->|Online conn.backup + SHA-256| LocalBackups["data/backups/"]
        BackupSvc -->|Verified ZIP + Spreadsheet Copy| GDriveBackups["Google Drive Backups"]
    end
```

---

## 2. Authoritative Domain Models

### Unified Category Architecture
- **Master table**: `categories(category_id, category_name, normalized_name, is_system, is_active, created_at, updated_at)`.
- Every expense record (`transactions`), receipt line item (`bill_items`), canonical product (`products`), product alias (`product_aliases`), receipt (`receipts`), and rule (`category_rules`) references `categories(category_id)` alongside synced display `category`.
- **Single flat taxonomy**: No microcategories or nested category hierarchies.
- **Explicit override precedence**: Receipt item `category` overrides product default `category` in storage and analytics. Product defaults are only used when a new item lacks an explicit category.

### Overall Monthly Budget Architecture
- **Master table**: `monthly_budgets(id, month_key, budget_amount, notes, created_at, updated_at)`.
- **One monthly budget limit** per `YYYY-MM` month instead of per-category allocations.
- Spending totals count only unique `APPROVED` `is_spend = 1` transactions with non-excluded `sms_txn_type` and positive `COALESCE(final_amount, bill_amount, sms_amount)`.

---

## 3. Repository Layering
- **FastAPI path (`backend/`)**: `backend/api/v1/*` -> `backend/services/*` -> `backend/repositories/*` (SQLAlchemy 2.0 `Session`).
- **Worker / Backup / SQL Tool path (`database/`, `services/`)**: `backend/workers/sync_worker.py`, `services/sync_service.py`, `services/monthly_backup_service.py`, `services/ai_query_service.py` -> `database/repositories/*` (raw `sqlite3.Connection` with `PRAGMA foreign_keys = ON`).
- **Migrations**: Sequential idempotent migrations `001` through `009` in `database/migrations/runner.py`.
