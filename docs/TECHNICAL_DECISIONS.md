# Architectural Decision Records (ADRs) & Technical Trade-Offs: ezExpense

## Executive Summary

This document captures the key architectural decisions, framework comparisons, trade-off evaluations, and rationale underpinning the redesign of ezExpense.

---

## ADR 01: Frontend Framework Selection

### Context
The current application uses Streamlit (`app.py`), which suffers from severe UX limitations: every widget click or filter adjustment causes a full-page script rerun, custom CSS overrides are brittle, mobile responsiveness is poor, and manual expense creation or inline editing is practically unsupported. We need a modern, reactive, consumer-grade frontend framework.

### Options Evaluated
1. **React 18 + Vite (SPA)** *(Recommended)*
2. **Next.js (App Router / SSR)**
3. **Streamlit (Retained and patched with Custom Components)**

### Detailed Comparison

| Evaluation Dimension | React + Vite (SPA) | Next.js (App Router) | Streamlit (Current) |
| :--- | :--- | :--- | :--- |
| **Operational Complexity** | **Very Low**: Generates static HTML/JS/CSS files. Can be served by Vite dev server during development, and served directly by FastAPI in production as static files without any secondary Node.js runtime process. | **Moderate/High**: Requires a running Node.js server process in addition to the Python backend, increasing memory usage and local process management complexity. | **Low**: Single Python process, but coupled to data layer. |
| **Local-First Fit** | **Ideal**: Runs entirely in the user's browser, fetching data via JSON API from local FastAPI. Zero hydration mismatches. | **Overkill**: Server-Side Rendering (SSR) and Edge routing provide little benefit for a single-user local-first application. | **Poor**: Server executes Python for every UI event. |
| **Component Ecosystem** | **Massive**: Full support for `shadcn/ui`, `Tailwind CSS`, `Radix UI`, `Recharts`, `TanStack Query`. | **Massive**: Same component ecosystem, but complicated by Server vs Client Component boundaries (`"use client"`). | **Severely Restricted**: Limited to Streamlit widgets or fragile iframe hacks. |
| **Developer Experience** | Instant Vite HMR (sub-50ms), clean TypeScript typing. | Slower build times, complex caching rules. | Simple scripting, but difficult to build custom UI. |
| **Future Packaging** | Can be trivially packaged into an offline desktop app (Tauri or Electron) or mobile PWA. | Difficult to package into Tauri/Electron due to server dependencies. | Cannot be packaged as a consumer desktop app. |

### Decision
**Adopt React 18 + Vite (SPA)**.
Next.js was rejected because introducing a continuous Node.js server runtime alongside Python is unnecessary operational overhead for a local-first personal finance application. Vite generates a lightning-fast static bundle that can be embedded into FastAPI or served independently with zero SSR hydration headaches.

---

## ADR 02: Backend Framework Selection

### Context
Business logic, database interactions, Google API calls, and Ollama invocations currently run either inside `worker.py` (a procedural script) or directly inside `app.py` (Streamlit). We require a robust, decoupled backend framework.

### Options Evaluated
1. **FastAPI (Python 3.12)** *(Recommended)*
2. **Flask / Flask-RESTful**
3. **Django / Django REST Framework (DRF)**
4. **Node.js / Express**

### Detailed Comparison

| Evaluation Dimension | FastAPI (Python) | Flask (Python) | Django REST Framework | Express (Node.js) |
| :--- | :--- | :--- | :--- | :--- |
| **Performance & Async** | **High**: Native ASGI async/await, excellent for concurrent API calls and streaming AI responses. | **Low/Moderate**: WSGI synchronous by default; async support is retrofitted. | **Moderate**: Heavier ORM and middleware overhead. | **High**: Native async event loop. |
| **Data Validation** | **Exceptional**: Built-in Pydantic v2 schemas with automated JSON serialization and runtime validation. | Requires external libraries (Marshmallow). | Built-in serializers, but verbose and non-standard. | Requires external libraries (Zod, Joi). |
| **API Documentation** | **Automated**: Interactive Swagger UI (`/docs`) and ReDoc generated automatically from type hints. | Requires manual Swagger configuration. | Requires drf-spectacular or swagger plugins. | Requires manual Swagger setup. |
| **AI / Python Synergy** | **Native**: Preserves existing Google client libraries, Pillow image processing, Ollama bindings, and unit tests. | Native Python. | Native Python, but heavyweight. | **Poor**: Would require rewriting Python AI workers, Pillow logic, and Google API services in JavaScript. |

### Decision
**Adopt FastAPI**.
FastAPI provides modern asynchronous API performance, native Pydantic v2 validation, automated OpenAPI docs, and seamless integration with existing Python services, while eliminating all coupling to the frontend.

---

## ADR 03: Database & ORM Strategy

### Context
The application currently uses SQLite (`data/expense_tracker.db`) via raw `sqlite3` and custom procedural migration scripts (`database/migrations/runner.py`). The user wants to initially retain SQLite while architecting the application so that PostgreSQL can be introduced later without rewriting business logic.

### Options Evaluated
1. **Retain SQLite with SQLAlchemy 2.0 ORM + Alembic Migrations** *(Recommended)*
2. **Immediate Migration to PostgreSQL**
3. **Continue with Raw `sqlite3` queries**

### Detailed Comparison

| Evaluation Dimension | SQLite + SQLAlchemy 2.0 + Alembic | Immediate PostgreSQL | Raw sqlite3 (Current) |
| :--- | :--- | :--- | :--- |
| **Zero-Rewrite Portability** | **100% Portable**: SQLAlchemy models and Repositories abstract the SQL dialect. Changing from SQLite to PostgreSQL requires only updating `DATABASE_URL` in `.env`. | Tied to PostgreSQL. | Tied to SQLite dialect (`PRAGMA`, raw strings). |
| **Operational Simplicity** | **Zero Setup**: SQLite is a single self-contained file on disk. No daemon, no user/password setup, zero RAM when idle. | Requires installing, configuring, and running PostgreSQL daemon locally or in Docker. | Single file on disk. |
| **Concurrency & Integrity** | **Excellent for Single-User**: SQLite WAL mode (`PRAGMA journal_mode = WAL;`) allows concurrent readers and non-blocking background worker writes. | High concurrency multi-user support. | WAL mode supported, but manual connection handling. |
| **Migration Tooling** | **Industry Standard**: Alembic provides versioned, reversible, automated schema migrations. | Alembic standard. | Custom migration runner with manual `ALTER TABLE` scripts. |
| **Data Safety Risk** | **Zero**: Existing database file (`expense_tracker.db`) is preserved intact; SQLAlchemy models map directly to existing tables. | Requires live data migration, risking column/type mismatches. | Retains current data. |

### Decision
**Adopt SQLite with SQLAlchemy 2.0 and Alembic**.
SQLite with WAL mode and foreign keys is the ideal storage engine for a local-first personal finance application. By using SQLAlchemy 2.0 declarative models and a repository pattern, PostgreSQL readiness is guaranteed without imposing the operational burden of managing a Postgres daemon today.

---

## ADR 04: AI Agent Orchestration Architecture

### Context
The user requires an extensible multi-agent AI system capable of routing requests to discrete agents (categorization, vision receipt parsing, insights, budgeting, conversational assistant, data health) and supporting future agent plugins.

### Options Evaluated
1. **Modular Python Orchestrator with Supervisor & Registry** *(Recommended)*
2. **LangGraph (LangChain ecosystem)**
3. **AutoGen / CrewAI**

### Detailed Comparison

| Evaluation Dimension | Modular Python Orchestrator | LangGraph | AutoGen / CrewAI |
| :--- | :--- | :--- | :--- |
| **Simplicity & Debuggability** | **High**: Plain Python classes, clear stack traces, zero hidden prompt wrappers, deterministic fast-paths. | **Moderate**: Graph-based state machine; powerful for cycles, but introduces framework abstraction overhead. | **Low**: Heavy abstractions, autonomous agent loops that are prone to hallucinating and wasting local tokens. |
| **Deterministic Fast-Paths** | **Seamless**: Direct regex/keyword evaluation before invoking an LLM, reducing latency to < 5ms for common queries. | Possible via conditional edges, but adds graph node overhead. | Poor: Frameworks favor agent conversation over deterministic bypassing. |
| **Extensibility (Plugin Registry)** | **Trivial**: Any new agent subclassing `BaseAgent` and decorated with `@register_agent` is auto-discovered. | Requires defining new StateGraph nodes and edges. | Complex multi-agent role configurations. |
| **Safety & Tool Sandboxing** | **Complete Control**: The orchestrator strictly validates every tool call against Pydantic schemas and AST SQL rules. | Tool nodes support validation, but require LangChain wrappers. | Autonomous agents frequently attempt unprompted tool chaining. |
| **LangGraph Migration Readiness**| **Designed for Compatibility**: Because the modular orchestrator uses typed State and discrete Agent functions, transitioning to a LangGraph `StateGraph` in the future is straightforward if cyclic agent loops are required. | Native. | Incompatible. |

### Decision
**Adopt a Modular Python Orchestrator with an Agent Registry and Supervisor Pattern**.
It provides the simplest, most transparent, and highest-performance architecture, with zero token waste on deterministic queries and complete control over tool safety guardrails.

---

## ADR 05: Open-Source Local Model Strategy

### Context
The application must prioritize open-source local inference via Ollama, maintaining strict privacy for personal financial data while accommodating hardware constraints (e.g. 6GB VRAM on RTX 4050).

### Model Selection & Tiering Strategy

| Task / Agent | Primary Local Model | Fallback Model | VRAM Budget | Rationale |
| :--- | :--- | :--- | :--- | :--- |
| **Agent 1: Categorisation** | `qwen2.5:3b` | `llama3.2:3b` | ~2.5 GB | Ultra-fast (< 500ms), low VRAM footprint, high accuracy on JSON classification. |
| **Agent 2: Receipt Vision** | `qwen2.5-vl:latest` | `llava:7b` / `minicpm-v` | ~4.5 GB | Multimodal vision model capable of reading printed receipts and item tables. Images are downsized to 1280x1280. |
| **Agent 3: Financial Insights** | `qwen2.5:7b` | `mistral:7b` | ~5.0 GB | Strong reasoning and structured SQL generation capabilities. |
| **Agent 4: Budget Planning** | `qwen2.5:7b` | `llama3.1:8b` | ~5.0 GB | Excellent instruction-following and arithmetic pacing. |
| **Agent 5: Conversational Assistant** | `qwen2.5:7b` | `llama3.1:8b` | ~5.0 GB | Cohesive multi-turn dialogue, tool execution, and clear non-technical synthesis. |
| **Agent 6: Data Health Auditor** | `qwen2.5:3b` | Deterministic Python | ~2.0 GB | Audit log parsing and plain-English error explanation. |

### Decision & Safety Guardrails
- **Heterogeneous Model Selection**: Configured via `config/models.yaml`, allowing each agent to use a different model without code modifications.
- **Strict Privacy Rule**: Financial data is never transmitted to external commercial APIs. If a local model fails to respond, the system returns a friendly local error; it never silently falls back to external cloud endpoints.

---

## ADR 06: Data Safety, Backup Verification & Safeguards

### Context
Operational data must never be cleared or corrupted during month-end rollovers, background synchronization, or application updates.

### Safety Architecture Policies
1. **Tri-Component Verification Pipeline**:
   - Operational rows in `Approved` and `Inbox Queue` are cleared **only** after:
     1. Google Drive spreadsheet copy is confirmed created.
     2. SQLite database backup passes `PRAGMA quick_check;` and SHA-256 validation.
     3. Monthly receipt photos are archived in a ZIP package that passes CRC32 `testzip()` verification.
2. **In-Flight Pending Preservation**:
   - Items with status `WAITING_INPUT`, `READY_FOR_AI`, `PROCESSING`, or `PENDING_APPROVAL` are **strictly excluded** from clearing operations and automatically carried forward.
3. **Disaster Recovery Pre-Flight Copy**:
   - Any restore operation automatically creates a point-in-time safety copy of the current active database before applying restored data.
4. **Deprecate Unsafe Scripts**:
   - `scripts/clear_data.py` is removed or gated behind a double confirmation prompt requiring a full verified backup check first.

---

## ADR 07: Deployment & Process Management

### Context
The application runs locally on Windows/WSL with an RTX 4050 GPU. We must choose an operational model that is easy to start, restart, and monitor.

### Options Evaluated
1. **Local-First Native Runner (`start_all.sh` / Python runner)** *(Recommended)*
2. **Docker Compose (WSL GPU passthrough)**
3. **Systemd Services (WSL background daemons)**

### Comparison & Recommendation
- **Recommended**: **Local-First Native Runner (`start_all.sh` / `run.py`)**.
  - Direct access to local Ollama on `localhost:11434` without complex Docker GPU NVIDIA container runtime passthrough.
  - Zero virtualization overhead on WSL/Windows.
  - One command (`./scripts/start_all.sh` or `python run.py`) starts the FastAPI backend, serves the Vite frontend, and runs the background poller.
  - Systemd service units (`scripts/expense-worker.service`, `scripts/expense-monthly-backup.service`) remain available for users who want headless 24/7 background operation in WSL.
