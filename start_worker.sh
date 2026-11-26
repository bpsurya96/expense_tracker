#!/usr/bin/env bash
# Expense Tracker Worker — Startup Script
# Ensures Ollama is ready, activates the venv, and runs the worker.
# Usage:  ./start_worker.sh
#   or:   nohup ./start_worker.sh &> worker.log &

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

OLLAMA_CHECK_HOST="${OLLAMA_HOST:-http://localhost:11434}"
if [ -f "$SCRIPT_DIR/.env" ]; then
    ENV_HOST=$(grep -E '^OLLAMA_HOST=' "$SCRIPT_DIR/.env" | tail -n1 | cut -d= -f2- | tr -d '"' | tr -d "'")
    if [ -n "${ENV_HOST:-}" ]; then
        OLLAMA_CHECK_HOST="$ENV_HOST"
    fi
fi

echo "[$(date '+%H:%M:%S')] Checking Ollama at $OLLAMA_CHECK_HOST (non-blocking)..."
for i in $(seq 1 5); do
    if curl -s "${OLLAMA_CHECK_HOST%/}/api/tags" > /dev/null 2>&1; then
        echo "[$(date '+%H:%M:%S')] Ollama is reachable."
        break
    fi
    sleep 1
done

# Activate virtual environment
source "$SCRIPT_DIR/.venv/bin/activate"

echo "[$(date '+%H:%M:%S')] Starting Expense Worker..."
exec python3 "$SCRIPT_DIR/worker.py"

