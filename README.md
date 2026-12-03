# BPS Expense — Personal Bookkeeping & Multi-Agent AI Financial Suite

An automated, local-first personal finance platform designed for non-technical users. Combines Android bank SMS ingestion, Telegram interactive approval cards, local Ollama vision extraction, permanent SQLite storage, Two-Tab Google Sheets synchronization, verified monthly backups, and a **modern consumer-grade React + FastAPI web application powered by a Multi-Agent AI System**.

---

## 🌟 Key Features

### 1. Modern Web Application (React 18 + Vite + Tailwind CSS v4)
- **Zero Technical Jargon**: Designed specifically for non-technical users with intuitive screens, clear action buttons, and transparent feedback.
- **Consumer-Grade UI Theme**: Warm ezBookkeeping aesthetic (`#fbf9f5` cream background, `#c26d3d` terracotta brand accent, card-based layouts).
- **8 Dedicated User Screens**:
  - **Screen A (Dashboard)**: Monthly spend, income, budget pacing gauge, spending wave trend chart, category progress bars, pending transaction alerts, and quick AI insights.
  - **Screen B (Expenses)**: Date-grouped transaction ledger, typeahead search, category filtering chips, manual expense modal, and receipt attachment drawer.
  - **Screen C (Inbox & Triage)**: 1-click approve/reject cards for incoming SMS/bills, visual amount mismatch badges (e.g. coupon/tip differences), and editable merchant/category fields.
  - **Screen D (AI Assistant)**: Conversational financial chat with starter chips, verified SQL execution badges, and embedded Recharts charts.
  - **Screen E (Reports & Analytics)**: Category breakdown tables, monthly spending wave trends, and 1-click CSV export.
  - **Screen F (Budget Management)**: Category-wise limit configuration, real-time month pacing tracker, and visual Healthy / Warning / Over Budget status tags.
  - **Screen G (Backup & Data Health)**: Non-technical "Backup Now" trigger, data health audit card, and clear explanation of the triple-verification backup pipeline.
  - **Screen H (Settings)**: Currency configuration, local Ollama model selector, and live integration status health checks (Sheets, Drive, Telegram).

### 2. Extensible Multi-Agent AI Architecture (`backend/ai/`)
- **Central Agent Supervisor (`AgentSupervisor`)**: Deterministic fast-path routing (bypasses LLM for simple queries and known rules), intent classification, context aggregation, safety validation, and clear structured answers.
- **Dynamic Plugin Agent Registry (`@register_agent`)**: Add new agents simply by decorating any `BaseAgent` subclass with `@register_agent` without modifying supervisor core logic.
- **6 Discrete Specialized Agents**:
  1. **Categorisation Agent**: Runs deterministic Indian bank SMS parsing & SQLite category rules first; falls back to `fast_classifier` (`qwen3.5:4b`) only when ambiguous.
  2. **Receipt Processing Agent**: Uses PaddleOCR + `vision` (`qwen2.5vl:7b`) for receipt images and `fast_classifier` (`qwen3.5:4b`) for lightweight text-only extraction.
  3. **Financial Insights Agent**: Uses deterministic SQL fast-paths first, `main_chat` (`qwen2.5:7b`) for standard NL-to-SQL, and `reasoning` (`deepseek-r1:8b`) for complex multi-step analysis.
  4. **Budget Planning Agent**: Computes budget pacing deterministically first; uses `reasoning` (`deepseek-r1:8b`) only for complex rebalancing recommendations.
  5. **Conversational Finance Agent**: Orchestrates domain agents and handles general conversational finance Q&A via `main_chat` (`qwen2.5:7b`).
  6. **Backup & Data Health Agent**: Performs deterministic integrity & backup audits; uses `main_chat` (`qwen2.5:7b`) only when asked to explain errors.
- **Read-Only SQL Safety Tool (`ReadOnlySQLTool`)**: Single authoritative validator permitting only `SELECT` and safe `WITH` queries against allowlisted tables, blocking mutations/comments/multi-statements, enforcing `LIMIT 100`, and running under a SQLite C-level authorizer.

### 3. High-Performance Decoupled Backend (`backend/`)
- **FastAPI + Pydantic v2**: Fully typed asynchronous REST API with auto-generated OpenAPI documentation at `/docs`.
- **SQLAlchemy 2.0 ORM**: Clean repository-service pattern separating business logic from HTTP endpoints and database queries.
- **PostgreSQL-Ready**: Developed on SQLite WAL mode with zero database lock contention; ready to switch to PostgreSQL via connection string change with zero business logic rewrites.

### 4. Background Sync & Ingestion Engine (`backend/workers/`)
- **Two-Tab Google Sheets Integration**: Reads pending transactions from `Inbox Queue`, verifies amounts, and logs verified items to `Approved`.
- **Google Drive Receipt Filing**: Automatically organizes uploaded receipts into hierarchical folders: `Bills/YYYY/MM-Month/Week_WW/YYYY-MM-DD_Amount_Merchant.jpg`.
- **Telegram Interactive Bot**: Dispatches notification cards with inline approval buttons (`Approve`, `Edit`, `Reject`) via Google Apps Script relay.
- **Android MacroDroid SMS Relay**: Captures bank debits on Android phones and forwards them seamlessly to Google Sheets via Webhook.

### 5. Tri-Component Monthly Backup & Archival Engine
- **Triple-Verified Backup**: Google Drive sheet snapshot + SQLite point-in-time backup with SHA-256 and `PRAGMA integrity_check` + ZIP receipt archive with internal manifest.
- **Zero-Data-Loss Guarantee**: Operational data is never wiped unless all backups pass 100% verification checks.
- **Hardened Scripts**: `scripts/clear_data.py` enforces mandatory pre-clear safety backups and confirmation gates.

---

## 📁 Clean Project Layout

```text
Expense_tracker/
├── run.py                         # Unified runner: starts FastAPI and serves React SPA
├── start_app.sh                   # One-click startup script for web application
├── worker.py                      # Background worker daemon (uses backend.workers.SyncWorker)
├── config.py                      # Centralized configuration & environment loader
├── requirements.txt               # Backend Python dependencies
│
├── backend/                       # Modern Decoupled Backend
│   ├── main.py                    # FastAPI application & SPA static file mounting
│   ├── core/                      # Config, logging, and SQLAlchemy 2.0 engine
│   ├── models/                    # 10 Declarative SQLAlchemy data models
│   ├── repositories/              # Database repositories (Transaction, BillItem, Budget, etc.)
│   ├── services/                  # Business logic (Transaction, Approval, Budget, Analytics, Backup)
│   ├── api/                       # REST API v1 routes & Pydantic schemas
│   ├── workers/                   # Modernized sync & queue polling workers
│   └── ai/                        # Multi-Agent AI System
│       ├── base_agent.py          # BaseAgent abstract class & AgentMetadata
│       ├── registry.py            # Dynamic @register_agent registry
│       ├── supervisor.py          # AgentSupervisor router & orchestrator
│       ├── model_adapter.py       # Ollama LLM wrapper with fallback logic
│       ├── tools/                 # Read-only SQL safety validator
│       └── agents/                # 6 Specialized discrete agents
│
├── frontend/                      # Modern React SPA
│   ├── package.json               # Node.js dependencies (Vite 8, React 18, Tailwind v4, Recharts)
│   ├── vite.config.ts             # Vite configuration with proxy to FastAPI
│   ├── src/
│   │   ├── components/            # Layout, Screen A-H components, and Modals
│   │   ├── lib/api.ts             # Typed REST API client
│   │   ├── types/index.ts         # TypeScript data contracts
│   │   └── App.tsx                # Main SPA navigation shell
│   └── dist/                      # Pre-compiled static assets served by backend
│
├── docs/                          # Architecture & User Documentation
│   ├── FEATURES_GUIDE.md          # Comprehensive User Manual & Feature Guide
│   ├── CURRENT_ARCHITECTURE.md    # Legacy system assessment & component dependency map
│   ├── TARGET_ARCHITECTURE.md     # Decoupled 3-tier target architecture specification
│   ├── USER_EXPERIENCE_DESIGN.md  # Non-technical design system & screens A-H layouts
│   ├── AI_AGENT_ARCHITECTURE.md   # Multi-agent supervisor, registry, & safety specifications
│   ├── PROPOSED_FOLDER_STRUCTURE.md # Clean workspace layout & responsibility breakdown
│   ├── MIGRATION_ROADMAP.md       # Zero-downtime phased migration strategy
│   └── TECHNICAL_DECISIONS.md     # Architecture Decision Records (ADRs)
│
├── database/                      # SQLite schema, migrations & repositories
├── services/                      # Services (Google Sheets, Drive, Backups)
├── scripts/                       # Operational utilities (backup CLI, restore, Apps Script relay)
├── data/                          # SQLite database & timestamped verified backup snapshots
└── tests/                         # 88 Unit & Integration tests (100% test parity)
```

---

## 🚀 Getting Started

### 1. Prerequisites
- **Python 3.10+** (WSL2 Ubuntu recommended for backend & worker)
- **Node.js 20+** & **npm** (for frontend development)
- **Ollama on Windows** (for native NVIDIA GPU acceleration) with role-based models pulled manually:
  ```powershell
  ollama pull qwen2.5:7b
  ollama pull deepseek-r1:8b
  ollama pull qwen3.5:4b
  ollama pull qwen2.5vl:7b
  ollama pull qwen3-embedding:0.6b
  ```
- *(Optional)* **PaddleOCR 3.x** in a separate WSL2 virtual environment (`.venv-ocr`):
  ```bash
  ./scripts/setup_ocr_env.sh
  ```
- Google Service Account (`service_account.json`) with Google Sheets and Google Drive permissions.

See [docs/LOCAL_AI_AND_OCR_SETUP.md](docs/LOCAL_AI_AND_OCR_SETUP.md) for Windows Ollama configuration, WSL2 networking, firewall rules, model roles, and troubleshooting.

### 2. Environment Setup
Create your `.env` configuration file:
```bash
cp .env.example .env
```
Ensure your Google Service Account key is placed at `service_account.json`.

### 3. Launching BPS Expense
To launch the application:
```bash
# Option A: Using the startup script
./start_app.sh

# Option B: Directly via Python
source .venv/bin/activate
python3 run.py
```
Open **[http://localhost:8000](http://localhost:8000)** in your browser!
- **Interactive UI**: [http://localhost:8000](http://localhost:8000)
- **API Documentation**: [http://localhost:8000/docs](http://localhost:8000/docs)

### 4. Running the Background Sync Worker
To poll Google Sheets and process receipts automatically:
```bash
source .venv/bin/activate
python3 worker.py
```

---

## 🧪 Comprehensive Test Suite

Run the full 88-test test suite covering legacy integrations, FastAPI REST endpoints, and multi-agent AI safety:

```bash
source .venv/bin/activate
python3 -m unittest discover -s tests -p "test_*.py"
```

All 88 tests pass:
- **74 Integration Tests**: Google Sheets sync, Drive filing, two-tab rollover, monthly backups, and SQLite migrations.
- **8 FastAPI REST Endpoint Tests**: Health, Dashboard metrics, Transaction CRUD, Inbox approvals, and Budget updates.
- **6 Multi-Agent AI Tests**: Categorisation Agent, Vision Agent, Insights Agent, Budget Agent, Conversational Assistant, and AST SQL sandbox security.

---

## 📖 Additional Documentation

For an in-depth walkthrough of every feature, see:
- [docs/FEATURES_GUIDE.md](docs/FEATURES_GUIDE.md): Complete feature guide for non-technical users.
- [docs/LOCAL_AI_AND_OCR_SETUP.md](docs/LOCAL_AI_AND_OCR_SETUP.md): Windows Ollama, WSL2 connectivity, PaddleOCR setup, and troubleshooting guide.
- [docs/TARGET_ARCHITECTURE.md](docs/TARGET_ARCHITECTURE.md): Technical architecture specification.
- [docs/AI_AGENT_ARCHITECTURE.md](docs/AI_AGENT_ARCHITECTURE.md): Multi-agent AI design and tool contracts.
