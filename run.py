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

from backend.core.database import Base, engine
from backend.core.config import settings

def main():
    print("=" * 65)
    print(" 📖 BPS Expense — Modern AI-Powered Personal Finance Hub")
    print("=" * 65)
    print(f" • Database: {settings.DB_PATH}")
    print(f" • Web App UI:       http://localhost:8000")
    print(f" • Interactive Docs: http://localhost:8000/docs")
    print(f" • API Health:       http://localhost:8000/api/health")
    print("=" * 65)
    print("Press Ctrl+C to stop the server.\n")

    # Ensure tables exist
    Base.metadata.create_all(bind=engine)

    reload_mode = "--reload" in sys.argv
    uvicorn.run(
        "backend.main:app",
        host="0.0.0.0",
        port=8000,
        reload=reload_mode,
        log_level="info"
    )

if __name__ == "__main__":
    main()
