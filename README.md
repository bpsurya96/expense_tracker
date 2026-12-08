# Expense Tracker

Local-first, AI-assisted personal finance & receipt intelligence platform built with **FastAPI**, **SQLite (WAL)**, **React 18 + TypeScript + Tailwind CSS**, **Local Ollama + PaddleOCR**, and **MacroDroid + Google Apps Script + Telegram + Google Sheets** sync.

---

## Core Architecture & Features

### 1. Unified User-Managed Category System
- **One authoritative category model** (`categories` table) shared across transactions, receipt line items (`bill_items`), canonical products (`products`), aliases, AI agents, budgets, and analytics.
- **10 built-in system defaults**: `Food`, `Groceries`, `Travel`, `Utilities`, `Shopping`, `Health`, `Entertainment`, `Bills & Subscriptions`, `Personal / Family`, `Misc`.
- **Full category lifecycle management** (`/api/v1/categories` & **Categories** screen):
  - Create custom categories with case- and whitespace-insensitive duplicate prevention.
  - Rename custom categories (cascading automatically across linked transactions, receipt items, products, and rules).
  - Activate/deactivate categories (`is_active`) — inactive categories are hidden from new classifications while remaining intact for historical reporting.
  - Safe deletion with reference checks and atomic reassignment so historical records never become orphaned.

### 2. Receipt Intelligence & Direct Item-Level Categorization
- Supports **JPG, PNG, and multi-page PDF** receipts with Pillow downsizing, local **PaddleOCR** + **Ollama vision** extraction, immutable `original_ai_json` storage, and two-step review (`Extract -> Review -> Confirm`).
- Every extracted line item receives an active category directly (or falls back to `Misc` + `uncertain_flag` when ambiguous).
- Confirmed user edits override AI suggestions and product defaults for that receipt item; selected categories can serve as future product defaults without altering prior explicit item overrides.
- Retains full product intelligence: canonical products, brand/variant extraction, pack sizes, base unit normalization (`kg`, `g`, `L`, `ml`, `pcs`, `pack`), comparable merchant price comparisons, unit price history, and monthly trends.

### 3. Single Overall Monthly Budget
- Replaces legacy per-category budgets with **one overall monthly expense cap** (`monthly_budgets` table) per `YYYY-MM` period.
- Tracks **Monthly Budget**, **Total Spent**, **Remaining Budget**, **Budget Utilization %**, over-budget warnings, and historical month-over-month budget vs. actual trends.
- **Deterministic spend rules**:
  - Counts only `APPROVED`, `is_spend = 1` transactions using approved `final_amount`.
  - Excludes pending, rejected, ignored, non-spend transfers, refunds/credits, and credit card bill payments, preventing receipt + SMS double-counting.

### 4. Automated Ingestion & Two-Tab Google Sheets Sync
- **Android SMS Relay**: MacroDroid forwards debit SMS notifications to `scripts/apps_script.js` -> appends rows to `Inbox Queue` in Google Sheets and pushes interactive approval cards to Telegram.
- **Two-Tab Sheet Architecture**: Preserves `Inbox Queue` and `Approved` operational tabs (plus optional `Receipt Items` and `Product Summary` exports).
- **Local Python Sync Worker** (`worker.py` / `backend/workers/sync_worker.py`): Polls `READY_FOR_AI` rows, parses SMS deterministically (`backend/services/sms_parser.py`), processes receipts via `AgentSupervisor`, persists line items, files images to Google Drive, and syncs approved items.

### 5. Role-Based Multi-Agent AI & SQL Studio
Six modular agents under `backend/ai/agents/`:
1. **Expense Categorisation Agent** (`agent_categorisation`) — deterministic Indian bank SMS parser + AI fallback restricted strictly to active DB categories.
2. **Receipt Processing Agent** (`agent_receipt_vision`) — extracts line items, discounts, taxes, and charges, assigning active unified categories per item.
3. **Financial Insights Agent** (`agent_financial_insights`) — natural-language to read-only AST-verified SQLite queries (`ReadOnlySQLTool` + `services/ai_query_service.py`).
4. **Budget Planning Agent** (`agent_budget_planner`) — deterministic overall monthly budget status, remaining balance, over-budget checks, and 3-month spending comparisons.
5. **Conversational Finance Agent** (`agent_conversational_assistant`) — routes budget, backup/health, and analytical queries safely without allowing LLMs to invent balances.
6. **Backup & Data Health Agent** (`agent_data_health`) — deterministic backup freshness and ledger audit checks.

### 6. Triple-Verified Backup, Rollover & Restore
- Monthly backup orchestrator (`services/monthly_backup_service.py`) creates verified online SQLite backups (`PRAGMA integrity_check` + SHA-256), Spreadsheet Drive/JSON snapshots, and verified receipt ZIP archives (`testzip`) before any optional sheet clearance.

---

## Project Structure

```text
Expense_tracker/
├── analytics/                  # Merchant cleaning & SQL normalization helpers
├── backend/
│   ├── ai/                     # AgentRegistry, Supervisor, ModelAdapter, 6 agents, ReadOnlySQLTool
│   ├── api/
│   │   ├── schemas/            # Pydantic v2 DTO request schemas
│   │   └── v1/                 # FastAPI routers: dashboard, transactions, inbox, budgets,
│   │                           #   categories, products, receipts, backup, database, settings, ai
│   ├── core/                   # Settings loader, SQLAlchemy engine, unified categories module
│   ├── models/                 # SQLAlchemy ORM models (Category, MonthlyBudget, Transaction, etc.)
│   ├── ocr/                    # PaddleOCR + PyMuPDF local receipt OCR pipeline
│   ├── repositories/           # SQLAlchemy repositories for FastAPI services
│   ├── services/               # Domain services (category, budget, analytics, products, receipts, backup)
│   └── workers/                # SyncWorker daemon implementation
├── database/
│   ├── migrations/             # Idempotent schema migrations 001..009
│   ├── repositories/           # Raw sqlite3 repositories for sync worker, backup, readonly SQL
│   ├── connection.py           # WAL + Foreign Key connection helper & init_db()
│   └── schema.py               # Base SQLite DDL
├── docs/                       # Architecture, database schema, operations, AI & audit docs
├── frontend/                   # React 18 + TypeScript + Vite + Tailwind CSS v4 SPA
├── scripts/                    # Apps Script relay, backup/restore CLI, db_cli, systemd units
├── services/                   # AIQueryService, SyncService, GoogleSheetsService, Backup/Rollover
├── tests/                      # Python unittest suite (unittest discover tests/)
├── config.py                   # Runtime configuration & environment loading
├── run.py                      # FastAPI + Uvicorn launcher
├── worker.py                   # Background sync worker launcher & legacy CLI compat exports
├── start_app.sh                # App startup helper script
└── start_worker.sh             # Worker startup helper script
```

---

## Setup & Running Locally

### Prerequisites
- Python 3.12+ (`.venv`)
- Node.js 20+ & npm (for frontend builds)
- Optional: [Ollama](https://ollama.com/) (`http://localhost:11434`) and PaddleOCR (`.venv-ocr` via `scripts/setup_ocr_env.sh`) for local AI & OCR.

### 1. Environment & Dependencies
```bash
cp .env.example .env
# Edit .env with your paths, optional Google Sheets/Drive & Telegram tokens, and Ollama models
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

### 2. Initialize / Migrate SQLite Database
```bash
.venv/bin/python -c "from database.connection import init_db; init_db()"
```
Existing legacy databases automatically create a verified backup under `data/backups/` before applying Migration 009 (`categories`, `monthly_budgets`, unified `category`/`category_id` references).

### 3. Build Frontend & Start API Server
```bash
cd frontend && npm install && npm run build && cd ..
.venv/bin/python run.py
```
The web application and API documentation are served at `http://127.0.0.1:8000` (`/docs` for OpenAPI).

### 4. Start Background Worker (Optional Google Sheets / Telegram Sync)
```bash
./start_worker.sh
# or directly:
.venv/bin/python worker.py
```

---

## Verification & Testing

- **Backend unit & integration tests**:
  ```bash
  .venv/bin/python -m unittest discover tests/
  ```
- **Frontend typecheck, bundle & lint**:
  ```bash
  cd frontend && npm run build && npm run lint
  ```
- **Import integrity check**:
  ```bash
  ./scripts/check_imports.sh
  ```

---

## Documentation Index
- [Current Architecture](docs/CURRENT_ARCHITECTURE.md)
- [Database Schema & Migrations](docs/DATABASE_SCHEMA.md)
- [Operations & Backup Runbook](docs/OPERATIONS.md)
- [AI Agent Architecture](docs/AI_AGENT_ARCHITECTURE.md)
- [Local AI & OCR Setup](docs/LOCAL_AI_AND_OCR_SETUP.md)
- [Feature Guide](docs/FEATURES_GUIDE.md)
- [Refactor Audit Report](docs/REFACTOR_AUDIT.md)
