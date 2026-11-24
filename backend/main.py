"""
BPS Expense FastAPI Application Entrypoint
Decoupled API serving dashboard, transactions, approvals, AI, budgets, and backups.
"""

import sys
from pathlib import Path

# Ensure repo root is on sys.path
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from backend.core.database import Base, engine

# API Routers
from backend.api.v1.dashboard import router as dashboard_router
from backend.api.v1.transactions import router as transactions_router
from backend.api.v1.inbox import router as inbox_router
from backend.api.v1.budgets import router as budgets_router
from backend.api.v1.backup import router as backup_router
from backend.api.v1.settings import router as settings_router
from backend.api.v1.ai import router as ai_router
from backend.api.v1.database import router as database_router

# Ensure all database tables exist
Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="BPS Expense API",
    description="Modern, local-first personal finance platform with multi-agent AI.",
    version="2.0.0",
    docs_url="/docs",
    redoc_url="/redoc"
)

# CORS configuration for local React / Vite frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "*"
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount API Routers under /api/v1
app.include_router(dashboard_router, prefix="/api/v1")
app.include_router(transactions_router, prefix="/api/v1")
app.include_router(inbox_router, prefix="/api/v1")
app.include_router(budgets_router, prefix="/api/v1")
app.include_router(backup_router, prefix="/api/v1")
app.include_router(settings_router, prefix="/api/v1")
app.include_router(ai_router, prefix="/api/v1")
app.include_router(database_router, prefix="/api/v1")

@app.get("/api/health", tags=["Health"])
@app.get("/api/v1/health", tags=["Health"])
def health_check():
    return {
        "status": "healthy",
        "version": "2.0.0",
        "database": "sqlite_wal",
        "service": "BPS Expense API"
    }

# Serve React static assets if built
frontend_dist = REPO_ROOT / "frontend" / "dist"
if frontend_dist.exists():
    app.mount("/", StaticFiles(directory=str(frontend_dist), html=True), name="frontend")
