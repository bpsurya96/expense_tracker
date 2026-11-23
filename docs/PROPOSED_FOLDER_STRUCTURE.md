# Proposed Folder Structure & Code Modularization: ezExpense

## Executive Summary

This document details the recommended directory structure for the redesigned ezExpense platform.

The existing codebase suffers from large monolithic files (`app.py` at 964 lines, `worker.py` at 495 lines, `monthly_backup_service.py` at 706 lines) and tangled responsibilities where UI components execute direct SQLite queries and procedural scripts orchestrate Google APIs, image resizing, and AI inference in a single loop.

The target folder structure organizes the codebase into a clean, layered architecture separating the **frontend client**, **API presentation layer**, **domain services**, **database repositories**, **multi-agent AI modules**, **external integrations**, and **background workers**.

---

## 1. High-Level Directory Overview

```text
Expense_tracker/
├── frontend/                      # Modern React + TypeScript + Vite SPA
├── backend/                       # FastAPI application & domain core
│   ├── api/                       # API Routers & Pydantic DTO schemas
│   ├── core/                      # Settings, security, database session, logging
│   ├── models/                    # SQLAlchemy 2.0 declarative database entities
│   ├── repositories/              # Repository data access layer
│   ├── services/                  # Business logic & domain orchestration
│   ├── ai/                        # Multi-Agent AI system & tool guardrails
│   ├── integrations/              # Google Sheets, Drive, Telegram adapters
│   └── workers/                   # Background task runner & sync processor
├── database/                      # Alembic migrations & initial seed data
│   ├── versions/                  # Reversible versioned migration scripts
│   └── alembic.ini                # Alembic configuration
├── scripts/                       # Deployment, CLI tools, systemd units, Apps Script
├── data/                          # Local persistent storage (git-ignored)
│   ├── expense_tracker.db         # Permanent SQLite store
│   └── backups/                   # Monthly verified JSON, DB, and ZIP archives
├── tests/                         # Automated test suite (unit, API, agent, integration)
├── docs/                          # Architecture blueprints, UX specs, and guides
├── config/                        # Configuration files (models.yaml, logging.yaml)
├── .env.example                   # Environment variable template
├── requirements.txt               # Backend Python dependencies
├── package.json                   # Root orchestrator / monorepo scripts
└── README.md                      # Project documentation & quick-start guide
```

---

## 2. Detailed Module Breakdown & Responsibilities

### 2.1 Frontend Architecture (`frontend/`)

```text
frontend/
├── index.html                     # HTML root entry point
├── package.json                   # NPM dependencies (React 18, Vite, Tailwind, etc.)
├── tsconfig.json                  # Strict TypeScript configuration
├── vite.config.ts                 # Vite build & local proxy configuration
├── tailwind.config.js             # Tailwind CSS theme (ezBookkeeping palette)
└── src/
    ├── main.tsx                   # React root hydration
    ├── App.tsx                    # App router, QueryClient, ThemeProvider
    │
    ├── routes/                    # Route Page Components
    │   ├── DashboardPage.tsx      # Overview, KPIs, spending trends, recent txns
    │   ├── ExpensesPage.tsx       # Searchable, filterable transaction ledger
    │   ├── InboxPage.tsx          # Pending approval triage & mismatch review
    │   ├── AIAssistantPage.tsx    # Conversational chat interface with charts
    │   ├── ReportsPage.tsx        # Treemap, category rankings, CSV/PDF export
    │   ├── BudgetsPage.tsx        # Budget limits, progress bars, pacing
    │   ├── BackupPage.tsx         # Data safety status, Backup Now, Restore wizard
    │   └── SettingsPage.tsx       # Currency, categories, model picker, connections
    │
    ├── components/                # Reusable UI Components
    │   ├── layout/                # Shell, Header, Sidebar, MobileDrawer
    │   │   ├── AppShell.tsx       # Main responsive layout container
    │   │   ├── Sidebar.tsx        # Desktop warm navigation sidebar
    │   │   ├── Header.tsx         # User greeting, month picker, quick-add button
    │   │   └── MobileNav.tsx      # Mobile bottom navigation bar
    │   ├── ui/                    # shadcn/ui primitives
    │   │   ├── button.tsx         # Accessible buttons (variants: default, warm, outline)
    │   │   ├── card.tsx           # Reusable card container (ez-card styling)
    │   │   ├── dialog.tsx         # Modal dialogs
    │   │   ├── badge.tsx          # Status pills (Approved, Pending, Mismatch)
    │   │   ├── progress.tsx       # Category budget progress bars
    │   │   └── input.tsx          # Form inputs and search controls
    │   ├── transactions/          # Transaction-specific components
    │   │   ├── TransactionTable.tsx # Paginated, sorted expense table
    │   │   ├── TransactionRow.tsx   # Ledger row with category icon & action menu
    │   │   ├── ExpenseModal.tsx     # Add/Edit transaction form with receipt drop
    │   │   └── ReceiptDrawer.tsx    # High-res bill image & parsed item inspector
    │   ├── inbox/                 # Inbox queue components
    │   │   ├── InboxCard.tsx      # Interactive card with AI suggestions
    │   │   └── MismatchBadge.tsx  # Highlights bill vs SMS discrepancies
    │   ├── ai/                    # Conversational AI widgets
    │   │   ├── ChatStream.tsx     # Message bubbles, typing indicator
    │   │   ├── PromptChips.tsx    # Starter question chips
    │   │   └── ChartEmbed.tsx     # Recharts dynamic embed in chat response
    │   └── backup/                # Backup & Health components
    │       ├── HealthIndicator.tsx # Visual green/amber/red data health badge
    │       └── RestoreModal.tsx    # Guided dry-run restore wizard
    │
    ├── hooks/                     # Custom React Hooks
    │   ├── useTransactions.ts     # TanStack Query hook for transactions ledger
    │   ├── useInbox.ts            # Hook for polling and approving inbox items
    │   ├── useAIChat.ts           # Hook for conversational streaming and questions
    │   ├── useBudgets.ts          # Hook for category limits and spending pace
    │   └── useBackup.ts           # Hook for triggering backups and checking health
    │
    ├── lib/                       # Utilities & Helpers
    │   ├── api.ts                 # Axios / Fetch client configured with base URL
    │   ├── formatters.ts          # Currency (₹), date formatting, relative time
    │   └── constants.ts           # Standard categories, payment modes, routes
    │
    └── types/                     # Shared TypeScript Type Definitions
        ├── transaction.ts         # Transaction, BillItem, PaymentMode
        ├── inbox.ts               # InboxItem, ParseCheck, ApprovalAction
        ├── budget.ts              # BudgetLimit, BudgetPacing
        └── ai.ts                  # ChatMessage, QueryResult, VisualRecommendation
```

---

### 2.2 Backend Architecture (`backend/`)

```text
backend/
├── main.py                        # FastAPI application entry point, CORS, routers
│
├── api/                           # Presentation Layer (HTTP / SSE Endpoints)
│   ├── v1/                        # Versioned API Routers
│   │   ├── __init__.py
│   │   ├── dashboard.py           # GET /api/v1/dashboard/summary
│   │   ├── transactions.py        # CRUD /api/v1/transactions
│   │   ├── inbox.py               # GET, POST /api/v1/inbox (approve, reject)
│   │   ├── ai.py                  # POST /api/v1/ai/chat, /api/v1/ai/query
│   │   ├── budgets.py             # GET, POST, PUT /api/v1/budgets
│   │   ├── backup.py              # GET, POST /api/v1/backup (status, create, restore)
│   │   └── settings.py            # GET, PUT /api/v1/settings
│   └── schemas/                   # Pydantic v2 DTOs (Request / Response validation)
│       ├── transaction_schema.py  # TransactionRead, TransactionCreate, TransactionUpdate
│       ├── inbox_schema.py        # InboxItemRead, ApprovalRequest
│       ├── budget_schema.py       # BudgetRead, BudgetCreate, BudgetAlert
│       ├── ai_schema.py           # ChatRequest, ChatResponse, QueryResultSchema
│       └── backup_schema.py       # BackupStatusResponse, RestoreRequest
│
├── core/                          # Cross-Cutting Infrastructure
│   ├── config.py                  # Pydantic BaseSettings loading from .env
│   ├── database.py                # SQLAlchemy engine, session factory, WAL pragma
│   ├── security.py                # Token validation, secret comparison, sanitization
│   └── logging.py                 # Structured logging configuration
│
├── models/                        # SQLAlchemy 2.0 Declarative Entities
│   ├── __init__.py
│   ├── transaction.py             # Transaction entity (maps to 'transactions' table)
│   ├── bill_item.py               # BillItem entity (maps to 'bill_items' table)
│   ├── budget.py                  # Budget entity (maps to 'budgets' table)
│   ├── extraction_log.py          # AIExtractionLog entity
│   ├── query_log.py               # AIQueryLog entity
│   ├── approval_history.py        # ApprovalHistory entity
│   ├── sync_log.py                # SyncLog entity
│   ├── monthly_history.py         # MonthlySheetHistory entity
│   ├── category_rule.py           # CategoryRule entity
│   └── application_log.py         # ApplicationLog entity
│
├── repositories/                  # Data Access Layer (Decoupled from API)
│   ├── base_repository.py         # Generic CRUD repository interface
│   ├── transaction_repository.py  # Filtered queries, upsert, status updates
│   ├── bill_item_repository.py    # Batch insert line items, item search
│   ├── budget_repository.py       # Month/category budget queries
│   ├── audit_repository.py        # Sync logs, approval audit, application logs
│   └── extraction_repository.py   # AI inference and query logging
│
├── services/                      # Domain Business Logic
│   ├── transaction_service.py     # Transaction lifecycle, manual creation, validation
│   ├── approval_service.py        # Human approval, status transitions, sheet sync
│   ├── budget_service.py          # Category budget tracking, overspend alerts
│   ├── analytics_service.py       # Trend calculation, category aggregations, treemap data
│   ├── backup_orchestrator.py     # Tri-component backup, verification, safe sheet clearing
│   ├── restore_service.py         # Dry-run inspection, DB restore, bill unpacking
│   └── active_sheet_manager.py    # Authoritative active spreadsheet ID resolver
│
├── ai/                            # Multi-Agent AI System
│   ├── supervisor.py              # Central Agent Supervisor & intent classifier
│   ├── registry.py                # Declarative @register_agent registry
│   ├── base_agent.py              # BaseAgent abstract class & AgentMetadata
│   ├── model_adapter.py           # Ollama / LiteLLM abstraction layer
│   │
│   ├── agents/                    # Specialized Discrete Agents
│   │   ├── categorisation_agent.py # Categorises SMS and identifies merchants (3B)
│   │   ├── receipt_agent.py       # Vision OCR and line-item parser (Vision Model)
│   │   ├── insights_agent.py      # Analyzes spending patterns & period trends (7B)
│   │   ├── budget_agent.py        # Tracks limits, forecasts overspending (7B)
│   │   ├── conversational_agent.py# Multi-turn conversational chat assistant (7B)
│   │   └── data_health_agent.py   # Backup health audit and integrity inspector
│   │
│   └── tools/                     # Controlled Read-Only Agent Tools
│       ├── base_tool.py           # BaseTool interface & permission validator
│       ├── readonly_sql_tool.py   # Strict AST-validated read-only SQL query executor
│       ├── budget_pacing_tool.py  # Calculates days elapsed vs budget utilization
│       ├── merchant_tool.py       # Normalizes merchant names & looks up aliases
│       └── receipt_tool.py        # Inspects bill files and line items
│
├── integrations/                  # External Service Adapters
│   ├── google_sheets.py           # GSpread client, two-tab management, row append
│   ├── google_drive.py            # Drive v3 client, bill filing, backup uploads
│   ├── telegram_bot.py            # Telegram Bot API client, notification cards
│   └── apps_script_relay.py       # Webhook communication with Google Apps Script
│
└── workers/                       # Background Tasks & Processors
    ├── sync_worker.py             # Periodic background poller for Google Sheets
    └── image_processor.py         # Pillow image downsizing (1280x1280) and formatting
```

---

### 2.3 Database Migrations & Tooling (`database/`)

```text
database/
├── alembic.ini                    # Alembic configuration pointing to backend/models
├── env.py                         # Alembic environment runner loading SQLAlchemy Base
└── versions/                      # Migration history
    ├── 001_initial_schema.py      # Baselined existing 9 tables
    ├── 002_add_budgets_table.py   # Creates 'budgets' table for category limits
    └── 003_add_user_profile.py    # Optional settings / preferences table
```

---

### 2.4 Scripts & Operational Tooling (`scripts/`)

```text
scripts/
├── apps_script.js                 # Production Google Apps Script (Webhook relay)
├── monthly_backup_cli.py          # Standalone CLI for automated month-end cron
├── restore_from_backup.py         # Disaster recovery CLI tool
├── db_cli.py                      # Interactive terminal SQLite inspector
├── start_all.sh                   # Convenience script: launches FastAPI + Vite in dev
├── expense-worker.service         # Systemd service unit for local worker
├── expense-monthly-backup.service # Systemd oneshot unit for monthly backup
└── expense-monthly-backup.timer   # Systemd calendar timer (00:05 AM IST on 1st of month)
```

---

## 3. Separation of Concerns & Decoupling Rules

To preserve clean architecture and maintainability:

1. **No Database Logic in API Routers**:
   - Routers only accept requests, validate with Pydantic, call domain services, and return responses.
   - Example: A router never runs `session.execute(select(Transaction))` directly; it calls `await transaction_service.list_transactions(...)`.
2. **No UI-Dependent Logic in Backend Services**:
   - Backend services return pure Python dictionaries or Pydantic models. They never format HTML, CSS, or Streamlit-specific widgets.
3. **Controlled AI Tool Execution**:
   - Agents never possess direct access to the database session. They can only execute registered, sandboxed tools (e.g. `ReadOnlySQLTool`) that enforce input validation, table whitelisting, and read-only constraints.
4. **Independent Integration Adapters**:
   - The `GoogleSheetsService` knows nothing about the FastAPI request lifecycle; it is a reusable standalone service usable by CLI scripts, workers, or API endpoints alike.
5. **Zero Hardcoded Secrets**:
   - All credentials (`TELEGRAM_BOT_TOKEN`, `SMS_SECRET`, `SERVICE_ACCOUNT_FILE`) reside strictly in `.env` and are loaded via `backend/core/config.py`.
