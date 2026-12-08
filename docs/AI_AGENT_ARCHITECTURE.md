# Multi-Agent AI Architecture Specification: ezExpense

## Executive Summary

This document specifies the architecture, routing mechanics, tool interfaces, safety guardrails, and model abstraction layer for the multi-agent AI system powering ezExpense.

### Core Architecture Goals
1. **Decoupled Specialization**: Eliminate monolithic prompts. Assign discrete, single-responsibility agents with task-tailored models and prompts.
2. **Deterministic-First Fast Paths**: Never invoke an LLM when deterministic logic (keyword rules, regex, SQL filters) can resolve the query faster, cheaper, and with 100% precision.
3. **Extensible Plugin Registry**: Add new agents simply by creating an independent module adhering to `BaseAgent` and registering it—zero core code modification.
4. **Model Agnosticism & Local Inference**: Enable heterogeneous model selection (e.g. 3B for categorization, Vision models for receipts, 7B/8B for reasoning) through an Ollama / LiteLLM abstraction layer.
5. **Absolute Financial Data Safety**: AI agents operate in a strictly controlled, read-only environment by default. Destructive operations (data clearing, mass updates) are completely barred from agent toolkits.

---

## 1. Multi-Agent System Architecture

```mermaid
flowchart TB
    subgraph RequestIngestion["1. User & Event Ingestion"]
        UserChat["User Chat Query / Prompt"]
        BackgroundEvent["Background Ingestion (SMS / Receipt Upload)"]
        ScheduledCron["Scheduled Period Check / Monthly Rollover"]
    end

    subgraph SupervisorTier["2. AI Agent Supervisor & Router"]
        Supervisor["Agent Supervisor / Router"]
        FastPathEngine["Deterministic Fast-Path Engine\n(Regex, Keyword Rules, Direct SQL Filters)"]
        IntentClassifier["Intent Classifier & Semantic Router"]
        ContextAssembler["Context & Conversation Memory Assembler"]
        OutputValidator["Structured Output & Grounding Validator"]
    end

    subgraph AgentRegistrySub["3. Extensible Agent Registry"]
        Registry["Agent Registry (@register_agent)"]
        A1["Agent 1: Expense Categorisation Agent\n(Fast 3B Model)"]
        A2["Agent 2: Receipt Processing Agent\n(Vision Model)"]
        A3["Agent 3: Financial Insights Agent\n(Reasoning 7B Model)"]
        A4["Agent 4: Budget Planning Agent\n(7B Model)"]
        A5["Agent 5: Conversational Finance Agent\n(7B Instruction Model)"]
        A6["Agent 6: Backup & Data Health Agent\n(Auditor Agent)"]
        A_Future["Agent N: Future Plugin Agent..."]
    end

    subgraph ToolShield["4. Controlled Tool Shield & Guardrails"]
        ToolManager["Tool Execution Manager & Authorizer"]
        ReadOnlySQLTool["ReadOnlySQLTool\n(Strict AST & Whitelist)"]
        BudgetQueryTool["BudgetQueryTool"]
        ReceiptInspectionTool["ReceiptInspectionTool"]
        BackupVerificationTool["BackupVerificationTool"]
        AuditLogger["Audit Logger\n(ai_query_logs & ai_extraction_logs)"]
    end

    subgraph ModelLayer["5. Model Abstraction Layer"]
        ModelAdapter["Model Abstraction (LiteLLM / Ollama Client)"]
        LocalOllama["Local Ollama Server (localhost:11434)"]
        ModelConfig["model_config.yaml\n(Per-Agent Model & Parameters)"]
    end

    subgraph Storage["6. Persistence Store"]
        SQLitePermanent[("SQLite Database\n(Permanent Store)")]
    end

    UserChat --> Supervisor
    BackgroundEvent --> Supervisor
    ScheduledCron --> Supervisor

    Supervisor --> FastPathEngine
    FastPathEngine -->|"Matched Known Pattern / Rule"| Storage
    FastPathEngine -->|"Complex / Ambiguous Query"| IntentClassifier

    IntentClassifier --> Registry
    Registry --> A1
    Registry --> A2
    Registry --> A3
    Registry --> A4
    Registry --> A5
    Registry --> A6
    Registry --> A_Future

    A1 & A2 & A3 & A4 & A5 & A6 --> ToolManager
    ToolManager --> ReadOnlySQLTool & BudgetQueryTool & ReceiptInspectionTool & BackupVerificationTool
    ReadOnlySQLTool & BudgetQueryTool & ReceiptInspectionTool & BackupVerificationTool --> Storage
    ToolManager --> AuditLogger --> Storage

    A1 & A2 & A3 & A4 & A5 & A6 <--> ModelAdapter
    ModelConfig -.-> ModelAdapter
    ModelAdapter <--> LocalOllama

    A1 & A2 & A3 & A4 & A5 & A6 --> OutputValidator
    OutputValidator --> Supervisor
```

---

## 2. The AI Agent Supervisor

The **Agent Supervisor** acts as the central conductor. Its execution loop follows a strict 6-stage lifecycle:

```text
[Input Request] 
      │
      ▼
1. Fast-Path Bypass Check (Deterministic Rules / Keyword Matcher)
      ├─► (Matched) ──► Execute Direct Python/SQL Logic ──► Return Instant Result
      │
      ▼ (Unmatched / Conversational)
2. Intent Classification & Route Selection
      ├─► Extract Intent: CATEGORIZE | RECEIPT | INSIGHTS | BUDGET | CHAT | HEALTH
      ├─► Select Registered Agent from Registry
      │
      ▼
3. Context & Guardrail Assembly
      ├─► Fetch IST Date Context, Active Month, User Currency, Relevant Schemas
      ├─► Inject Bounded Conversation History (Max 5 turns)
      │
      ▼
4. Model Invocation via Model Abstraction Layer
      ├─► Route to Agent's configured model (e.g. 3B for categorization, Vision for receipts)
      ├─► Enforce Timeout (e.g. 15s) and JSON Structured Format
      │
      ▼
5. Tool Execution & Output Validation
      ├─► Intercept any tool call -> Validate permissions -> Execute ReadOnlySQLTool
      ├─► Validate Pydantic schema of final answer
      ├─► Verify that returned amounts match actual database records (Grounding Check)
      │
      ▼
6. Audit Logging & Response Dispatch
      └─► Record latency, tokens, generated SQL, status in ai_query_logs
```

### Deterministic Fast-Path Bypass
Before invoking an LLM, the Supervisor checks if the query can be resolved deterministically:
1. **Rule Engine Matches**: If an SMS contains a known VPA or keyword (e.g. `UPI/5321.../Blinkit`), `category_rules` in SQLite assigns the category instantly (< 5ms, 0 tokens).
2. **Template Spend Queries**: Queries matching simple patterns (e.g. *"How much did I spend today?"*, *"Top 10 merchants"*) are routed to parameterized SQL builders without generating dynamic SQL through an LLM.
3. **Status Queries**: *"What is my remaining budget?"* reads directly from the budget service without LLM latency.

---

## 3. Detailed Specifications for the 6 Initial Agents

### Agent 1: Expense Categorisation Agent
- **Identifier**: `agent_categorisation`
- **Purpose**: Normalizes payee/merchant names, classifies transactions into standardized categories, suggests micro-categories, and detects duplicate expenses.
- **Recommended Model**: Fast, lightweight 3B parameter model (e.g. `qwen2.5:3b`, `llama3.2:3b`).
- **Input Schema**:
  ```python
  class CategorisationInput(BaseModel):
      raw_sms: str
      sms_amount: float
      user_note: Optional[str] = None
      timestamp: str
  ```
- **Output Schema**:
  ```python
  class CategorisationOutput(BaseModel):
      clean_merchant: str
      category: str
      confidence: float = Field(ge=0.0, le=1.0)
      is_spend: bool
      is_potential_duplicate: bool
      duplicate_reason: Optional[str] = None
  ```
- **Tools**: `MerchantNormalizerTool`, `DuplicateDetectionTool` (searches SQLite for identical amount within 10 minutes).

---

### Agent 2: Receipt Processing Agent
- **Identifier**: `agent_receipt_vision`
- **Purpose**: Ingests receipt photos and PDFs, extracts printed grand total, merchant, date, tax, and line items, and calculates confidence scores.
- **Recommended Model**: Vision-capable model (e.g. `qwen2.5-vl`, `llava:7b`, `minicpm-v`).
- **Pre-processing**: All images downsized to 1280x1280 using Pillow to fit within a 6GB VRAM budget.
- **Output Schema**:
  ```python
  class ReceiptItem(BaseModel):
      name: str
      category: str
      quantity: float = 1.0
      unit: str = "pcs"
      price: float

  class ReceiptExtractionOutput(BaseModel):
      printed_merchant: Optional[str]
      printed_total: Optional[float]
      receipt_date: Optional[str]
      tax_amount: Optional[float]
      discount_amount: Optional[float]
      confidence_score: float
      items: List[ReceiptItem] = []
      parse_notes: Optional[str] = None
  ```
- **Safety Rule**: If `confidence_score < 0.80` or if `printed_total` differs from `sms_amount` by > ₹1.00, the agent flags `parse_check = "MISMATCH"` and requires human approval in the UI.

---

### Agent 3: Financial Insights Agent
- **Identifier**: `agent_financial_insights`
- **Purpose**: Evaluates period-over-period spending, detects anomalies, identifies spending spikes, and answers complex analytical questions using verified SQL queries.
- **Recommended Model**: Strong reasoning 7B/8B model (e.g. `qwen2.5:7b`, `mistral:7b`, `llama3.1:8b`).
- **Tools**:
  - `ReadOnlySQLTool`: Generates and executes safe read-only SQL queries against allowed tables (`categories`, `transactions`, `bill_items`, `products`, `product_aliases`, `receipts`, `category_rules`, `monthly_budgets`).
  - `PeriodComparisonTool`: Computes delta and percentage change between two date ranges.
- **Safety Rule**: Prohibited from fabricating numbers. Every financial figure in the narrative response must be backed by an executed SQL result row.

---

### Agent 4: Budget Planning Agent
- **Identifier**: `agent_budget_planner`
- **Purpose**: Computes single overall monthly budget balance, remaining spend headroom, utilization %, over-budget alerts, and multi-month spending comparisons strictly from authoritative SQLite transaction & `monthly_budgets` records.
- **Recommended Model**: Reasoning model (`budget_recommendation` only when rebalancing/advice is explicitly requested; core balance/status figures are always deterministic).
- **Tools**: Deterministic `BudgetService` queries (with `db_path` isolation support).
- **Output Format**: Verified monthly summary card:
  - *Monthly Budget / Total Spent / Remaining Budget / Utilization %*
  - *Recent Monthly Trend* (last 3–4 months actual vs. budget)
  - *AI Budget Recommendations (Estimate)* (optional, clearly separated from verified DB totals)

---

### Agent 5: Conversational Finance Agent
- **Identifier**: `agent_conversational_assistant`
- **Purpose**: Natural-language dialogue interface. Maintains multi-turn context, answers ad-hoc queries, delegates specialized sub-queries to Agents 1-4, and formats responses with interactive UI elements (charts, transaction chips).
- **Recommended Model**: High-performance instruction-following 7B/8B model.
- **Capabilities**:
  - Remembers context across turns (e.g., Q: *"How much on Zepto?"* -> A: *"₹2,400"* -> Follow-up: *"Show me the bills"*).
  - Emits UI visualization recommendations (Bar, Line, Pie, Metric Card).

---

### Agent 6: Backup & Data Health Agent
- **Identifier**: `agent_data_health`
- **Purpose**: Monitors data integrity, inspects backup logs, reports unlinked receipt files, explains backup errors to non-technical users, and guides safe recovery.
- **Recommended Model**: Lightweight 3B or deterministic script.
- **Strict Guardrail**: **Read-Only Auditor**. This agent has ZERO permissions to delete database records, truncate tables, or initiate destructive restores. Destructive actions can only be initiated by the human user with explicit pre-restore safety confirmations.

---

## 4. Extensible Agent Registry Architecture

To ensure new agents can be added in the future without modifying core application code, the system implements an open plugin architecture.

### 4.1 The `BaseAgent` Contract
Every agent inherits from `BaseAgent`:

```python
from abc import ABC, abstractmethod
from typing import Dict, Any, List, Optional
from pydantic import BaseModel

class AgentMetadata(BaseModel):
    agent_id: str
    name: str
    description: str
    version: str = "1.0.0"
    model_role: str  # e.g. "vision", "reasoning", "fast_classifier"
    allowed_tools: List[str] = []
    timeout_seconds: int = 15
    max_retries: int = 2
    enabled: bool = True

class BaseAgent(ABC):
    metadata: AgentMetadata

    def __init__(self, model_adapter, tools: Dict[str, Any]):
        self.model_adapter = model_adapter
        self.tools = tools

    @abstractmethod
    async def execute(self, payload: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        """Execute the agent task and return structured output."""
        pass

    def validate_permissions(self, tool_name: str) -> bool:
        return tool_name in self.metadata.allowed_tools
```

### 4.2 Declarative Agent Registration
New agents are registered using a decorator:

```python
class AgentRegistry:
    _registry: Dict[str, Type[BaseAgent]] = {}

    @classmethod
    def register(cls, agent_id: str):
        def decorator(subclass: Type[BaseAgent]):
            cls._registry[agent_id] = subclass
            return subclass
        return decorator

    @classmethod
    def get_agent(cls, agent_id: str) -> Optional[Type[BaseAgent]]:
        return cls._registry.get(agent_id)
```

**Adding a future agent (e.g. Tax Deduction Agent):**
1. Create `backend/ai/agents/tax_deduction_agent.py`.
2. Define class `TaxDeductionAgent(BaseAgent)` with `@AgentRegistry.register("agent_tax")`.
3. Add entry in `model_config.yaml`.
4. Done. The supervisor automatically discovers and routes to it.

---

## 5. Model Abstraction Layer, Registry & 5-Role Local AI

The architecture routes every AI call through a unified `ModelAdapter` (`backend/ai/model_adapter.py`) and `ModelRegistry` (`backend/ai/model_registry.py`) with a single reused `ollama.Client` per host/timeout, a central inference queue (`OLLAMA_NUM_PARALLEL=1`, `OLLAMA_MAX_LOADED_MODELS=1`, `OLLAMA_CONTEXT_WINDOW=8192`, `OLLAMA_REQUEST_TIMEOUT=180`), and safe sequential unloading (`keep_alive=0` inside the queue lock when switching models):

- **Main Chat (`MAIN_CHAT` / `OLLAMA_CHAT_MODEL`)**: Defaults to `qwen2.5:7b`. Used for general expense Q&A, spending summaries, transaction/data-health explanations, and simple SQL generation.
- **Reasoning (`REASONING` / `OLLAMA_REASONING_MODEL`)**: Defaults to `deepseek-r1:8b`. Used for complex multi-step spending analysis, month-over-month comparisons, anomaly detection, complex SQL generation, and budget rebalancing recommendations. `<think>...</think>` blocks are stripped before returning answers. Never silently falls back to a classifier model.
- **Fast Classifier (`FAST_CLASSIFIER` / `OLLAMA_FAST_MODEL`)**: Defaults to `qwen3.5:4b`. Used for ambiguous bank SMS categorisation fallback (after deterministic `parse_bank_sms`), merchant classification, and lightweight text-only receipt extraction.
- **Vision (`VISION` / `OLLAMA_VISION_MODEL`)**: Defaults to `qwen2.5vl:7b`. Invoked by `ReceiptProcessingAgent` for receipt photos/PDF pages when PaddleOCR output is unavailable, incomplete, complex, or needs visual verification.
- **Embedding (`EMBEDDING` / `OLLAMA_EMBED_MODEL`)**: Defaults to `qwen3-embedding:0.6b`. Strictly invokes Ollama's `/api/embed` API (`client.embed`), loaded lazily only for semantic product matching. Never used for chat completion.
- **PaddleOCR (`backend/ocr/`)**: Runs in an isolated WSL2 virtual environment (`.venv-ocr`) using CPU inference by default (`PP-OCRv6_small` / PaddleOCR 3.x), feeding `raw_text_hint` and page/bounding-box results into `ReceiptProcessingAgent`. Falls back seamlessly to Vision when unavailable.

### 5.1 Agent-to-Model Role Matrix
| Agent | Deterministic First | Primary AI Role | Reasoning / Secondary Role |
| --- | --- | --- | --- |
| **Categorisation Agent** (`agent_categorisation`) | `parse_bank_sms` + `category_rules` | `fast_classifier` (`qwen3.5:4b`) | — |
| **Receipt Processing Agent** (`agent_receipt_vision`) | PaddleOCR + `_merge_ocr_and_vision` + `reconcile_receipt_financials` | `vision` (`qwen2.5vl:7b`) | `fast_classifier` (`qwen3.5:4b`) for clean text-only OCR |
| **Financial Insights Agent** (`agent_financial_insights`) | Parameterized SQL fast-paths | `main_chat` (`qwen2.5:7b`) for simple SQL | `reasoning` (`deepseek-r1:8b`) for complex multi-step SQL & synthesis |
| **Budget Planning Agent** (`agent_budget_planner`) | `BudgetService.get_budget_overview` | Deterministic engine | `reasoning` (`deepseek-r1:8b`) for rebalancing recommendations |
| **Conversational Finance Agent** (`agent_conversational_assistant`) | Keyword/intent delegation | `main_chat` (`qwen2.5:7b`) for general Q&A | Delegates to Insights / Budget / Data Health agents |
| **Backup & Data Health Agent** (`agent_data_health`) | `BackupDomainService.get_backup_status` | Deterministic auditor | `main_chat` (`qwen2.5:7b`) for error explanations |

### 5.2 Local Inference, Observability & Strict Privacy Guarantee
- All inference runs locally via Windows Ollama and WSL2 PaddleOCR.
- No transaction details, SMS messages, receipt images, or financial numbers are ever transmitted to third-party cloud LLM APIs.
- Every model call is recorded in `ai_model_usage_logs` (agent name, role, actual model, task type, duration, token counts, error category, fallback flag) without storing raw prompts, and `ai_query_logs` records the actual model used for each query.
- If Ollama is offline or a model is not installed, `OllamaHealthService` reports actionable status (`Disconnected`, `Model not installed`, `Error`) with exact `ollama pull` commands while deterministic/non-AI functionality continues working normally.

---

## 6. Tool Safety Guardrails & Authorizer

All interactions between agents and application state are governed by the `ToolShield`:

1. **ReadOnlySQLTool Guardrails (`backend/ai/tools/readonly_sql_tool.py`)**:
   - Single authoritative SQL validator shared with `AIQueryService` (no duplicated validation rules).
   - Only `SELECT` and safe `WITH` (CTE) statements are permitted.
   - Blocks `INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `ATTACH`, `DETACH`, `PRAGMA`, comments (`--`, `/*`), and multi-statement `;` queries before execution.
   - Restricts tables strictly to the explicit allowlist (`transactions`, `bill_items`, `category_rules`, `products`, `product_aliases`, `receipts`), while supporting valid CTE aliases.
   - Automatically injects/caps `LIMIT 100`.
   - Authorizer callback registered on isolated `mode=ro` SQLite connections (`conn.set_authorizer(...)`) with a 5.0-second `set_progress_handler` timeout to enforce read-only execution at the C engine level.
2. **Audit Logging**:
   - Every agent execution is permanently logged in `ai_extraction_logs` (for ingestion) or `ai_query_logs` (for conversational questions).
   - Records prompt version, latency in milliseconds, token counts, generated SQL, and execution status (`SUCCESS`, `FAILED`, `POLICY_VIOLATION`).
3. **No Hallucinated Financials**:
   - The Supervisor runs a post-execution grounding check: if an agent quotes a specific monetary amount not present in the tool execution results, the response is rejected and regenerated with a strict adherence prompt.
