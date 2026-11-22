#!/usr/bin/env bash
# Expense Tracker Worker — Startup Script
# Ensures Ollama is ready, activates the venv, and runs the worker.
# Usage:  ./start_worker.sh
#   or:   nohup ./start_worker.sh &> worker.log &

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "[$(date '+%H:%M:%S')] Waiting for Ollama to be ready..."
for i in $(seq 1 30); do
    if curl -s http://localhost:11434/api/tags > /dev/null 2>&1; then
        echo "[$(date '+%H:%M:%S')] Ollama is up."
        break
    fi
    sleep 2
done

# Activate virtual environment
source "$SCRIPT_DIR/.venv/bin/activate"

echo "[$(date '+%H:%M:%S')] Starting Expense Worker..."
exec python3 "$SCRIPT_DIR/worker.py"

