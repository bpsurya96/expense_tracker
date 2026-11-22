# ezExpense — Personal Bookkeeping & AI Query Explorer

An automated, local-first personal finance platform combining Android SMS ingestion, Telegram interactive approval cards, local Ollama vision extraction, permanent SQLite storage, Two-Tab Google Sheets synchronization, and an ezBookkeeping-inspired Streamlit analytics hub.

---

## 🌟 Key Features

1. **Two-Tab Google Sheets Architecture**:
   - `Inbox Queue`: Processing queue with 19 columns and status tracking.
   - `Approved`: Dedicated ledger for verified transactions.
   - Eliminates clutter by deprecating legacy auxiliary tabs.

2. **Permanent SQLite Historical Store (`data/expense_tracker.db`)**:
   - Fast, offline-first analytical performance.
   - Comprehensive relational schema: `transactions`, `bill_items`, `ai_extraction_logs`, `ai_query_logs`, `approval_history`, `sync_logs`, `monthly_sheet_history`, `category_rules`, and `application_logs`.
   - Thread-safe WAL mode, foreign keys, and versioned migrations.

3. **Database-First Worker (`worker.py`)**:
   - Runs locally with Ollama (`qwen3.5:4b`) on GPU (e.g. RTX 4050 6GB).
   - Downsizes receipt images to 1280x1280 using Pillow.
   - Automatically files bills into hierarchical Drive folders: `Bills/YYYY/MM-Month/Week_WW/`.
   - Immutable audit logging for every extraction attempt in `ai_extraction_logs`.
   - Line-item parsing saved directly to SQLite `bill_items`.

4. **Streamlit Analytics Hub (`app.py`)**:
   - Pixel-perfect ezBookkeeping UI theme (Cream `#fbf9f5`, Terracotta `#c26d3d`).
   - GitHub-style Daily Transaction Calendar Heatmap.
   - Horizontal Category Ranking Progress Bars.
   - Spline Trend Wave Chart.
   - Hierarchical Plotly Treemap Explorer.
   - Micro-Item Grocery Explorer (Carrot, Pomegranate, Milk tracking).
   - Date-Grouped Transaction Ledger.

5. **AI Insights & Query Explorer**:
   - **AI Extraction Explorer**: Audit model accuracy, inspect raw LLM responses vs structured JSON, review token usage and latency, and compare multiple extraction attempts for any transaction.
   - **AI Query Explorer**: Ask natural language questions (e.g., *"Top 10 merchants"*, *"Grocery spending last 3 months"*, *"Food vs Travel"*).
   - **Strict SQL Safety**: Validates generated queries to permit read-only `SELECT` statements exclusively, rejecting any mutations, attachments, or unauthorized tables.
   - **Auto-Recommended Visualizations**: Dynamically renders bar charts, line graphs, pie charts, or KPI metric cards based on query results.

6. **Monthly Management & Archival**:
   - Safe month-to-month rollover with automated Drive copies (`Expense_Tracker_Backup_YYYY_MM`) and local JSON snapshots.
   - Generates clean new monthly spreadsheets with exactly two tabs.
   - Preserves complete multi-year historical analytics seamlessly in SQLite.

---

## 📁 Project Structure

```text
Expense_tracker/
├── app.py                         # Streamlit visual analytics hub
├── worker.py                      # Local Ollama AI worker & sync engine
├── config.py                      # Centralized configuration & env loader
├── requirements.txt               # Python package dependencies
├── flow.txt                       # Infrastructure & architecture flow documentation
├── start_worker.sh                # Worker startup script
├── service_account.json           # Google Cloud service account key (git-ignored)
├── .env.example                   # Environment configuration template
│
├── database/
│   ├── __init__.py
│   ├── connection.py              # SQLite connection pool & WAL mode
│   ├── schema.py                  # DDL definitions for 9 tables & indexes
│   ├── migrations/
│   │   ├── __init__.py
│   │   └── runner.py              # Ordered, idempotent migration runner
│   └── repositories/
│       ├── __init__.py
│       ├── transaction_repository.py
│       ├── bill_item_repository.py
│       ├── extraction_repository.py
│       ├── query_repository.py
│       └── audit_repository.py
│
├── services/
│   ├── google_sheets_service.py   # Two-tab sheets & Drive management
│   ├── sync_service.py            # Bidirectional reconciliation engine
│   ├── migration_service.py       # Legacy Google Sheets -> SQLite migration
│   ├── monthly_rollover_service.py# Month-end archival & spreadsheet rollover
│   └── ai_query_service.py        # NL-to-SQL generation & SQL safety validator
│
├── analytics/
│   └── expense_analytics.py       # High-speed data loading & KPIs for Streamlit
│
├── streamlit_pages/
│   ├── ai_insights.py             # Extraction explorer & NL Query UI
│   └── monthly_management.py      # Monthly spreadsheet operations UI
│
├── scripts/
│   ├── apps_script.js             # Google Apps Script always-on relay
│   ├── check_imports.sh           # Import verification script
│   ├── inspect_sheets.py          # Google Sheets structure inspector
│   └── migrate_sheets_to_sqlite.py# CLI runner for historical migration
│
├── data/
│   ├── .gitkeep
│   ├── expense_tracker.db         # Permanent SQLite store (git-ignored)
│   └── backups/                   # Local monthly JSON snapshots (git-ignored)
│
└── tests/
    ├── test_database.py           # Database & repository unit tests
    ├── test_transactions.py       # Transaction CRUD & cascade tests
    ├── test_sync.py               # Sheet polling & reconciliation tests
    ├── test_rollover.py           # Monthly rollover & two-tab validation tests
    ├── test_ai_extraction.py      # Extraction logging & Pydantic validation tests
    └── test_ai_queries.py         # AI NL-to-SQL & security validator tests
```

---

## 🚀 Quick Start Guide

### 1. Prerequisites
- Python 3.10+ (tested on Python 3.12 WSL)
- [Ollama](https://ollama.com/) with `qwen3.5:4b` installed:
  ```bash
  ollama pull qwen3.5:4b
  ```
- Google Cloud Service Account with Google Sheets and Google Drive API access.

### 2. Environment Configuration
Copy `.env.example` to `.env` and fill in your credentials:
```bash
cp .env.example .env
```
Ensure your Google Service Account key is placed at `service_account.json` (already excluded in `.gitignore`).

### 3. Deploy Google Apps Script
1. Open your Google Spreadsheet in Google Drive.
2. Navigate to **Extensions** → **Apps Script**.
3. Paste the contents of [`scripts/apps_script.js`](file:///home/bpsurya96/projects/Expense_tracker/scripts/apps_script.js).
4. Click **Project Settings** (gear icon) → **Script Properties** and add:
   - `BOT_TOKEN`: Your Telegram Bot Token
   - `CHAT_ID`: Your Telegram Chat ID
   - `SMS_SECRET`: Shared secret for MacroDroid & Worker
   - `SHEET_ID`: Your Spreadsheet ID
   - `BILLS_INBOX_FOLDER_ID`: Your Google Drive Inbox folder ID
5. Deploy as Web App: **Deploy** → **New deployment** → Type: **Web app** → Execute as: **Me** → Who has access: **Anyone**.
6. Set the Telegram webhook by calling `setTelegramWebhook()` once inside the Apps Script editor.

### 4. Run Tests
Verify all 18 unit and integration tests pass:
```bash
source .venv/bin/activate
python3 -m unittest discover -s tests -p "test_*.py"
```

### 5. Start the Local Worker
Run the background worker to continuously poll for new transactions:
```bash
./start_worker.sh
# Or in the background:
nohup ./start_worker.sh &> worker.log &
```

### 6. Launch the Streamlit Dashboard
Start the visual analytics dashboard:
```bash
source .venv/bin/activate
streamlit run app.py
```
Open [http://localhost:8501](http://localhost:8501) in your browser.

---

## 🔒 Security & Safety Guidelines

- **Zero Hardcoded Secrets**: Secrets and tokens are loaded strictly via `.env` or system environment variables.
- **Strict SQL Sandbox**: All natural-language queries are restricted to read-only `SELECT` statements on authorized tables (`transactions`, `bill_items`, `category_rules`). Mutations (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `PRAGMA`) are strictly blocked.
- **Git Exclusions**: `.env`, `service_account.json`, `data/*.db`, `data/backups/`, and `*.log` are protected from commit by `.gitignore`.
