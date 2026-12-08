# Operations & Maintenance Runbook

## 1. Running Services

### Web Application & REST API
```bash
# Build React SPA bundle into frontend/dist
cd frontend && npm run build && cd ..

# Start FastAPI server (defaults to 127.0.0.1:8000)
./start_app.sh
# or
.venv/bin/python run.py
```

### Background Sync Worker (Google Sheets + Telegram + Drive)
```bash
./start_worker.sh
# or systemd: scripts/expense-worker.service
```

---

## 2. Database Administration

### Initialize / Migrate Schema
```bash
.venv/bin/python -c "from database.connection import init_db; init_db()"
```
Migration `009` automatically creates a pre-migration verified backup inside `data/backups/` before modifying an existing database.

### Inspect Database via CLI
```bash
.venv/bin/python scripts/db_cli.py summary
.venv/bin/python scripts/db_cli.py "SELECT category_name, is_active FROM categories;"
```

### Safe Data Reset (Development / Clean Slate)
```bash
.venv/bin/python scripts/clear_data.py
```
`clear_data.py` enforces an automated `sqlite3.Connection.backup()` + `PRAGMA integrity_check` gate before clearing operational tables.

---

## 3. Backups & Recovery

### Run Monthly Backup CLI
```bash
# Full local + Drive backup (never clears operational Sheets unless --clear-sheets is explicitly verified & requested)
.venv/bin/python scripts/monthly_backup_cli.py --month YYYY-MM
```
Backups store:
1. Local online SQLite copy + SHA-256 checksum (`data/backups/Expense_Tracker_DB_Backup_YYYY_MM.db`)
2. Spreadsheet snapshot JSON (`data/backups/`) + Drive copy (when Drive enabled)
3. Receipt ZIP archive + `manifest.json` validated with `ZipFile.testzip()`

### Restore from Backup
```bash
.venv/bin/python scripts/restore_from_backup.py --month YYYY-MM --dry-run
.venv/bin/python scripts/restore_from_backup.py --month YYYY-MM --force
```
Restore verifies archive integrity (`PRAGMA integrity_check`, ZIP test), snapshots the current database before restoring, and restores receipt binaries safely without deleting backups.

---

## 4. Local AI & OCR
- Ollama endpoint defaults to `http://127.0.0.1:11434` (`OLLAMA_HOST`). Role-based models (`chat`, `reasoning`, `fast_classifier`, `vision`, `embedding`) are configurable via Settings API/UI or `.env`.
- PaddleOCR runs inside `.venv-ocr` (`scripts/setup_ocr_env.sh`). Toggle via `ENABLE_PADDLEOCR` in Settings.

---

## 5. Testing & CI Checks
Always isolate tests from production `data/expense_tracker.db` (test suites configure temporary `EXPENSE_DB_PATH` directories):
```bash
.venv/bin/python -m unittest discover tests/
cd frontend && npm run build && npm run lint
```

---

## 6. Sensitive / Runtime File Hygiene
- Never commit `.env`, `service_account.json`, SQLite database files (`data/*.db*`, `expenses.db`), backup snapshots (`data/backups/`), or receipt images (`data/receipts/`).
- Historical commits containing legacy personal receipts (`0cd324c`, `c1f903e`) remain in Git object history if previously pushed; rewrite history manually with `git filter-repo` if purging old Git blobs from remotes.
