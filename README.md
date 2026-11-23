# ezExpense — Personal Bookkeeping & AI Query Explorer

An automated, local-first personal finance platform combining Android SMS ingestion, Telegram interactive approval cards, local Ollama vision extraction, permanent SQLite storage, Two-Tab Google Sheets synchronization, verified monthly backups, disaster recovery, and an ezBookkeeping-inspired Streamlit analytics hub.

---

## 🌟 Key Features

1. **Two-Tab Google Sheets Architecture**:
   - `Inbox Queue`: Processing queue with 19 columns and status tracking.
   - `Approved`: Dedicated ledger for verified transactions with live date/period formulas.
   - Eliminates clutter by deprecating legacy auxiliary tabs (`Bill_Items`, `Category_Rules`, `Dashboard`).

2. **Permanent SQLite Historical Store (`data/expense_tracker.db`)**:
   - Fast, offline-first analytical performance.
   - Comprehensive relational schema: `transactions`, `bill_items`, `ai_extraction_logs`, `ai_query_logs`, `approval_history`, `sync_logs`, `monthly_sheet_history`, `category_rules`, and `application_logs`.
   - Thread-safe WAL mode, foreign keys, and versioned migrations.

3. **Database-First Worker (`worker.py`)**:
   - Runs locally with Ollama (`qwen3.5:4b`) on GPU (e.g. RTX 4050 6GB).
   - Downsizes receipt images to 1280x1280 using Pillow to fit VRAM budgets.
   - Automatically files bills into hierarchical Drive folders: `Bills/YYYY/MM-Month/Week_WW/`.
   - Immutable audit logging for every extraction attempt in `ai_extraction_logs`.
   - Line-item parsing saved directly to SQLite `bill_items`.

4. **Streamlit Analytics Hub (`app.py`)**:
   - Pixel-perfect ezBookkeeping UI theme (Cream `#fbf9f5`, Terracotta `#c26d3d`).
   - GitHub-style Daily Transaction Calendar Heatmap.
   - Horizontal Category Ranking Progress Bars.
   - Spline Trend Wave Chart.
   - Hierarchical Plotly Treemap Explorer (Category → Merchant → Line Items).
   - Micro-Item Grocery Explorer (Carrot, Pomegranate, Milk tracking).
   - Date-Grouped Transaction Ledger.

5. **AI Insights & Query Explorer**:
   - **AI Extraction Explorer**: Audit model accuracy, inspect raw LLM responses vs structured JSON, review token usage and latency, and compare multiple extraction attempts for any transaction.
   - **AI Query Explorer**: Ask natural language questions (e.g., *"Top 10 merchants"*, *"Grocery spending last 3 months"*, *"Food vs Travel"*).
   - **Strict SQL Safety**: Validates generated queries to permit read-only `SELECT` statements exclusively, rejecting any mutations, attachments, or unauthorized tables.
   - **Auto-Recommended Visualizations**: Dynamically renders bar charts, line graphs, pie charts, or KPI metric cards based on query results.

6. **Tri-Component Monthly Backup & Archival Engine**:
   - **Google Spreadsheet Backup**: Full Drive copy (`Expense_Tracker_Spreadsheet_Backup_YYYY_MM`) + local JSON snapshot with exact cell values and row counts.
   - **SQLite Database Backup**: Online, WAL-safe point-in-time copy using `sqlite3.Connection.backup()`, integrity validation with `PRAGMA quick_check;`, SHA-256 checksums, and Google Drive upload.
   - **Monthly Bills ZIP Archive**: Automatically collects all receipt photos for the month, creates an internal `manifest.json` audit trail, validates archive integrity via CRC32 `testzip()`, and uploads the ZIP archive to Google Drive.
   - **Controlled Operational Sheet Cleansing**: Safely clears data rows from `Approved` (preserving row 1 headers and formulas) and clears completed items from `Inbox Queue` while **strictly preserving in-flight pending items** (`WAITING_INPUT`, `READY_FOR_AI`, `PROCESSING`, `PENDING_APPROVAL`).
   - **Automated Telegram Notifications**: Dispatches formatted backup summary cards and failure alerts directly to Telegram with zero disruption to active approval buttons or photo reply sessions.

7. **Disaster Recovery & Restore Utility**:
   - Standalone disaster recovery tool (`scripts/restore_from_backup.py`) supporting dry-run inspection, live SQLite database restoration (with automatic pre-restore safety copies), Google Sheets repopulation from JSON snapshots, and bill ZIP archive unpacking.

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
│   │   └── runner.py              # Ordered, idempotent migration runner (v1, v2, v3)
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
│   ├── monthly_backup_service.py  # Tri-component backup & operational clearing engine
│   ├── monthly_backup_orchestrator.py # Automated period detection & Telegram alerts
│   ├── monthly_rollover_service.py# Legacy month-end archival & spreadsheet rollover
│   ├── active_sheet_manager.py    # Authoritative active spreadsheet ID resolver
│   ├── migration_service.py       # Legacy Google Sheets -> SQLite migration
│   ├── ai_query_service.py        # NL-to-SQL generation & SQL safety validator
│   └── date_helper.py             # IST date helpers & temporal intent parsing
│
├── analytics/
│   ├── expense_analytics.py       # High-speed data loading & KPIs for Streamlit
│   └── merchant_normalizer.py     # Canonical merchant mapping & fuzzy matching
│
├── streamlit_pages/
│   ├── ai_insights.py             # Extraction explorer & NL Query UI
│   └── monthly_management.py      # Monthly backup oversight & manual controls
│
├── scripts/
│   ├── apps_script.js             # Google Apps Script always-on relay
│   ├── monthly_backup_cli.py      # CLI runner for manual & automated monthly backups
│   ├── restore_from_backup.py     # Disaster recovery & restore utility
│   ├── expense-monthly-backup.service # Systemd oneshot service for monthly backup
│   ├── expense-monthly-backup.timer   # Systemd calendar timer (00:05 on 1st of month)
│   ├── expense-worker.service     # Systemd service for background worker
│   ├── check_imports.sh           # Import verification script
│   ├── inspect_sheets.py          # Google Sheets structure inspector
│   ├── db_cli.py                  # Interactive SQLite terminal client & inspector
│   └── migrate_sheets_to_sqlite.py# CLI runner for historical migration
│
├── data/
│   ├── .gitkeep
│   ├── expense_tracker.db         # Permanent SQLite store (git-ignored)
│   ├── backups/                   # Monthly JSON, DB, and ZIP archives (git-ignored)
│   └── restored_bills/            # Output folder for restored bill archives (git-ignored)
│
└── tests/
    ├── test_database.py           # Database & repository unit tests
    ├── test_transactions.py       # Transaction CRUD & cascade tests
    ├── test_sync.py               # Sheet polling & reconciliation tests
    ├── test_rollover.py           # Monthly rollover & two-tab validation tests
    ├── test_rollover_lifecycle.py # Concurrency lock & active sheet tests
    ├── test_monthly_backup_service.py      # Core backup, ZIP & sheet clearing tests
    ├── test_monthly_backup_orchestrator.py # Period auto-detection & Telegram tests
    ├── test_restore_from_backup.py         # Disaster recovery & restore unit tests
    ├── test_ai_extraction.py      # Extraction logging & Pydantic validation tests
    ├── test_ai_queries.py         # AI NL-to-SQL & security validator tests
    ├── test_ai_expense_query_fixes.py # Specific merchant & temporal query tests
    ├── test_migration_safety.py   # Migration pre-check & backup abort tests
    ├── test_upsert_integrity.py   # Status preservation & amount immutability tests
    ├── test_credentials_and_config.py # Config validation tests
    └── test_sql_security_advanced.py  # Advanced authorizer & SQL sandbox tests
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
3. Paste the contents of [`scripts/apps_script.js`](scripts/apps_script.js).
4. Click **Project Settings** (gear icon) → **Script Properties** and add:
   - `BOT_TOKEN`: Your Telegram Bot Token
   - `CHAT_ID`: Your Telegram Chat ID
   - `SMS_SECRET`: Shared secret for MacroDroid & Worker
   - `SHEET_ID`: Your Spreadsheet ID
   - `BILLS_INBOX_FOLDER_ID`: Your Google Drive Inbox folder ID
5. Deploy as Web App: **Deploy** → **New deployment** → Type: **Web app** → Execute as: **Me** → Who has access: **Anyone**.
6. Set the Telegram webhook by calling `setTelegramWebhook()` once inside the Apps Script editor.

### 4. Run Test Suite
Verify all 74 unit and integration tests pass:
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

## 📦 Monthly Backup & Archival Operations

### 1. Manual Backup via CLI
Run monthly backups directly from the terminal:

```bash
# A. Safe Backup (creates Google Sheets, SQLite DB, and Bill ZIP backups; leaves sheets untouched):
python3 scripts/monthly_backup_cli.py

# B. Backup with Operational Sheet Cleansing (prompts for confirmation):
python3 scripts/monthly_backup_cli.py --clear

# C. Backup a specific month without uploading to Drive (local snapshots only):
python3 scripts/monthly_backup_cli.py --month 2026-11 --no-drive
```

### 2. Automated Month-End Scheduling (Systemd Timer / Cron)
Automate the backup to run at **00:05 AM IST on the 1st of every month**:

#### Option A: Systemd Timer (Recommended)
```bash
# 1. Install service and timer units
sudo cp scripts/expense-monthly-backup.service /etc/systemd/system/
sudo cp scripts/expense-monthly-backup.timer /etc/systemd/system/

# 2. Reload daemon and enable timer
sudo systemctl daemon-reload
sudo systemctl enable --now expense-monthly-backup.timer

# 3. Check timer schedule
systemctl list-timers expense-monthly-backup.timer
```

#### Option B: Crontab
Add a cron entry with `crontab -e`:
```cron
5 0 1 * * /home/bpsurya96/projects/Expense_tracker/.venv/bin/python3 /home/bpsurya96/projects/Expense_tracker/scripts/monthly_backup_cli.py --auto >> /home/bpsurya96/projects/Expense_tracker/data/backups/backup.log 2>&1
```

### 3. Streamlit Management UI
Navigate to **Monthly Management** in the Streamlit sidebar:
- Click **📦 Create Monthly Backup (Safe Mode)** to generate instant backups without touching active data.
- Check the safeguard box under **Monthly Backup & Operational Sheet Archival** and click **Start Full Monthly Backup & Archival** to start the new month with clean operational sheets.
- Review the live expander with Google Drive links, SHA-256 hashes, bills count, and post-clearing row counts.

---

## 🛠️ Disaster Recovery & Restore

Restore any previous monthly backup with the recovery utility:

```bash
# 1. Dry-Run Inspection (Read-only check of DB integrity, SHA-256, and row counts):
python3 scripts/restore_from_backup.py --month 2026-11 --target all --dry-run

# 2. Live Restore of SQLite Permanent Database:
# (Automatically creates a safety copy of the current active DB before restoring)
python3 scripts/restore_from_backup.py --month 2026-11 --target db

# 3. Live Restore of Google Sheets Approved Ledger:
# (Repopulates Approved tab from backup JSON snapshot, avoiding duplicate txn_ids)
python3 scripts/restore_from_backup.py --month 2026-11 --target sheets

# 4. Unpack and Extract Monthly Receipt Images:
# (Extracts files and manifest.json to data/restored_bills/YYYY_MM/)
python3 scripts/restore_from_backup.py --month 2026-11 --target bills
```

---

## 🔒 Security & Safety Guidelines

- **Zero Hardcoded Secrets**: Secrets and tokens are loaded strictly via `.env` or system environment variables.
- **Strict SQL Sandbox**: All natural-language queries are restricted to read-only `SELECT` statements on authorized tables (`transactions`, `bill_items`, `category_rules`). Mutations (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `PRAGMA`) are strictly blocked.
- **Pre-Clearing Safeguard**: Operational Google Sheets are cleared **only** after Google Sheets, SQLite DB, and Bill ZIP backups pass 100% verification checks. In-flight pending transactions are strictly preserved.
- **Git Exclusions**: `.env`, `service_account.json`, `data/*.db`, `data/backups/`, `data/restored_bills/`, and `*.log` are protected from commit by `.gitignore`.
