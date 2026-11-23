# Expense Tracker — Repository Cleanup & Technical Debt Report

**Date**: 2026-11-23  
**Branch**: `chore/repository-cleanup`  
**Base Commit**: `86e5bb32070bb77d5c1b376f8815103d29324eab`  
**Author**: Senior Software Architect & Code Quality Specialist  

---

## Executive Summary

The Expense Tracker repository underwent a comprehensive architectural inventory and dependency analysis following its migration to the modern stack:
- **Frontend**: React 18 + Vite + TypeScript + Tailwind CSS v4.
- **Backend**: Python 3.12 + FastAPI + Pydantic v2 + SQLAlchemy 2.0.
- **Database**: Local SQLite WAL mode with dual-repository architecture (SQLAlchemy for API, raw SQLite for zero-overhead background worker and disaster recovery).
- **AI Engine**: Modular multi-agent architecture with dynamic `AgentRegistry`, `AgentSupervisor`, `ModelAdapter`, and local Ollama model integration.
- **Background Processing**: Standalone daemon worker (`SyncWorker`) with dual-tab Google Sheets reconciliation.
- **Integrations**: Google Sheets, Google Drive, Telegram approval workflows.
- **Disaster Recovery**: Triple-snapshot backup pipeline (SQLite `.db`, JSON spreadsheet snapshot, SHA256 integrity verification, and Drive bill archiving).

Every single file in the repository (142 tracked files + untracked disk files) was examined via static analysis, import graph tracing, dynamic decorator registration inspection, runtime entry-point verification, and execution of the complete 88-test test suite.

---

## 1. Complete Repository Inventory & Classification

Every file in the repository is classified under one of four strict categories:
- **`KEEP`**: Actively required by runtime, operational workflows, integrations, or test coverage.
- **`KEEP / REFACTOR`**: Actively required, but contains technical debt such as unused imports, React hook order issues, or outdated documentation.
- **`DELETE`**: Confirmed obsolete, unreferenced, unused starter boilerplate or temporary artifact with zero runtime dependencies.
- **`REVIEW`**: Kept intact; requires manual user review before any potential modification.

### Root Directory
| File | Size (Bytes) | Classification | Purpose & Dependency Evidence |
| :--- | :--- | :--- | :--- |
| `.env.example` | 1,278 | `KEEP` | Template for environment configuration across dev and prod environments. |
| `.gitignore` | 232 | `KEEP` | Protects secrets, databases, venvs, and logs from git tracking. |
| `README.md` | 11,112 | `KEEP / REFACTOR` | Project overview; needs minor updates to ensure alignment with cleanup findings. |
| `config.py` | 2,916 | `KEEP` | Authoritative operational constants (Google Drive IDs, Sheet names, DB paths) imported by 18 modules across services, scripts, and worker. |
| `flow.txt` | 9,785 | `KEEP / REFACTOR` | Architecture flow reference; contains legacy Streamlit mentions that need updating. |
| `requirements.txt` | 119 | `KEEP / REFACTOR` | Python dependency manifest; contains unused `alembic` package. |
| `run.py` | 1,173 | `KEEP` | Primary application runner for FastAPI backend and static React SPA. |
| `start_app.sh` | 485 | `KEEP` | Executable bash script for running the application in Linux/WSL environments. |
| `start_worker.sh` | 721 | `KEEP` | Executable startup script with Ollama readiness polling for background worker. |
| `worker.py` | 4,550 | `KEEP / REFACTOR` | Operational CLI runner and backward-compatible bridge for systemd and external callers; contains minor unused typing imports. |

### Analytics (`analytics/`)
| File | Size (Bytes) | Classification | Purpose & Dependency Evidence |
| :--- | :--- | :--- | :--- |
| `analytics/merchant_normalizer.py` | 4,632 | `KEEP / REFACTOR` | Merchant alias normalization & fuzzy matching used by `backend/ai/agents/categorisation_agent.py`, `services/ai_query_service.py`, and test suites. |

### Backend AI (`backend/ai/`)
| File | Size (Bytes) | Classification | Purpose & Dependency Evidence |
| :--- | :--- | :--- | :--- |
| `backend/ai/__init__.py` | 321 | `KEEP` | Package initializer and public exports for AI subsystem. |
| `backend/ai/base_agent.py` | 1,572 | `KEEP` | Base class `BaseAgent`, `AgentMetadata`, and singleton `AgentRegistry`. |
| `backend/ai/model_adapter.py` | 3,254 | `KEEP` | Ollama model bridge for streaming, structured JSON generation, and vision OCR. |
| `backend/ai/registry.py` | 214 | `KEEP` | Agent registration decorator `@register_agent` and discovery registry. |
| `backend/ai/supervisor.py` | 3,508 | `KEEP / REFACTOR` | Central orchestrator routing requests across fast-paths and specialized agents; clean unused imports. |
| `backend/ai/agents/budget_agent.py` | 2,881 | `KEEP` | Specialized agent for budget limit checks and spending pacing analysis. |
| `backend/ai/agents/categorisation_agent.py` | 2,955 | `KEEP / REFACTOR` | Specialized agent for merchant categorization and spend checks; clean unused imports. |
| `backend/ai/agents/conversational_agent.py` | 1,968 | `KEEP / REFACTOR` | Natural language finance assistant answering queries using SQL tools; clean unused imports. |
| `backend/ai/agents/data_health_agent.py` | 1,548 | `KEEP` | Specialized agent auditing backup freshness, SQLite health, and receipt coverage. |
| `backend/ai/agents/insights_agent.py` | 1,768 | `KEEP / REFACTOR` | Specialized agent discovering spending patterns and anomalies; clean unused imports. |
| `backend/ai/agents/receipt_agent.py` | 2,993 | `KEEP` | Vision OCR agent extracting totals, merchant names, and itemized lines from receipts. |
| `backend/ai/tools/readonly_sql_tool.py` | 3,728 | `KEEP / REFACTOR` | AST-validated read-only SQL execution tool blocking mutations/drops; clean unused imports. |

### Backend API (`backend/api/`)
| File | Size (Bytes) | Classification | Purpose & Dependency Evidence |
| :--- | :--- | :--- | :--- |
| `backend/api/schemas/schemas.py` | 1,470 | `KEEP / REFACTOR` | Pydantic request/response DTOs for REST endpoints; clean unused typing imports. |
| `backend/api/v1/ai.py` | 957 | `KEEP / REFACTOR` | REST endpoints for AI chat queries and agent registry introspection; clean unused imports. |
| `backend/api/v1/backup.py` | 580 | `KEEP` | REST endpoints for backup status query and on-demand backup triggers. |
| `backend/api/v1/budgets.py` | 924 | `KEEP` | REST endpoints for category budget allocation and monthly pacing. |
| `backend/api/v1/dashboard.py` | 636 | `KEEP` | REST endpoints for dashboard KPI summary and monthly spending aggregates. |
| `backend/api/v1/inbox.py` | 1,623 | `KEEP` | REST endpoints for pending transaction review, manual approval, and rejection. |
| `backend/api/v1/settings.py` | 1,424 | `KEEP` | REST endpoints for system settings and integration health checks. |
| `backend/api/v1/transactions.py` | 2,465 | `KEEP` | REST endpoints for transaction CRUD, filtering, pagination, and detail viewing. |

### Backend Core (`backend/core/`)
| File | Size (Bytes) | Classification | Purpose & Dependency Evidence |
| :--- | :--- | :--- | :--- |
| `backend/core/config.py` | 2,422 | `KEEP / REFACTOR` | Pydantic Settings management for FastAPI application; clean unused imports. |
| `backend/core/database.py` | 1,576 | `KEEP / REFACTOR` | SQLAlchemy engine, session maker (`get_db`), and declarative base; clean unused imports. |

### Backend Models & Repositories (`backend/models/`, `backend/repositories/`)
| File | Size (Bytes) | Classification | Purpose & Dependency Evidence |
| :--- | :--- | :--- | :--- |
| `backend/models/__init__.py` | 488 | `KEEP` | Package initializer and model exports. |
| `backend/models/models.py` | 7,349 | `KEEP / REFACTOR` | SQLAlchemy ORM models matching SQLite schema; clean unused imports. |
| `backend/repositories/__init__.py` | 398 | `KEEP` | Repository package exports. |
| `backend/repositories/base_repository.py` | 1,028 | `KEEP` | Generic base repository with standard CRUD methods. |
| `backend/repositories/bill_item_repository.py` | 1,632 | `KEEP / REFACTOR` | SQLAlchemy repository for itemized receipt lines; clean unused imports. |
| `backend/repositories/budget_repository.py` | 1,590 | `KEEP` | SQLAlchemy repository for monthly category budget limits. |
| `backend/repositories/transaction_repository.py` | 6,968 | `KEEP / REFACTOR` | SQLAlchemy repository for transaction ledger queries and pagination; clean unused imports. |

### Backend Services (`backend/services/`)
| File | Size (Bytes) | Classification | Purpose & Dependency Evidence |
| :--- | :--- | :--- | :--- |
| `backend/services/__init__.py` | 451 | `KEEP` | Package initializer and service exports. |
| `backend/services/analytics_service.py` | 5,957 | `KEEP / REFACTOR` | Monthly spending breakdown and category aggregation service; clean unused imports. |
| `backend/services/approval_service.py` | 6,529 | `KEEP` | Inbox approval, rejection, and optional Google Sheets sync domain service. |
| `backend/services/backup_service.py` | 2,652 | `KEEP / REFACTOR` | Wraps backup and sheet management for UI metrics; clean unused imports. |
| `backend/services/budget_service.py` | 4,892 | `KEEP / REFACTOR` | Category budget tracking and pace status calculation service; clean unused imports. |
| `backend/services/transaction_service.py` | 6,826 | `KEEP / REFACTOR` | Manual transaction creation and management service; clean unused imports. |

### Backend Workers & Application Root (`backend/workers/`, `backend/main.py`)
| File | Size (Bytes) | Classification | Purpose & Dependency Evidence |
| :--- | :--- | :--- | :--- |
| `backend/workers/__init__.py` | 150 | `KEEP` | Package initializer exporting `SyncWorker`. |
| `backend/workers/sync_worker.py` | 19,376 | `KEEP / REFACTOR` | Authoritative ingestion worker handling Google Sheets polling, OCR, SQLite persistence, and Telegram alerts; clean unused imports. |
| `backend/main.py` | 2,460 | `KEEP / REFACTOR` | FastAPI application entry point, CORS middleware, router mounting, and static SPA serving; clean unused imports. |

### Database Layer (`database/`)
*Note: This layer provides direct, zero-ORM SQLite connection and repository services utilized by the background sync worker, monthly backup pipeline, rollover services, migration scripts, and disaster recovery CLI.*
| File | Size (Bytes) | Classification | Purpose & Dependency Evidence |
| :--- | :--- | :--- | :--- |
| `database/__init__.py` | 309 | `KEEP` | Package exports for raw database access. |
| `database/connection.py` | 1,498 | `KEEP / REFACTOR` | Provides WAL-enabled SQLite connection context manager; used by 25 modules. Clean unused imports. |
| `database/schema.py` | 5,529 | `KEEP` | Authoritative SQLite DDL schema creation and index declarations. |
| `database/migrations/runner.py` | 3,261 | `KEEP` | Idempotent migration runner applying schema version migrations `001` through `003`. |
| `database/repositories/__init__.py` | 545 | `KEEP` | Repository exports. |
| `database/repositories/audit_repository.py` | 8,988 | `KEEP` | SQLite audit repository logging approval, rollover, and sync events. |
| `database/repositories/bill_item_repository.py` | 3,868 | `KEEP` | SQLite data access for receipt line items. |
| `database/repositories/extraction_repository.py` | 4,447 | `KEEP` | SQLite repository logging raw AI OCR extraction payloads. |
| `database/repositories/query_repository.py` | 6,309 | `KEEP` | SQLite audit log repository for AI natural language queries and generated SQL. |
| `database/repositories/transaction_repository.py` | 7,387 | `KEEP` | Authoritative raw SQLite transaction repository for background worker ingestion and rollover. |

### Operational Services (`services/`)
| File | Size (Bytes) | Classification | Purpose & Dependency Evidence |
| :--- | :--- | :--- | :--- |
| `services/active_sheet_manager.py` | 4,940 | `KEEP / REFACTOR` | Manages active monthly Google Sheet IDs dynamically in SQLite; clean unused imports. |
| `services/ai_query_service.py` | 24,997 | `KEEP / REFACTOR` | Legacy NL query service providing verified fallback SQL execution for `insights_agent.py`; clean unused imports. |
| `services/date_helper.py` | 4,875 | `KEEP / REFACTOR` | Indian Standard Time (IST) time arithmetic and month parsing utility; clean unused imports. |
| `services/google_sheets_service.py` | 6,172 | `KEEP / REFACTOR` | Google Sheets API wrapper for workbook, inbox, and approved sheets; clean unused imports. |
| `services/migration_service.py` | 18,799 | `KEEP / REFACTOR` | Migration utility transferring historical data from Google Sheets into SQLite; clean unused imports. |
| `services/monthly_backup_orchestrator.py` | 8,127 | `KEEP / REFACTOR` | Orchestrates monthly backups and posts Telegram summaries; clean unused imports. |
| `services/monthly_backup_service.py` | 30,813 | `KEEP / REFACTOR` | Tri-snapshot backup engine (SQLite DB, JSON dump, SHA256 verification); clean unused imports. |
| `services/monthly_rollover_service.py` | 17,881 | `KEEP / REFACTOR` | Month-end rollover service archiving current sheet and initializing new month; clean unused imports. |
| `services/sync_service.py` | 10,940 | `KEEP / REFACTOR` | Two-way sync reconciliation between Google Sheets and SQLite; clean unused imports. |

### Operational & Disaster Recovery Scripts (`scripts/`)
| File | Size (Bytes) | Classification | Purpose & Dependency Evidence |
| :--- | :--- | :--- | :--- |
| `scripts/apps_script.js` | 37,522 | `KEEP` | Google Apps Script deployed in Google Cloud for SMS ingestion webhook, Drive receipt upload, and Telegram notifications. |
| `scripts/check_imports.sh` | 667 | `KEEP` | Shell utility validating all Python dependency imports and version compatibility. |
| `scripts/clear_data.py` | 5,811 | `KEEP / REFACTOR` | Development reset utility to clear test databases and reset test sheets; clean unused imports. |
| `scripts/db_cli.py` | 4,169 | `KEEP` | Command-line utility to inspect SQLite tables, counts, and recent transactions. |
| `scripts/expense-monthly-backup.service` | 544 | `KEEP` | Linux systemd service unit for automated monthly backup execution. |
| `scripts/expense-monthly-backup.timer` | 175 | `KEEP` | Linux systemd timer triggering monthly backup on the 1st of each month. |
| `scripts/expense-worker.service` | 546 | `KEEP` | Linux systemd service unit keeping background worker running as a persistent daemon. |
| `scripts/inspect_sheets.py` | 1,006 | `KEEP` | Development utility inspecting Google Sheets tabs and column structure. |
| `scripts/migrate_sheets_to_sqlite.py` | 708 | `KEEP` | Operational CLI script executing historical Google Sheets to SQLite migration. |
| `scripts/monthly_backup_cli.py` | 6,938 | `KEEP` | Operational CLI entry point for executing verified monthly backups. |
| `scripts/restore_from_backup.py` | 17,073 | `KEEP / REFACTOR` | Disaster recovery CLI restoring SQLite database and Google Sheets from verified backup archives. Clean unused imports. |

### Test Suite (`tests/`)
*Note: All 17 test files are active and passed in the 88-test regression suite.*
| File | Size (Bytes) | Classification | Purpose & Dependency Evidence |
| :--- | :--- | :--- | :--- |
| `tests/test_ai_expense_query_fixes.py` | 12,490 | `KEEP / REFACTOR` | Tests NL query fixes and merchant normalization; clean unused imports. |
| `tests/test_ai_extraction.py` | 3,166 | `KEEP / REFACTOR` | Tests bill item extraction schema and database logging; clean unused imports. |
| `tests/test_ai_queries.py` | 3,881 | `KEEP` | Tests AI query repository and natural language query execution. |
| `tests/test_credentials_and_config.py` | 2,503 | `KEEP / REFACTOR` | Tests environment configuration and credential validation; clean unused imports. |
| `tests/test_database.py` | 6,554 | `KEEP` | Tests SQLite connection, migrations, and CRUD operations. |
| `tests/test_fastapi_endpoints.py` | 4,542 | `KEEP` | Tests all FastAPI REST endpoints using TestClient. |
| `tests/test_migration_safety.py` | 5,108 | `KEEP / REFACTOR` | Tests migration dry-run safety and schema idempotency; clean unused imports. |
| `tests/test_monthly_backup_orchestrator.py` | 6,671 | `KEEP` | Tests backup orchestration and notification triggering. |
| `tests/test_monthly_backup_service.py` | 11,603 | `KEEP` | Tests tri-snapshot backup creation, Drive upload, and SHA256 checksums. |
| `tests/test_multi_agent_system.py` | 3,468 | `KEEP` | Tests agent registry, supervisor routing, and SQL tool safety guardrails. |
| `tests/test_restore_from_backup.py` | 6,886 | `KEEP / REFACTOR` | Tests disaster recovery restore verification; clean unused imports. |
| `tests/test_rollover.py` | 2,665 | `KEEP` | Tests monthly rollover archiving and tab reset. |
| `tests/test_rollover_lifecycle.py` | 4,508 | `KEEP / REFACTOR` | Tests complete rollover lifecycle and active sheet switching; clean unused imports. |
| `tests/test_sql_security_advanced.py` | 5,019 | `KEEP` | Tests SQL injection protection and disallowed keyword blocking. |
| `tests/test_sync.py` | 3,890 | `KEEP` | Tests Google Sheets and SQLite sync reconciliation logic. |
| `tests/test_transactions.py` | 3,439 | `KEEP` | Tests transaction repository queries and status transitions. |
| `tests/test_upsert_integrity.py` | 6,262 | `KEEP` | Tests idempotency and upsert conflict resolution. |

### Frontend Source (`frontend/src/`)
| File | Size (Bytes) | Classification | Purpose & Dependency Evidence |
| :--- | :--- | :--- | :--- |
| `frontend/src/App.css` | 2,891 | `DELETE` | **Confirmed Obsolete**: Starter boilerplate from Vite `create-vite` counter/hero sample. Unreferenced anywhere in project. |
| `frontend/src/assets/hero.png` | 13,057 | `DELETE` | **Confirmed Obsolete**: Unreferenced template asset image. |
| `frontend/src/assets/react.svg` | 4,126 | `DELETE` | **Confirmed Obsolete**: Unreferenced template logo. |
| `frontend/src/assets/vite.svg` | 8,709 | `DELETE` | **Confirmed Obsolete**: Unreferenced template logo. |
| `frontend/src/App.tsx` | 4,796 | `KEEP / REFACTOR` | Top-level React component managing navigation and modals; fix effect dependency linting. |
| `frontend/src/index.css` | 525 | `KEEP` | Authoritative CSS stylesheet importing Tailwind CSS v4 and defining base scrollbars and typography. |
| `frontend/src/main.tsx` | 230 | `KEEP` | Application React 18 DOM mount point. |
| `frontend/src/lib/api.ts` | 4,307 | `KEEP / REFACTOR` | Typed API client for FastAPI backend; clean unused catch variable. |
| `frontend/src/types/index.ts` | 2,722 | `KEEP` | TypeScript type declarations for transactions, summaries, budgets, and agents. |
| `frontend/src/components/layout/Header.tsx` | 2,472 | `KEEP` | Application top header with month selector and quick actions. |
| `frontend/src/components/layout/MobileNav.tsx` | 1,837 | `KEEP` | Bottom navigation bar for mobile viewports. |
| `frontend/src/components/layout/Sidebar.tsx` | 3,585 | `KEEP` | Desktop sidebar navigation component. |
| `frontend/src/components/modals/AddExpenseModal.tsx` | 8,024 | `KEEP / REFACTOR` | Modal dialog for creating manual expenses; **Fix React Hook ordering violation** and remove unused icon imports. |
| `frontend/src/components/modals/ReceiptDrawer.tsx` | 6,217 | `KEEP` | Slide-over drawer displaying receipt image and line items. |
| `frontend/src/components/screens/DashboardScreen.tsx` | 14,987 | `KEEP / REFACTOR` | Screen A (KPI summary, spending trends, alerts); clean unused imports. |
| `frontend/src/components/screens/ExpensesScreen.tsx` | 9,187 | `KEEP / REFACTOR` | Screen B (Transaction ledger, filters, search); clean unused imports. |
| `frontend/src/components/screens/InboxScreen.tsx` | 10,008 | `KEEP / REFACTOR` | Screen C (Approval inbox triage); clean unused imports. |
| `frontend/src/components/screens/AssistantScreen.tsx` | 9,355 | `KEEP / REFACTOR` | Screen D (Multi-agent AI conversational chat); clean unused imports. |
| `frontend/src/components/screens/ReportsScreen.tsx` | 4,467 | `KEEP / REFACTOR` | Screen E (Category breakdown and CSV export); clean unused imports and variables. |
| `frontend/src/components/screens/BudgetsScreen.tsx` | 10,916 | `KEEP / REFACTOR` | Screen F (Budget limit setting and pace gauge); clean unused imports. |
| `frontend/src/components/screens/BackupScreen.tsx` | 5,868 | `KEEP / REFACTOR` | Screen G (Backup health and instant backup trigger); clean unused imports and variables. |
| `frontend/src/components/screens/SettingsScreen.tsx` | 7,584 | `KEEP / REFACTOR` | Screen H (Settings and integration status); clean unused imports. |

### Frontend Public & Config (`frontend/public/`, `frontend/`)
| File | Size (Bytes) | Classification | Purpose & Dependency Evidence |
| :--- | :--- | :--- | :--- |
| `frontend/public/icons.svg` | 5,031 | `DELETE` | **Confirmed Obsolete**: Starter SVG containing Discord, Bluesky, Social icons; unreferenced anywhere in app. |
| `frontend/public/favicon.svg` | 9,522 | `KEEP` | Authoritative application favicon referenced in `frontend/index.html`. |
| `frontend/.gitignore` | 253 | `KEEP` | Ignores `node_modules` and `dist`. |
| `frontend/.oxlintrc.json` | 245 | `KEEP` | Oxlint fast linter configuration. |
| `frontend/README.md` | 1,278 | `KEEP` | Frontend documentation. |
| `frontend/index.html` | 388 | `KEEP` | HTML entry point. |
| `frontend/package.json` | 763 | `KEEP / REFACTOR` | Frontend manifest; remove unused dependencies (`clsx`, `tailwind-merge`). |
| `frontend/package-lock.json` | 95,462 | `KEEP / REFACTOR` | Frontend dependency lock file; update after removing unused packages. |
| `frontend/postcss.config.js` | 91 | `KEEP` | PostCSS config configuring `@tailwindcss/postcss` and `autoprefixer`. |
| `frontend/tailwind.config.js` | 1,434 | `KEEP` | Authoritative Tailwind color palette (`cream`, `terracotta`, `sage`, `amber`, etc.) and typography. |
| `frontend/tsconfig.app.json` | 659 | `KEEP` | TypeScript app compilation configuration. |
| `frontend/tsconfig.json` | 119 | `KEEP` | Root TypeScript project reference configuration. |
| `frontend/tsconfig.node.json` | 558 | `KEEP` | TypeScript Node / Vite build config. |
| `frontend/vite.config.ts` | 305 | `KEEP` | Vite configuration with React plugin and `/api` reverse proxy. |

### Documentation (`docs/`) & CI (`.github/workflows/`)
| File | Size (Bytes) | Classification | Purpose & Dependency Evidence |
| :--- | :--- | :--- | :--- |
| `docs/AI_AGENT_ARCHITECTURE.md` | 15,674 | `KEEP` | Technical documentation of multi-agent supervisor, registry, and tools. |
| `docs/CURRENT_ARCHITECTURE.md` | 15,847 | `KEEP` | Architecture overview of database, worker, and sync services. |
| `docs/FEATURES_GUIDE.md` | 13,234 | `KEEP` | End-user feature guide for the 8 application screens. |
| `docs/MIGRATION_ROADMAP.md` | 12,902 | `KEEP` | Roadmap documenting the migration to React + FastAPI. |
| `docs/PROPOSED_FOLDER_STRUCTURE.md` | 16,694 | `KEEP` | Reference folder hierarchy and module responsibilities. |
| `docs/TARGET_ARCHITECTURE.md` | 17,465 | `KEEP` | Target architectural specifications and design decisions. |
| `docs/TECHNICAL_DECISIONS.md` | 13,548 | `KEEP` | ADR record detailing architectural choices and trade-offs. |
| `docs/USER_EXPERIENCE_DESIGN.md` | 18,667 | `KEEP` | UI/UX specifications for consumer-grade screens. |
| `.github/workflows/ci.yml` | 898 | `KEEP` | GitHub Actions workflow for automated CI test execution. |
| `data/.gitkeep` | 66 | `KEEP` | Preserves local data directory in git. |

### Protected Untracked Files (Never Delete)
| Path | Status | Reason |
| :--- | :--- | :--- |
| `.env` | `KEEP` | Local environment variables and secrets. |
| `service_account.json` | `KEEP` | Google Cloud Service Account credentials for Sheets and Drive. |
| `data/expense_tracker.db` | `KEEP` | Production SQLite database containing user transactions and line items. |
| `data/backups/*` | `KEEP` | Existing local backup archives and verified SHA256 checksums. |

---

## 2. Files Confirmed Obsolete & Safe to Delete

The following 5 files are verified to be completely unreferenced, unused, and safe to delete without any impact on runtime functionality or test coverage:

1. `frontend/src/App.css` (2,891 bytes)  
   - **Reason**: Starter template stylesheet generated by `npm create vite`. Contains demo styles for `.counter`, `.hero`, `.base`, `.framework`, `.vite`.  
   - **Evidence**: Zero references in `frontend/src/` or `frontend/index.html`. Application styles are completely driven by `frontend/src/index.css` and Tailwind utility classes.  
   - **Tests Depend on It**: No.  
   - **Runtime Impact**: None.

2. `frontend/src/assets/hero.png` (13,057 bytes)  
   - **Reason**: Starter template hero image from Vite template.  
   - **Evidence**: Zero references across the entire codebase.  
   - **Tests Depend on It**: No.  
   - **Runtime Impact**: None.

3. `frontend/src/assets/react.svg` (4,126 bytes)  
   - **Reason**: Starter template React logo.  
   - **Evidence**: Zero references in application code.  
   - **Tests Depend on It**: No.  
   - **Runtime Impact**: None.

4. `frontend/src/assets/vite.svg` (8,709 bytes)  
   - **Reason**: Starter template Vite logo.  
   - **Evidence**: Zero references in application code.  
   - **Tests Depend on It**: No.  
   - **Runtime Impact**: None.

5. `frontend/public/icons.svg` (5,031 bytes)  
   - **Reason**: Starter template icon sprite containing Discord, Bluesky, Social, and X icons.  
   - **Evidence**: Zero `<use href="/icons.svg#...">` references in `frontend/src/` or `index.html`. All icons in the application use `lucide-react`, and the tab favicon uses `/favicon.svg`.  
   - **Tests Depend on It**: No.  
   - **Runtime Impact**: None.

6. `__pycache__/` and `*.pyc` across the repository  
   - **Reason**: Compiled Python bytecode caches.  
   - **Evidence**: Ephemeral build artifacts automatically re-created by Python.  
   - **Runtime Impact**: None.

---

## 3. Files Confirmed Duplicate — Resolution & Authority

During the architectural transition, complementary layers were established between the FastAPI web API and the background operational daemon. Our analysis confirms that these are **distinct, purposeful layers rather than redundant duplicates**:

### A. Repositories: `backend/repositories/` vs `database/repositories/`
- **`backend/repositories/`** (Authoritative for FastAPI Web App):
  - Uses **SQLAlchemy 2.0 ORM** with session transactions (`db: Session`).
  - Handles web request pagination, DTO mapping, and frontend filtering.
  - Required by `backend/services/*` and FastAPI endpoints.
- **`database/repositories/`** (Authoritative for Worker, Rollover & Disaster Recovery):
  - Uses **raw `sqlite3.Row` connections** with zero ORM overhead.
  - Provides thread-safe, fast bulk ingestion, audit logging, and rollover state mutations.
  - Required by `backend/workers/sync_worker.py`, `services/monthly_backup_service.py`, `services/monthly_rollover_service.py`, and the test suite.
- **Verdict**: **KEEP BOTH**. They address different runtime constraints (web ORM vs headless daemon persistence).

### B. Configuration: `backend/core/config.py` vs `config.py`
- **`backend/core/config.py`** (Authoritative for Web API):
  - Uses `pydantic_settings.BaseSettings` for typed environment variable loading.
  - Configures CORS origins, API prefix, and database URLs.
- **`config.py`** (Authoritative for Operational Engine):
  - Contains Google Drive folder IDs, Google Sheet names, column index maps, and file path constants.
  - Imported directly by 18 modules across `services/`, `scripts/`, and `database/`.
- **Verdict**: **KEEP BOTH**. Root `config.py` remains the operational contract for background worker and Google integrations.

### C. Workers: `worker.py` vs `backend/workers/sync_worker.py`
- **`backend/workers/sync_worker.py`** (Authoritative Engine):
  - Contains the complete 465-line `SyncWorker` engine class, AI extraction loops, and Google Sheets reconciliation.
- **`worker.py`** (Authoritative CLI Runner & Compatibility Shim):
  - Contains backward-compatible type exports (`COL`, `CATEGORIES`, `BillItem`, `ExpenseExtraction`).
  - Directly invoked by `start_worker.sh` and the systemd unit `scripts/expense-worker.service`.
  - Directly imported by integration tests `tests/test_sync.py` and `tests/test_database.py`.
- **Verdict**: **KEEP BOTH**. `worker.py` delegates execution directly to `backend.workers.SyncWorker`.

---

## 4. Unused Dependencies Proposed for Removal

### Python (`requirements.txt`)
- **`alembic`**:
  - **Evidence**: `alembic` is imported by 0 Python files in the repository. Schema versioning and migration are handled by the custom, verified migration runner in `database/migrations/runner.py`.
  - **Proposed Action**: Remove `alembic` from `requirements.txt`.

### Frontend (`frontend/package.json`)
- **`clsx`**:
  - **Evidence**: 0 imports across all `frontend/src/` files.
  - **Proposed Action**: Remove `clsx` from `dependencies`.
- **`tailwind-merge`**:
  - **Evidence**: 0 imports across all `frontend/src/` files.
  - **Proposed Action**: Remove `tailwind-merge` from `dependencies`.

---

## 5. Code Quality & Technical Debt Refactoring Plan

1. **Fix React Hook Ordering Violation in `frontend/src/components/modals/AddExpenseModal.tsx`**:
   - Move `if (!isOpen) return null;` after the `useState` hook declarations to eliminate the 8 React Hook order errors detected by Oxlint.
2. **Clean Unused Imports & Variables in Frontend**:
   - Remove unused icons (`Sparkles`, `Check`, `UploadCloud`) from `AddExpenseModal.tsx`.
   - Remove unused imports (`ExternalLink`, `TransactionItem`) from `DashboardScreen.tsx`.
   - Remove unused imports (`X`, `Inbox`) from `InboxScreen.tsx`.
   - Remove unused imports (`CheckCircle`, `AlertCircle`) and unused variables (`loading`, `res`) from `BackupScreen.tsx`.
   - Remove unused imports from `BudgetsScreen.tsx`, `AssistantScreen.tsx`, `SettingsScreen.tsx`, `ReportsScreen.tsx`, and `ExpensesScreen.tsx`.
   - Clean unused catch variable in `frontend/src/lib/api.ts`.
3. **Clean Unused Imports in Backend Modules**:
   - Clean unused typing and module imports across `backend/core/config.py`, `backend/core/database.py`, `backend/main.py`, `backend/models/models.py`, `backend/api/schemas/schemas.py`, `backend/services/*`, `backend/repositories/*`, `backend/ai/agents/*`, and `services/*`.
4. **Update Documentation**:
   - Update `flow.txt` to remove obsolete Streamlit references and replace with the modern React + FastAPI + Multi-Agent architecture diagram.
   - Refine `README.md` to ensure complete accuracy.

---

## 6. Potential Risks & Safety Mitigations

| Risk | Mitigation |
| :--- | :--- |
| Accidental deletion of production database or user data | Strict prohibition in Phase 9 against modifying `data/*.db` or `data/backups/*`. Verified by git status and file system checks. |
| Accidental removal of operational scripts | Retaining all systemd services, disaster recovery restore scripts, and CLI utilities in `scripts/`. |
| Broken systemd or background worker execution | Retaining `worker.py` as backward-compatible entry point for `scripts/expense-worker.service` and `start_worker.sh`. |
| Ingestion or rollover failure | Retaining `database/connection.py`, `database/repositories/*`, and `services/*` operational layer intact. |
| Regression in test coverage | Running the complete 88-test test suite after cleanup and verifying 100% pass rate. |
| Frontend build regression | Running `tsc -b && vite build` and Oxlint after every frontend cleanup step. |

---

## 7. Approval & Deletion Execution Checklist

- [x] Complete file inventory and reference mapping completed.
- [x] Pre-cleanup baseline tests executed: **88 tests passed in 41.68s**.
- [x] Pre-cleanup frontend build verified: **Vite build succeeded in 1.31s**.
- [x] Cleanup branch `chore/repository-cleanup` active with pre-cleanup modifications preserved.
- [x] Group 1: Delete confirmed obsolete frontend assets and styles (`App.css`, `hero.png`, `react.svg`, `vite.svg`, `icons.svg`).
- [x] Group 2: Remove unused dependencies from `package.json` (`clsx`, `tailwind-merge`) and `requirements.txt` (`alembic`).
- [x] Group 3: Refactor frontend components (fix Hook ordering in `AddExpenseModal.tsx`, remove unused imports).
- [x] Group 4: Refactor backend Python modules (remove unused imports).
- [x] Group 5: Update documentation (`flow.txt`).
- [x] Group 6: Run full regression test suite, frontend build, and backend health checks.

---

## 8. Post-Cleanup Regression Results

### 1. Test Suite Execution
- **Command**: `.venv/bin/python -m unittest discover -s tests -p 'test_*.py'`
- **Total Tests Discovered**: 88
- **Passed**: 88
- **Failed**: 0
- **Skipped**: 0
- **Execution Time**: 70.80s
- **Status**: **100% PASS**

### 2. Frontend Production Build
- **Command**: `npm run build` (`tsc -b && vite build`)
- **Status**: **SUCCESS**
- **Modules Transformed**: 2,543 modules
- **Build Time**: 1.39s
- **Output Artifacts**:
  - `dist/index.html` (0.48 kB)
  - `dist/assets/index-Bhrp5nIt.css` (25.78 kB)
  - `dist/assets/index-ZrTHfska.js` (734.98 kB)
- **Linter Status**: Oxlint errors reduced from 8 to 0 (all React Hook order errors resolved).

### 3. Backend & API Endpoint Verification
- **Command**: Verification via `TestClient(app)`
- **`/api/health`**: `{"status": "healthy", "version": "2.0.0", "database": "sqlite_wal", "service": "BPS Expense API"}` (HTTP 200)
- **`/` (SPA Route)**: Mounted and served static `index.html` (HTTP 200, `text/html`)
- **`/api/v1/ai/agents`**: 6 agents registered (`agent_categorisation`, `agent_receipt_vision`, `agent_financial_insights`, `agent_budget_planner`, `agent_conversational_assistant`, `agent_data_health`)
- **`/api/v1/settings`**: Integration health verified (`telegram: true, google_sheets: true, google_drive: true, macro_droid: true`)
- **`/api/v1/dashboard/summary`**: HTTP 200 OK
- **`/api/v1/transactions`**: HTTP 200 OK
- **`/api/v1/backup/status`**: `{"status": "Protected & Verified"}` (HTTP 200)

### 4. Data Safety Verification
- SQLite database (`data/expense_tracker.db`): Preserved intact.
- Backup snapshots (`data/backups/*`): Preserved intact.
- Credentials (`.env`, `service_account.json`): Preserved intact.

