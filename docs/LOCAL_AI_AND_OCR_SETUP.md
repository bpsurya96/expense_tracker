# Local AI, Ollama (Windows), WSL2 Connectivity & PaddleOCR Setup Guide

## 1. Architecture Overview

This Expense Tracker runs a **hybrid Windows + WSL2** local AI architecture designed for **16 GB RAM** and an **NVIDIA RTX 4050 (6 GB VRAM)**:

| Component | Role | Where It Runs | Default Setting |
| --- | --- | --- | --- |
| **Chat / Reasoning Model** | Categorisation, SQL generation, text fallback | Windows Ollama | `qwen3.5:4b` (`OLLAMA_CHAT_MODEL`) |
| **Vision Model** | Receipt image inspection when OCR is incomplete/complex | Windows Ollama | `qwen3.5:4b` (`OLLAMA_VISION_MODEL`) |
| **Embedding Model** | Product similarity candidates via `/api/embed` | Windows Ollama | `qwen3-embedding:0.6b` (`OLLAMA_EMBED_MODEL`) |
| **OCR Engine** | Pre-extraction of receipt text & bounding boxes | WSL2 (`.venv-ocr`) | PaddleOCR 3.x (`PP-OCRv6_small`, CPU default) |
| **FastAPI + React + SQLite** | Web API, UI, deterministic reconciliation, permanent storage | WSL2 (`.venv`) | SQLite WAL (`data/expense_tracker.db`) |

### Difference Between Models & Engines
- **Chat Model (`OLLAMA_CHAT_MODEL`)**: Interprets ambiguous bank SMS text and generates safe read-only SQL queries.
- **Vision Model (`OLLAMA_VISION_MODEL`)**: Reads receipt photos/rendered PDF pages when OCR text is incomplete, blurry, or has complex layout/discount tables.
- **Embedding Model (`OLLAMA_EMBED_MODEL`)**: Uses Ollama's dedicated `/api/embed` API (`client.embed`) to compute semantic vectors for product candidate matching. It is never used for chat completion and is loaded only on demand.
- **OCR Engine (`PaddleOCR`)**: Fast CPU text extractor running in an isolated Python virtualenv (`.venv-ocr`) so the main backend stays lightweight and never breaks if OCR is disabled or unconfigured.

---

## 2. Windows Ollama Setup

1. Install **Ollama for Windows** from the official installer so NVIDIA RTX 4050 GPU acceleration works natively on Windows.
2. Pull the required models in **Windows PowerShell** or **Command Prompt** (the Expense Tracker never auto-downloads models at startup):
   ```powershell
   ollama pull qwen3.5:4b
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
   Verify no public allow rule exists for TCP 11434 in Windows Defender Firewall.

---

## 3. WSL2 Connectivity Guide

From WSL2 Ubuntu, determine your Windows host IP dynamically (do **not** hardcode an IP in committed code):

```bash
ip route show default | awk '{print $3}'
```

Test connectivity from WSL2:

```bash
WIN_IP=$(ip route show default | awk '{print $3}')
curl -s "http://${WIN_IP}:11434/api/tags"
```

Set `.env` in WSL2:

```env
OLLAMA_HOST=http://<WINDOWS_HOST_IP>:11434
OLLAMA_MODEL=qwen3.5:4b
OLLAMA_CHAT_MODEL=qwen3.5:4b
OLLAMA_VISION_MODEL=qwen3.5:4b
OLLAMA_EMBED_MODEL=qwen3-embedding:0.6b
OLLAMA_NUM_PARALLEL=1
OLLAMA_MAX_LOADED_MODELS=1
OLLAMA_CONTEXT_WINDOW=8192
```

*(Note: If WSL2 mirrored networking or localhost forwarding is enabled on your Windows machine, `http://localhost:11434` may also work. You can verify either URL using **Settings → Ollama Local AI → Test Connection**.)*

---

## 4. PaddleOCR Setup (Isolated WSL2 Environment)

PaddleOCR runs in a separate `.venv-ocr` virtualenv so `paddlepaddle` / `paddleocr` never conflict with the main `.venv`.

```bash
cd /path/to/Expense_tracker
chmod +x scripts/setup_ocr_env.sh
./scripts/setup_ocr_env.sh
```

This creates `.venv-ocr`, installs CPU-only `paddlepaddle>=3.0.0` and `paddleocr>=3.0.0` (never CUDA automatically), and runs a health check.

In `.env`:
```env
ENABLE_PADDLEOCR=true
OCR_DEVICE=cpu
OCR_MODEL_NAME=PP-OCRv6_small
OCR_PYTHON_PATH=.venv-ocr/bin/python
```

If `.venv-ocr` is not installed or `ENABLE_PADDLEOCR=false`, receipt processing automatically falls back to the Qwen Vision pipeline.

---

## 5. Starting Services

1. **Ollama (Windows)**: Ensure Ollama desktop/service is running on Windows.
2. **Web App + API (WSL2)**:
   ```bash
   ./start_app.sh
   ```
   Open `http://127.0.0.1:8000`.
3. **Background SMS & Sheets Sync Worker (WSL2)**:
   ```bash
   ./start_worker.sh
   ```

---

## 6. Troubleshooting Guide

### 1. Ollama not reachable from WSL2
- Check Ollama is running on Windows: `curl.exe http://localhost:11434/api/tags`.
- Check Windows Ollama is listening on `0.0.0.0:11434` (`OLLAMA_HOST=0.0.0.0:11434`) and restart Ollama.
- Check WSL2 gateway IP (`ip route show default | awk '{print $3}'`) and test `curl http://<IP>:11434/api/tags`.
- Check Windows Defender Firewall allows TCP port `11434` from the WSL2 `172.16.0.0/12` subnet.

### 2. NVIDIA GPU not detected
- Run `nvidia-smi` on Windows PowerShell and verify RTX 4050 drivers are installed.
- Ollama runs natively on Windows specifically so it can use the Windows NVIDIA driver directly without needing CUDA inside WSL2.
- Inside WSL2, if `nvidia-smi` is not exposed or fails, Settings → System Resources honestly reports `Not detected from WSL2` while Windows Ollama still uses the GPU.

### 3. Model not installed
- Symptoms: Settings shows `Model not installed` or extraction fails with `ollama pull <model>`.
- Fix in Windows PowerShell:
  ```powershell
  ollama pull qwen3.5:4b
  ollama pull qwen3-embedding:0.6b
  ```

### 4. Out-of-memory (OOM) errors
- Ensure `OLLAMA_NUM_PARALLEL=1` and `OLLAMA_MAX_LOADED_MODELS=1` are set on Windows Ollama and in `.env`.
- Keep `OLLAMA_CONTEXT_WINDOW=8192` and `OCR_DEVICE=cpu`.
- Reduce `RECEIPT_MAX_IMAGE_DIMENSION` (e.g. `1024`) or `RECEIPT_MAX_PAGES` (e.g. `4`) in Settings → Advanced.

### 5. PaddleOCR import errors
- Run `./scripts/setup_ocr_env.sh` inside WSL2.
- Ensure you are NOT trying to `import paddleocr` from `.venv`; it belongs strictly in `.venv-ocr`.

### 6. OCR environment unavailable
- Symptoms: Settings → PaddleOCR shows `OCR environment unavailable`.
- Non-blocking: Receipts still process via Qwen Vision automatically.
- To enable PaddleOCR, run `./scripts/setup_ocr_env.sh` and click **Test OCR** in Settings.
