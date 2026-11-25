#!/usr/bin/env python3
"""
BPS Expense Application Runner
Starts the FastAPI backend and serves the React + Vite Single-Page Application.
Usage:
    python3 run.py
    # or
    ./start_app.sh
"""

import sys
import uvicorn
from pathlib import Path

# Add project root to sys.path
REPO_ROOT = Path(__file__).resolve().parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.core.database import initialize_database
from backend.core.config import settings


def main():
    host = settings.APP_HOST
    port = settings.APP_PORT

    if not settings.is_loopback_host() and not settings.APP_API_TOKEN:
        print(
            "SECURITY ERROR: Refusing to bind to non-loopback host "
            f"'{host}' without APP_API_TOKEN configured."
        )
        sys.exit(1)

    print("=" * 65)
    print(" 📖 BPS Expense — Modern AI-Powered Personal Finance Hub")
    print("=" * 65)
    print(f" • Database:         {settings.DB_PATH}")
    print(f" • Bind Address:     http://{host}:{port}")
    print(f" • Interactive Docs: http://{host}:{port}/docs")
    print(f" • API Health:       http://{host}:{port}/api/health")
    print("=" * 65)
    print("Press Ctrl+C to stop the server.\n")

    # Safely ensure tables and migrations exist without overwriting data
    initialize_database()

    reload_mode = "--reload" in sys.argv
    uvicorn.run(
        "backend.main:app",
        host=host,
        port=port,
        reload=reload_mode,
        log_level="info"
    )

if __name__ == "__main__":
    main()
