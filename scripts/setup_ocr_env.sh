#!/usr/bin/env bash
# ==============================================================================
# Expense Tracker — Isolated PaddleOCR 3.x Virtual Environment Setup (WSL2)
# Creates .venv-ocr completely separate from the main backend .venv.
# Installs CPU-only PaddlePaddle + PaddleOCR 3.x (never CUDA automatically).
# ==============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
OCR_VENV="$REPO_ROOT/.venv-ocr"

echo "=== Expense Tracker PaddleOCR Environment Setup ==="
echo "Repository: $REPO_ROOT"
echo "Target OCR virtualenv: $OCR_VENV"
echo "Note: Main backend environment (.venv) will NOT be modified."

if ! command -v python3 >/dev/null 2>&1; then
    echo "ERROR: python3 is required."
    exit 1
fi

if [ ! -d "$OCR_VENV" ]; then
    echo "Creating isolated virtual environment at $OCR_VENV..."
    python3 -m venv "$OCR_VENV"
fi

"$OCR_VENV/bin/python" -m pip install --upgrade pip
"$OCR_VENV/bin/pip" install -r "$REPO_ROOT/requirements-ocr.txt"

echo ""
echo "Verifying isolated PaddleOCR health check..."
PYTHONPATH="$REPO_ROOT" "$OCR_VENV/bin/python" -m backend.ocr.worker_cli --health --device cpu --model PP-OCRv6_small

echo ""
echo "✅ PaddleOCR environment setup complete."
echo "Configure .env with:"
echo "  ENABLE_PADDLEOCR=true"
echo "  OCR_DEVICE=cpu"
echo "  OCR_MODEL_NAME=PP-OCRv6_small"
echo "  OCR_PYTHON_PATH=$OCR_VENV/bin/python"
