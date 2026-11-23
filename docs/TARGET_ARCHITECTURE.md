# Target Architecture: Modern AI-Powered Personal Finance Platform

## Executive Summary

The target architecture evolves ezExpense from a monolithic Streamlit prototype into a modern, consumer-grade, local-first web application. It decouples the presentation, business logic, persistence, and AI reasoning layers into an extensible, enterprise-grade architecture.

### Key Objectives
1. **Consumer-Grade Non-Technical Experience**: Eliminate all technical exposure (SQLite, Sheets, Cron, APIs). Provide intuitive screens, interactive cards, and zero page reloads.
2. **Decoupled API Architecture**: Python 3.12 + FastAPI + Pydantic v2 with a clean service-repository pattern.
3. **Responsive Modern Frontend**: React 18 + TypeScript + Vite + Tailwind CSS + shadcn/ui + Recharts.
4. **Extensible Multi-Agent AI System**: Modular Agent Supervisor and Agent Registry supporting multiple open-source models (Ollama / LiteLLM) tailored to specific tasks (OCR vision, categorization, reasoning, dialogue).
5. **Database Independence**: SQLAlchemy 2.0 + Alembic migrations retaining SQLite locally, with zero-rewrite migration readiness for PostgreSQL.
6. **Strict Preservation of Existing Working Assets**: 100% preservation of Android MacroDroid SMS forwarding, Google Apps Script relay, Telegram approval workflows, Google Drive receipt filing, and existing historical transactions.

---

## 1. High-Level Target System Architecture

```mermaid
flowchart TB
    subgraph ClientTier["Client Tier (Consumer Experience)"]
        Browser["Modern Web Browser / Mobile Browser"]
        TelegramClient["Telegram Mobile App"]
    end

    subgraph FrontendApp["Frontend Application (React + Vite SPA)"]
        UIComponents["shadcn/ui + Tailwind CSS Components"]
        Routing["Client-Side Router (TanStack / React Router)"]
        StateData["TanStack Query (Cache, Optimistic Updates, Polling)"]
        Charts["Recharts Visualizations & Trend Analytics"]
    end

    subgraph APITier["Backend API Tier (FastAPI)"]
        APIEndpoints["FastAPI Routers (/api/v1)"]
        AuthMiddleware["Local-First Security & Token Middleware"]
        BackgroundTasks["FastAPI Background Tasks & Worker"]
    end

    subgraph DomainServices["Application & Domain Services"]
        TxnService["Transaction Service"]
        ApprovalService["Approval & Inbox Service"]
        BudgetService["Budget & Limits Service"]
        AnalyticsService["Analytics & Reporting Service"]
        BackupService["Backup & Disaster Recovery Service"]
        IntegrationService["External Integrations Coordinator"]
    end

    subgraph AIAgentSystem["Multi-Agent AI Orchestration Engine"]
        Supervisor["Agent Supervisor & Intent Router"]
        AgentRegistry["Plugin-Style Agent Registry"]
        Agent1["Categorisation Agent (3B)"]
        Agent2["Receipt Vision Agent (Vision)"]
        Agent3["Financial Insights Agent (7B)"]
        Agent4["Budget Planning Agent (7B)"]
        Agent5["Conversational Assistant (7B)"]
        Agent6["Backup & Health Agent"]
        AITools["Controlled Read-Only Tools & Guardrails"]
    end

    subgraph Persistence["Persistence & Storage Layer"]
        SQLAlchemyORM["SQLAlchemy 2.0 ORM & Repositories"]
        AlembicMigrations["Alembic Versioned Migrations"]
        SQLiteDB[("SQLite Database (WAL Mode)\n[PostgreSQL Ready]")]
        FileSystem["Local Storage (Backups, Temp Images, Cache)"]
    end

    subgraph ExternalCloud["Cloud & Mobile Integrations (Preserved)"]
        MacroDroid["Android Device (MacroDroid)"]
        AppsScript["Google Apps Script Relay (Web App)"]
        GSheets["Google Sheets (Two-Tab: Inbox & Approved)"]
        GDrive["Google Drive (Hierarchical Bills & Backups)"]
        TelegramAPI["Telegram Bot API"]
        OllamaEngine["Local Ollama Server (localhost:11434)"]
    end

    %% Communications
    Browser <--> FrontendApp
    FrontendApp <-->|"JSON REST & SSE Streaming"| APITier
    TelegramClient <--> TelegramAPI <--> AppsScript
    MacroDroid -->|"HTTP POST SMS"| AppsScript
    AppsScript <--> GSheets
    AppsScript <--> GDrive

    APITier --> DomainServices
    DomainServices --> SQLAlchemyORM --> SQLiteDB
    DomainServices <--> AIAgentSystem
    AIAgentSystem <--> AITools
    AITools --> SQLAlchemyORM
    AIAgentSystem <--> OllamaEngine

    BackgroundTasks <--> IntegrationService
    IntegrationService <--> GSheets
    IntegrationService <--> GDrive
    IntegrationService <--> AppsScript
```

---

## 2. Technology Stack Selection & Justification

| Layer | Chosen Technology | Version | Rationale & Trade-off |
| :--- | :--- | :--- | :--- |
| **Frontend Framework** | **React + Vite** | React 18+, Vite 5+ | Single-Page Application (SPA) perfectly matched for local-first desktop and mobile browser use. Eliminates Node SSR server overhead required by Next.js. Ultra-fast HMR and seamless build into static assets served directly by FastAPI if desired. |
| **Language (Frontend)** | **TypeScript** | 5.x | Strict type safety for financial entities (amounts, dates, transaction states), preventing runtime UI bugs. |
| **Styling & UI Kit** | **Tailwind CSS + shadcn/ui** | Tailwind v3/v4, Radix primitives | Accessible, customizable, warm aesthetic (retaining ezBookkeeping look). Zero runtime CSS-in-JS overhead. Clean accessible dialogs, drawers, and form controls. |
| **State & Data Fetching** | **TanStack Query (React Query)** | v5 | Automated background cache invalidation, optimistic UI updates for approvals, and window focus refetching. |
| **Charting Library** | **Recharts** | 2.x | Native React SVG rendering, responsive container support, smooth animations, accessible tooltips. Replaces heavy Plotly bundle. |
| **Icons** | **Lucide React** | Latest | Lightweight, modern icon set covering personal finance, categories, status indicators, and AI sparks. |
| **Backend Framework** | **FastAPI** | 0.110+ | High-performance asynchronous Python API, native Pydantic v2 data validation, automated OpenAPI/Swagger documentation, and background task support. |
| **Language (Backend)** | **Python** | 3.12+ | Preserves existing business logic, Google API libraries, Pillow, Ollama client, and unit tests. |
| **Database ORM** | **SQLAlchemy** | 2.0+ (Modern Mapped) | Standardized repository pattern, decoupling business logic from SQL dialect. Supports SQLite now and PostgreSQL later with zero logic changes. |
| **Database Migrations**| **Alembic** | Latest | Version-controlled, reversible database migrations replacing the custom procedural migration runner. |
| **AI Orchestration** | **Modular Python Agent Framework** | Custom / LangGraph compatible | Lightweight supervisor pattern with declarative Pydantic tool schemas. Faster, simpler, and more transparent than heavyweight agent frameworks. |
| **Model Ingestion** | **Ollama + LiteLLM** | Latest | Standardized local inference over `localhost:11434`, supporting heterogeneous models per agent and seamless fallback. |

---

## 3. Frontend Architecture

### 3.1 Component Hierarchy & Layout
```text
src/
├── App.tsx                     # App router, QueryClientProvider, ThemeProvider
├── routes/                     # Page Route Definitions
│   ├── index.tsx               # Dashboard (Home)
│   ├── expenses/               # Expenses Ledger & Management
│   ├── inbox/                  # Inbox Queue & Approval Triage
│   ├── assistant/              # AI Conversational Assistant
│   ├── reports/                # Reports & Analytics Hub
│   ├── budgets/                # Budget Management
│   ├── backup/                 # Data Health & Backup Center
│   └── settings/               # Settings & Configuration
├── components/
│   ├── layout/                 # Shell, Header, Sidebar, MobileDrawer
│   ├── ui/                     # shadcn/ui primitives (Button, Card, Dialog, Badge)
│   ├── transactions/           # TransactionTable, ExpenseModal, ReceiptViewer
│   ├── inbox/                  # ReviewCard, MismatchBadge, QuickApproveToolbar
│   ├── ai/                     # ChatWindow, MessageBubble, SuggestedChips
│   ├── budgets/                # BudgetProgressBar, CategoryLimitCard
│   ├── backup/                 # HealthCard, BackupNowModal, RestoreWizard
│   └── common/                 # MetricCard, DatePicker, EmptyState, ConfirmDialog
├── hooks/                      # Custom React hooks (useTransactions, useAIQuery, useBackup)
├── lib/                        # API client, formatters (currency, dates), constants
└── types/                      # TypeScript interfaces (Transaction, BillItem, AIResponse)
```

### 3.2 Key Frontend Design Principles for Non-Technical Users
- **Human-First Language**: Instead of showing `"Status: WAITING_INPUT"`, the UI displays a warm pill: `"📸 Awaiting Receipt or Note"`. Instead of `"Status: PENDING_APPROVAL"`, show `"⏳ Needs Your Approval"`.
- **Instant Optimistic Actions**: When a user clicks **[Approve]**, the item immediately updates in the UI and moves to the approved list, while the background API sync completes silently.
- **Zero Raw IDs**: Never display Google Drive file IDs or hash hashes as primary columns. Show the merchant name, formatted currency (₹1,420), and thumbnail previews of receipts.
- **Mobile-First Responsiveness**: Responsive layout adapting from wide desktop monitors (with multi-column charts and treemaps) to mobile browsers (collapsible side menu, bottom navigation drawer).

---

## 4. Backend Architecture

### 4.1 Clean Layered Architecture
```text
┌─────────────────────────────────────────────────────────────┐
│ 1. API Routers (FastAPI)                                    │
│    - /api/v1/dashboard       - /api/v1/transactions         │
│    - /api/v1/inbox           - /api/v1/ai                   │
│    - /api/v1/budgets         - /api/v1/backup               │
│    - /api/v1/settings        - /api/v1/health               │
├─────────────────────────────────────────────────────────────┤
│ 2. DTO Schemas & Request Validation (Pydantic v2)           │
│    - TransactionRead, TransactionCreate, TransactionUpdate  │
│    - ApprovalActionRequest, AIQueryRequest, BudgetCreate    │
├─────────────────────────────────────────────────────────────┤
│ 3. Service Layer (Domain Logic)                             │
│    - TransactionService      - ApprovalWorkflowService      │
│    - BudgetTrackingService   - MonthlyBackupOrchestration   │
│    - AIOrchestratorService   - GoogleSheetsSyncCoordinator  │
├─────────────────────────────────────────────────────────────┤
│ 4. AI Multi-Agent System                                    │
│    - AgentSupervisor         - AgentRegistry                │
│    - CategorisationAgent     - ReceiptVisionAgent           │
│    - FinancialInsightsAgent  - ConversationalAgent          │
│    - Controlled Tools (ReadOnlySQLTool, BudgetCheckTool)    │
├─────────────────────────────────────────────────────────────┤
│ 5. Repositories & Data Access (SQLAlchemy 2.0)              │
│    - TransactionRepository   - BillItemRepository           │
│    - BudgetRepository        - ExtractionLogRepository      │
│    - QueryLogRepository      - BackupHistoryRepository      │
├─────────────────────────────────────────────────────────────┤
│ 6. Integration Adapters                                     │
│    - GoogleSheetsAdapter     - GoogleDriveAdapter           │
│    - TelegramNotificationAdapter                            │
│    - OllamaClientAdapter                                    │
└─────────────────────────────────────────────────────────────┘
```

### 4.2 API Endpoint Overview

| Endpoint | Method | Purpose |
| :--- | :--- | :--- |
| `/api/v1/dashboard/summary` | GET | Aggregates this month's spend, budget pace, pending items, recent activity, and backup health in a single fast call. |
| `/api/v1/transactions` | GET | Filterable, paginated transactions ledger (search, category, date range, merchant). |
| `/api/v1/transactions` | POST | Manually create a new transaction with optional receipt upload. |
| `/api/v1/transactions/{txn_id}` | PUT/DELETE | Edit or delete a transaction. |
| `/api/v1/inbox` | GET | List pending transactions in the Inbox Queue awaiting approval or input. |
| `/api/v1/inbox/{txn_id}/approve` | POST | Approve transaction (updates SQLite and syncs to Google Sheets Approved tab). |
| `/api/v1/inbox/{txn_id}/reject` | POST | Reject transaction or mark as ignored. |
| `/api/v1/inbox/{txn_id}/parse-receipt` | POST | Re-trigger AI vision extraction with alternative model or adjusted parameters. |
| `/api/v1/ai/chat` | POST | Conversational assistant endpoint (supports streaming SSE tokens). |
| `/api/v1/ai/query` | POST | Structured analytical natural language query endpoint with chart recommendations. |
| `/api/v1/budgets` | GET/POST | Read and set category monthly budget limits. |
| `/api/v1/backup/status` | GET | Current data health, last backup timestamp, and verification status. |
| `/api/v1/backup/create` | POST | Trigger instant verified backup (Drive copy + local DB copy + ZIP receipts). |
| `/api/v1/backup/restore` | POST | Execute safe restore with pre-flight dry run. |
| `/api/v1/settings` | GET/PUT | Manage currency, categories, notification preferences, and AI model choices. |

---

## 5. Database Architecture & PostgreSQL Migration Readiness

### 5.1 SQLAlchemy 2.0 Entity Architecture
All models inherit from a common base:
- `Transaction`: Represents bank SMS, manual expenses, approval state, and Drive receipts.
- `BillItem`: Parsed line items with foreign key to `Transaction` (`ON DELETE CASCADE`).
- `Budget`: Category budgets per month with warning thresholds.
- `AIExtractionLog`: Audit log of model inferences, raw responses, and confidence scores.
- `AIQueryLog`: Audit log of natural language questions, generated SQL, and latency.
- `ApprovalHistory`: State transition audit trail.
- `SyncLog`: Google Sheets <-> SQLite reconciliation logs.
- `MonthlySheetHistory`: Record of monthly backups and active spreadsheet IDs.
- `CategoryRule`: Fast-path keyword/VPA mapping.
- `ApplicationLog`: System logs and errors.

### 5.2 Ensuring Zero-Rewrite PostgreSQL Compatibility
To ensure the application can switch from SQLite to PostgreSQL without modifying business logic:
1. **Generic Column Types**: Use `String`, `Numeric(12, 2)`, `DateTime(timezone=True)`, `Boolean`, and `JSON` instead of database-specific types.
2. **Standard Date Operations**: Use Python-level `datetime` parsing and standard ANSI SQL functions (`BETWEEN`, `EXTRACT`, `COALESCE`) rather than SQLite-specific `strftime` or `SUBSTR`.
3. **Repository Abstraction**: Services only interact with Repositories (`self.txn_repo.get_by_id(...)`) and never construct raw SQL queries directly in business services.
4. **Connection Factory**: Switching between SQLite and PostgreSQL requires only changing `DATABASE_URL` in `.env`:
   - SQLite: `sqlite+aiosqlite:///data/expense_tracker.db`
   - PostgreSQL: `postgresql+asyncpg://user:password@localhost:5432/expense_tracker`

---

## 6. Integration Architecture (Preservation Guarantee)

The target architecture maintains 100% compatibility with all existing workflows:

1. **Android MacroDroid & Apps Script**:
   - The MacroDroid webhook triggers `scripts/apps_script.js`.
   - Rows are appended to the Google Sheet `Inbox Queue` exactly as before.
   - The Telegram bot continues to send prompt messages and collect photo replies.
2. **Worker & Background Polling**:
   - A lightweight background task runs inside FastAPI (or as a separate systemd daemon).
   - Polls `Inbox Queue`, locks rows, runs AI receipt extraction, updates `transactions` and `bill_items`, and moves receipts to `Bills/YYYY/MM-Month/Week_WW/` in Google Drive.
3. **Approval Sync**:
   - Approvals executed in Telegram are picked up by the sync service and reflected in SQLite.
   - Approvals executed in the new React UI update SQLite immediately and push the approved row to the Google Sheet `Approved` tab via the `GoogleSheetsService`.
4. **Monthly Archival & Safe Clearing**:
   - The verified tri-component backup engine (`monthly_backup_service.py`) remains the cornerstone of month-end operations.
   - Operational sheets are never cleared until Google Drive copies, SQLite database backups, and Bill ZIP archives pass strict verification.
