"""
BPS Expense FastAPI Application Entrypoint
Decoupled API serving dashboard, transactions, approvals, AI, budgets, and backups.
"""

import hmac
import sys
from pathlib import Path

# Ensure repo root is on sys.path
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.core.config import settings
from backend.core.categories import get_transaction_categories, get_micro_categories
from backend.core.database import initialize_database

# API Routers
from backend.api.v1.dashboard import router as dashboard_router
from backend.api.v1.transactions import router as transactions_router
from backend.api.v1.inbox import router as inbox_router
from backend.api.v1.budgets import router as budgets_router
from backend.api.v1.backup import router as backup_router
from backend.api.v1.settings import router as settings_router
from backend.api.v1.ai import router as ai_router
from backend.api.v1.database import router as database_router
from backend.api.v1.products import router as products_router
from backend.api.v1.receipts import router as receipts_router

# Safely initialize tables and run non-destructive migrations
initialize_database()

app = FastAPI(
    title="BPS Expense API",
    description="Modern, local-first personal finance platform with multi-agent AI.",
    version="2.0.0",
    docs_url="/docs",
    redoc_url="/redoc"
)

# Strict CORS configuration for local React / Vite frontend (no wildcard)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-API-Key"],
)


@app.middleware("http")
async def enforce_api_auth_when_required(request: Request, call_next):
    """
    Loopback local-first usage works with zero friction.
    If APP_API_TOKEN is configured or the server is bound to a non-loopback host,
    require bearer/header token authentication on /api/v1/* endpoints.
    """
    path = request.url.path
    if path.startswith("/api/v1/") and path != "/api/v1/health":
        if settings.is_auth_required():
            expected = settings.APP_API_TOKEN
            if not expected:
                return JSONResponse(
                    status_code=403,
                    content={"detail": "APP_API_TOKEN must be configured for non-loopback access."}
                )
            auth_header = request.headers.get("Authorization", "")
            bearer_token = auth_header[7:].strip() if auth_header.startswith("Bearer ") else ""
            provided = bearer_token or request.headers.get("X-API-Key", "").strip()
            if not provided or not hmac.compare_digest(provided, expected):
                return JSONResponse(
                    status_code=401,
                    content={"detail": "Authentication required."}
                )
    response = await call_next(request)
    if path == "/" or path.endswith(".html"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
    return response

# Mount API Routers under /api/v1
app.include_router(dashboard_router, prefix="/api/v1")
app.include_router(transactions_router, prefix="/api/v1")
app.include_router(inbox_router, prefix="/api/v1")
app.include_router(budgets_router, prefix="/api/v1")
app.include_router(backup_router, prefix="/api/v1")
app.include_router(settings_router, prefix="/api/v1")
app.include_router(ai_router, prefix="/api/v1")
app.include_router(database_router, prefix="/api/v1")
app.include_router(products_router, prefix="/api/v1")
app.include_router(receipts_router, prefix="/api/v1")

@app.get("/api/v1/categories", tags=["Settings"])
def list_canonical_categories():
    return {
        "transaction_categories": get_transaction_categories(),
        "micro_categories": get_micro_categories(),
    }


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
