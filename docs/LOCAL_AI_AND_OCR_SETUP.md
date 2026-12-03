# Local AI, Ollama (Windows), WSL2 Connectivity & PaddleOCR Setup Guide

## 1. Architecture Overview

This Expense Tracker runs a **5-role, hardware-aware hybrid Windows + WSL2** local AI architecture designed for **16 GB RAM** and an **NVIDIA RTX 4050 (6 GB VRAM)**:

| Logical Role | Default Model | Env Variable | Primary Responsibilities |
| --- | --- | --- | --- |
| **Main Chat** (`main_chat`) | `qwen2.5:7b` | `OLLAMA_CHAT_MODEL` | General expense Q&A, spending summaries, explanations, simple SQL generation |
| **Reasoning** (`reasoning`) | `deepseek-r1:8b` | `OLLAMA_REASONING_MODEL` | Multi-step analysis, multi-month comparisons, anomalies, complex SQL, budget advice |
| **Fast Classifier** (`fast_classifier`) | `qwen3.5:4b` | `OLLAMA_FAST_MODEL` | SMS categorisation fallback, merchant classification, text-only receipt extraction |
| **Vision** (`vision`) | `qwen2.5vl:7b` | `OLLAMA_VISION_MODEL` | Receipt image understanding, line items, discounts, taxes, and visual verification |
| **Embedding** (`embedding`) | `qwen3-embedding:0.6b` | `OLLAMA_EMBED_MODEL` | Semantic retrieval and product similarity matching via `/api/embed` |
| **OCR Engine** | `PP-OCRv6_small` | `OCR_MODEL_NAME` | Pre-extraction of receipt text & bounding boxes in `.venv-ocr` (CPU default) |

> **Important**: The five AI roles are **logical roles**, not five models kept loaded simultaneously. `OLLAMA_NUM_PARALLEL=1` and `OLLAMA_MAX_LOADED_MODELS=1` ensure sequential inference and safe model unloading (`keep_alive=0` inside the central queue lock) when switching between roles.

### Deterministic-First Execution (No Unnecessary LLM Calls)
- **Bank SMS parsing & category rules**: Known Axis, IDFC FIRST, HDFC, IndusInd, and ICICI SMS patterns and SQLite `category_rules` resolve deterministically in Python (`0` LLM tokens). `fast_classifier` runs only when deterministic rules cannot decide.
- **Receipt financial reconciliation**: Subtotals, taxes, item vs receipt discounts, and grand-total checks are computed deterministically in Python (`reconcile_receipt_financials`); SQLite remains the authoritative financial record.
- **Budget pacing & backup audits**: `BudgetService` and `BackupDomainService` execute deterministically; `reasoning` / `main_chat` are invoked only when recommendations or plain-English error explanations are requested.
- **Common SQL fast-paths**: Known merchant spend queries, top merchants, category breakdowns, grocery items, and monthly trends run parameterized SQL builders directly without LLM latency.

---

## 2. Task Routing & Configuration Precedence

All model calls pass through the single central `ModelAdapter` (`backend/ai/model_adapter.py`) backed by `ModelRegistry` (`backend/ai/model_registry.py`).

### Configuration Precedence (Highest -> Lowest)
1. **Explicit per-call or constructor override** (where allowed; still subject to role and capability checks).
2. **Non-empty database-persisted settings** (`app_settings` table in SQLite, editable in **Settings → Role-Based Ollama Local AI** — applied live in FastAPI after atomic commit without restart and synced on every `SyncWorker` poll cycle).
3. **Non-empty role-specific environment variables** (`OLLAMA_CHAT_MODEL`, `OLLAMA_REASONING_MODEL`, `OLLAMA_FAST_MODEL`, `OLLAMA_VISION_MODEL`, `OLLAMA_EMBED_MODEL`).
4. **Built-in role defaults** (`qwen2.5:7b`, `deepseek-r1:8b`, `qwen3.5:4b`, `qwen2.5vl:7b`, `qwen3-embedding:0.6b`).

#### Legacy `OLLAMA_MODEL` Compatibility
- `OLLAMA_MODEL` is preserved strictly for older installations where no database or role-specific environment variable is configured.
- It **never** overrides explicitly configured role-specific DB or environment settings.
- It applies **only** to compatible text-completion roles (`main_chat` and `fast_classifier`), and is **never** used as a fallback for `embedding`, `vision`, or `reasoning`.
- Model capabilities are verified against Ollama metadata (`/api/tags` and `/api/show`), and incompatible models are rejected rather than silently used.

### How to Replace a Model
1. Pull the replacement model manually in Ollama (`ollama pull <model_tag>`). The app **never** auto-downloads missing models.
2. Either update it live in **Settings → Role-Based Ollama Local AI** and click **Test Model** + **Save Changes** (no restart needed), or update the corresponding `OLLAMA_*_MODEL` variable in `.env` and restart.

---

## 3. Windows Ollama Setup

1. Install **Ollama for Windows** so NVIDIA RTX 4050 GPU acceleration works natively on Windows.
2. Pull the five role models in **Windows PowerShell** or **Command Prompt**:
   ```powershell
   ollama pull qwen2.5:7b
   ollama pull deepseek-r1:8b
   ollama pull qwen3.5:4b
   ollama pull qwen2.5vl:7b
   ollama pull qwen3-embedding:0.6b
   ```
3. Configure memory-efficient Windows environment variables for Ollama (16 GB RAM / 6 GB VRAM):
   ```powershell
   setx OLLAMA_NUM_PARALLEL 1
   setx OLLAMA_MAX_LOADED_MODELS 1
   setx OLLAMA_HOST 0.0.0.0:11434
   ```
   > **Security Warning**: Binding `OLLAMA_HOST=0.0.0.0:11434` allows WSL2 to reach Windows Ollama. Restrict port `11434` in **Windows Defender Firewall** so it is NEVER exposed publicly!

4. Restrict Windows Firewall to WSL2 / Localhost only (Admin PowerShell):
   ```powershell
   New-NetFirewallRule -DisplayName "Ollama WSL2 Local Only" `
     -Direction Inbound -Action Allow -Protocol TCP -LocalPort 11434 `
     -RemoteAddress 172.16.0.0/12,127.0.0.1 -Profile Private
   ```

---

## 4. WSL2 Connectivity & `.env` Configuration

Check Ollama availability from WSL2:
```bash
curl -s http://localhost:11434/api/tags
# Or using the Windows gateway IP if mirrored localhost is not enabled:
WIN_IP=$(ip route show default | awk '{print $3}')
curl -s "http://${WIN_IP}:11434/api/tags"
```

Recommended `.env` configuration:
```env
OLLAMA_HOST=http://localhost:11434

OLLAMA_CHAT_MODEL=qwen2.5:7b
OLLAMA_REASONING_MODEL=deepseek-r1:8b
OLLAMA_FAST_MODEL=qwen3.5:4b
OLLAMA_VISION_MODEL=qwen2.5vl:7b
OLLAMA_EMBED_MODEL=qwen3-embedding:0.6b

OLLAMA_NUM_PARALLEL=1
OLLAMA_MAX_LOADED_MODELS=1
OLLAMA_REQUEST_TIMEOUT=180
OLLAMA_KEEP_ALIVE=5m
OLLAMA_CONTEXT_WINDOW=8192
OLLAMA_MAX_RETRIES=2
```

---

## 5. Concurrency, Model Unloading & Observability

- **Central Inference Queue**: `AIExecutionMonitor` inside `ModelAdapter` enforces `OLLAMA_NUM_PARALLEL=1`, queuing concurrent requests safely and reporting queue depth in **Settings → System Resources & AI Queue**.
- **Safe Model Switching**: When `OLLAMA_MAX_LOADED_MODELS=1` and a new task uses a different model than the previous call, `ModelAdapter` sends `keep_alive=0` for the previous model inside the execution lock so an active request's model is never unloaded mid-flight.
- **DeepSeek Reasoning Sanitization**: `ModelAdapter` strips `<think>...</think>` blocks so end users receive clean answers rather than raw internal reasoning tokens.
- **Observability**: Every model call is logged (without raw prompts or sensitive data) to `ai_model_usage_logs` and summarized in **Settings → AI Model Usage & Observability** (`/api/v1/settings/ai-observability`). Every SQL query logs the actual model used in `ai_query_logs`.

---

## 6. PaddleOCR Setup (Isolated WSL2 Environment)

```bash
cd /path/to/Expense_tracker
chmod +x scripts/setup_ocr_env.sh
./scripts/setup_ocr_env.sh
```
In `.env`:
```env
ENABLE_PADDLEOCR=true
OCR_DEVICE=cpu
OCR_MODEL_NAME=PP-OCRv6_small
OCR_PYTHON_PATH=.venv-ocr/bin/python
```
If `.venv-ocr` is unavailable, `ReceiptProcessingAgent` automatically falls back to `qwen2.5vl:7b` (`vision` role).

---

## 7. Starting Services

1. **Ollama (Windows)**: Ensure Ollama desktop/service is running on Windows.
2. **Web App + API (WSL2)**: `./start_app.sh` -> open `http://127.0.0.1:8000`.
3. **Background Sync Worker (WSL2)**: `./start_worker.sh`.

---

## 8. Troubleshooting Guide

1. **Ollama not reachable from WSL2**: Verify `curl.exe http://localhost:11434/api/tags` on Windows, ensure `OLLAMA_HOST=0.0.0.0:11434` if using the WSL2 gateway IP, and use **Settings → Test Connection**.
2. **Model not installed**: Symptoms show `model_not_installed` with exact `ollama pull <model>`. Pull manually in Windows Terminal/PowerShell; the app never auto-pulls.
3. **Slow first response or model switching**: Switching between 7B/8B models under `OLLAMA_MAX_LOADED_MODELS=1` unloads the previous model before loading the next (~5–15s on RTX 4050). Keep `OLLAMA_REQUEST_TIMEOUT=180`.
4. **Out-of-memory (OOM) errors**: Ensure `OLLAMA_NUM_PARALLEL=1`, `OLLAMA_MAX_LOADED_MODELS=1`, `OLLAMA_CONTEXT_WINDOW=8192`, and `OCR_DEVICE=cpu`.
5. **GPU not detected in WSL2 UI**: Ollama runs natively on Windows to use the RTX 4050 directly; WSL2 `nvidia-smi` may report `Not detected from WSL2` even while Windows Ollama uses GPU acceleration.
