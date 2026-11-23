#!/usr/bin/env bash
# ==============================================================================
# BPS Expense — Application Startup Script
# Activates virtualenv and runs FastAPI backend + React SPA
# ==============================================================================

set -e
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

if [ -d ".venv" ]; then
    source .venv/bin/activate
elif [ -d "venv" ]; then
    source venv/bin/activate
fi

python3 run.py
