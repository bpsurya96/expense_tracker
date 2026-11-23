# Migration Strategy & Phased Implementation Roadmap: ezExpense

## Executive Summary

This document evaluates three strategic architectural migration paths and defines a zero-downtime, zero-data-loss phased implementation roadmap for transitioning ezExpense into a modern, multi-agent AI personal finance application.

---

## 1. Evaluation of Strategic Migration Options

| Criteria | Option A: Continue with Streamlit & Patch UI | Option B: Gradual Dual-Run Migration (FastAPI + React) *(Recommended)* | Option C: Big-Bang Complete Rewrite |
| :--- | :--- | :--- | :--- |
| **Description** | Keep Streamlit as the sole UI; attempt to fix UX deficits with additional CSS injection and Streamlit custom components. | Build a FastAPI backend wrapping existing services, introduce React + Vite frontend incrementally, run both alongside each other until parity is verified. | Discard existing code; rewrite frontend, backend, database schema, and integrations from scratch. |
| **Advantages** | • Lowest upfront coding effort.<br>• No new tech stack required. | • **Zero Risk of Operational Data Loss**: Existing SQLite DB, worker, and Apps Script run uninterrupted.<br>• **Dual-Run Verification**: Streamlit remains fully functional during migration.<br>• **Consumer-Grade UI**: Fast, responsive, mobile-ready React SPA.<br>• **Modular AI Architecture**: Clean multi-agent supervisor. | • Completely fresh codebase with no legacy compromises. |
| **Disadvantages** | • Fundamental Streamlit architectural limitations remain (page reruns, blocking UI, fragile CSS hacks, poor mobile UX).<br>• Monolithic AI prompt remains coupled to UI.<br>• No REST API for future extensions. | • Requires coordinating two parallel UI layers during migration phases. | • **Extreme Risk of Regressions**: High probability of breaking MacroDroid SMS forwarding, Telegram webhooks, or receipt filing.<br>• Extended downtime.<br>• Existing 74 passing tests must all be rewritten. |
| **Complexity** | Low | Moderate (Well-structured) | Very High |
| **Maintenance Cost** | High (constant battle with Streamlit styling and reruns) | Low (industry-standard decoupled architecture) | Unknown / High |
| **Data Safety Risk** | Low | **Zero (Protected by automated pre-flight backups)** | Very High (risk of schema mismatches) |
| **Scalability** | Poor | Excellent (PostgreSQL-ready, mobile-app ready) | Excellent |

### Strategic Recommendation: **Option B (Gradual Dual-Run Migration)**
Option B delivers modern consumer-grade UX and extensible multi-agent AI without endangering the rock-solid Telegram and Google Sheets workflows currently in production.

---

## 2. Phased Implementation Roadmap

```text
┌─────────────────────────────────────────────────────────────────────────────┐
│                          PHASED IMPLEMENTATION TIMELINE                     │
├─────────────────┬─────────────────┬─────────────────┬───────────────────────┤
│    Phase 1      │    Phase 2      │    Phase 3      │   Phase 4 & 5         │
│  Backend & API  │  React Frontend │ Multi-Agent AI  │ Budgets & Retirement  │
│   Foundation    │  Core Screens   │  Orchestration  │ of Legacy Streamlit   │
├─────────────────┼─────────────────┼─────────────────┼───────────────────────┤
│ • FastAPI App   │ • Vite + React  │ • Agent Registry│ • Budget Service      │
│ • SQLAlchemy    │ • Tailwind CSS  │ • 6 Discrete    │ • Data Safety Hub     │
│   Entities      │ • Dashboard     │   Agents        │ • End-to-End Tests    │
│ • Wrap Services │ • Expenses Page │ • Model Adapter │ • Deprecate Streamlit │
│ • 100% Test     │ • Inbox Triage  │ • Guardrails &  │ • Documentation       │
│   Parity        │ • Optimistic UI │   Grounding     │   Finalization        │
└─────────────────┴─────────────────┴─────────────────┴───────────────────────┘
```

---

### Phase 1: API Foundation & Service Layer Wrapping (Backend Core)
**Goal**: Establish the FastAPI backend and expose the existing verified SQLite data and services through clean REST endpoints, with zero changes to existing database records or cloud integrations.

- **Tasks**:
  1. Initialize `backend/` directory structure and virtual environment dependencies (`fastapi`, `uvicorn`, `sqlalchemy>=2.0`, `alembic`, `pydantic>=2.0`).
  2. Implement `backend/core/config.py` using Pydantic `BaseSettings` (maintaining 100% backwards compatibility with existing `.env` variables).
  3. Define SQLAlchemy 2.0 declarative models matching the existing 9 SQLite tables without mutating existing column schemas.
  4. Wrap existing services (`GoogleSheetsService`, `SyncService`, `MonthlyBackupService`, `ActiveSpreadsheetManager`) into backend domain services.
  5. Create FastAPI version 1 routers:
     - `GET /api/v1/dashboard/summary` (KPIs, spending trend data).
     - `GET /api/v1/transactions` (paginated, sorted, filtered transactions).
     - `GET /api/v1/inbox` (items awaiting approval or input).
     - `POST /api/v1/inbox/{txn_id}/approve` (approves transaction, updates SQLite, syncs to Google Sheets).
     - `POST /api/v1/inbox/{txn_id}/reject` (ignores transaction).
  6. Verify all 74 existing unit tests pass alongside new API endpoint integration tests.
- **Verification Gate**:
  - Existing Streamlit (`streamlit run app.py`) and FastAPI (`uvicorn backend.main:app`) both query `data/expense_tracker.db` simultaneously without locking issues under WAL mode.

---

### Phase 2: Modern React Frontend (Core Experience)
**Goal**: Build a fast, warm, consumer-grade React Single-Page Application (SPA) replacing the primary read/write functions of Streamlit.

- **Tasks**:
  1. Initialize `frontend/` using Vite, React 18, and TypeScript.
  2. Configure Tailwind CSS with the warm ezExpense color palette (`#fbf9f5`, `#c26d3d`, `#2d7a4f`).
  3. Install and configure shadcn/ui primitives (`Button`, `Card`, `Dialog`, `Badge`, `Progress`, `Table`).
  4. Build responsive navigation shell (`Sidebar` for desktop, `MobileNav` bottom bar for phones).
  5. Implement **Screen A: Home Dashboard**:
     - Metric KPI cards (Total spent, Remaining budget, Pending review count, Backup health).
     - Spending wave trend chart using Recharts.
     - Category ranking progress bars.
     - Recent activity feed.
  6. Implement **Screen B: Expenses Ledger**:
     - Fast client-side search across merchants, notes, and receipt line items.
     - Date-grouped ledger view with category icons and receipt thumbnail pills.
     - Side drawer for inspecting high-resolution receipt images and parsed grocery line items.
     - Manual Add/Edit Expense modal dialog.
  7. Implement **Screen C: Inbox & Approval Triage**:
     - Human-in-the-loop review cards.
     - Visual mismatch indicator when bill total differs from bank debit.
     - 1-click optimistic approval actions.
- **Verification Gate**:
  - Approving a transaction in the React UI immediately reflects in the Google Sheet `Approved` tab and in the SQLite database.

---

### Phase 3: Multi-Agent AI System & Model Abstraction
**Goal**: Decouple the monolithic Ollama prompt into a modular multi-agent system with task-specialized models, strict read-only tool guardrails, and an extensible agent registry.

- **Tasks**:
  1. Implement `backend/ai/model_adapter.py` connecting to local Ollama (`localhost:11434`) with fallback handling.
  2. Implement `backend/ai/base_agent.py` and `backend/ai/registry.py` with `@register_agent` decorator.
  3. Build the **Agent Supervisor**:
     - Deterministic fast-path engine (keyword rules, template spend queries).
     - Intent classifier and semantic router.
     - Context and IST date assembler.
  4. Build discrete agents:
     - `CategorisationAgent`: Fast 3B model for merchant normalization and duplicate detection.
     - `ReceiptProcessingAgent`: Vision model for receipt OCR, line-item parsing, and confidence scoring.
     - `FinancialInsightsAgent`: 7B model executing AST-validated read-only SQL queries.
     - `ConversationalFinanceAgent`: Multi-turn dialogue agent with follow-up memory.
     - `DataHealthAgent`: Read-only backup auditor.
  5. Implement the `ToolShield`:
     - AST SQL parser enforcing `SELECT`-only, table whitelisting, and `LIMIT 100`.
     - Output grounding checker ensuring financial numbers are verified against database records.
  6. Implement **Screen D: AI Financial Assistant** in the React frontend with interactive citations and dynamic Recharts embeds.
- **Verification Gate**:
  - Run benchmark test suite of 25 realistic user questions; verify 100% adherence to read-only constraints and zero ungrounded financial figures.

---

### Phase 4: Budget Management & Non-Technical Data Health Hub
**Goal**: Implement proactive budget pacing, intuitive alert thresholds, and a stress-free data health center.

- **Tasks**:
  1. Add `budgets` table via Alembic migration (`database/versions/002_add_budgets_table.py`).
  2. Implement `BudgetService` computing daily run-rate, percentage spent, and threshold alerts.
  3. Implement **Screen F: Budget Management**:
     - Overall monthly pacing bar with days elapsed vs budget utilized.
     - Category limit cards with color-coded warning indicators.
  4. Implement **Screen G: Backup & Data Management**:
     - Non-technical health card: *"All data backed up • Last backup: Today 02:00 AM"*.
     - One-click `[Backup Everything Now]` modal with live verification checklist.
     - Guided disaster recovery wizard with mandatory dry-run and pre-restore safety copy.
  5. Implement **Screen E: Reports & Analytics**:
     - Hierarchical category treemap.
     - One-click export to Excel, CSV, and PDF summary.
  6. Implement **Screen H: Settings**:
     - Currency selection, custom categories, AI model picker, and connection status cards.
- **Verification Gate**:
  - Trigger backup from the new UI; verify SHA-256 match, Google Drive upload, and zero data loss. Execute dry-run restore successfully.

---

### Phase 5: Verification, Parallel Running & Streamlit Sunset
**Goal**: Run both systems in parallel to achieve 100% user confidence, then cleanly archive legacy Streamlit components.

- **Tasks**:
  1. Execute dual-run test for 1 full week: monitor Android SMS ingestion, Telegram approvals, and web UI ledger updates.
  2. Verify that all 74 unit tests and new API integration tests pass with 100% consistency.
  3. Archive `app.py` and `streamlit_pages/` into `legacy/streamlit/` for historical reference.
  4. Create a single master startup runner (`scripts/start_all.sh` or Python runner) that launches FastAPI backend, background sync worker, and serves the optimized React SPA.
  5. Update `README.md` with modern architecture documentation and non-technical user guide.

---

## 3. Risk Management & Rollback Strategy

| Identified Risk | Severity | Mitigation & Rollback Plan |
| :--- | :--- | :--- |
| **Accidental operational data corruption or loss during migration** | **Critical** | **Strict Safeguard**: An automated pre-flight backup (Google Drive copy + local SQLite copy with SHA-256) is executed before touching any data. No migration script drops or modifies existing transaction columns. |
| **Breakage of Android MacroDroid SMS ingestion** | **High** | MacroDroid communicates exclusively with Google Apps Script. `scripts/apps_script.js` is preserved untouched. The backend only reads the Google Sheet `Inbox Queue` via the verified `GoogleSheetsService`. |
| **Telegram approval button failures** | **High** | The Apps Script Web App continues to handle Telegram inline callbacks independently. State changes are synced to SQLite via the worker. |
| **Local GPU out-of-memory (OOM) during AI inference** | **Medium** | All receipt images are downsized to 1280x1280 via Pillow before model ingestion. Heterogeneous model tiers (3B for classification, 7B for reasoning) prevent memory exhaustion on 6GB VRAM GPUs (RTX 4050). |
| **User prefers previous UI during transition** | **Low** | The Streamlit application (`app.py`) remains 100% functional throughout Phases 1-4. The user can revert to running `streamlit run app.py` at any point with zero downtime. |
