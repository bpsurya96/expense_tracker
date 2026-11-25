"""
Expense Tracker Core Settings
Robust configuration management loading from .env and system environment.
"""

import os
from pathlib import Path
from typing import List

from config import REPO_ROOT, resolve_database_config


def _parse_cors_origins(raw: str) -> List[str]:
    defaults = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ]
    extra = [o.strip() for o in raw.split(",") if o.strip() and o.strip() != "*"]
    return list(dict.fromkeys(defaults + extra))


_RESOLVED_DB_PATH, _RESOLVED_DATABASE_URL = resolve_database_config(REPO_ROOT)

LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


class Settings:
    REPO_ROOT: Path = REPO_ROOT
    DB_PATH: str = _RESOLVED_DB_PATH
    DATABASE_URL: str = _RESOLVED_DATABASE_URL

    APP_HOST: str = os.getenv("APP_HOST", "127.0.0.1").strip() or "127.0.0.1"
    APP_PORT: int = int(os.getenv("APP_PORT", "8000"))
    APP_API_TOKEN: str = os.getenv("APP_API_TOKEN", "").strip()
    CORS_ORIGINS: List[str] = _parse_cors_origins(os.getenv("CORS_ORIGINS", ""))

    SERVICE_ACCOUNT_FILE: str = os.getenv(
        "SERVICE_ACCOUNT_FILE",
        str(REPO_ROOT / "service_account.json")
    )

    SHEET_ID: str = os.getenv("SHEET_ID", "")
    INBOX_SHEET_NAME: str = os.getenv("INBOX_SHEET_NAME", "Inbox Queue")
    APPROVED_SHEET_NAME: str = os.getenv("APPROVED_SHEET_NAME", "Approved")

    BILLS_ROOT_FOLDER_ID: str = os.getenv("BILLS_ROOT_FOLDER_ID", "")
    BILLS_INBOX_FOLDER_ID: str = os.getenv("BILLS_INBOX_FOLDER_ID", "")
    BACKUPS_FOLDER_ID: str = os.getenv("BACKUPS_FOLDER_ID", "")

    APPS_SCRIPT_URL: str = os.getenv("APPS_SCRIPT_URL", "")
    SMS_SECRET: str = os.getenv("SMS_SECRET", "")

    TELEGRAM_BOT_TOKEN: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    TELEGRAM_CHAT_ID: str = os.getenv("TELEGRAM_CHAT_ID", "")

    OLLAMA_MODEL: str = os.getenv("OLLAMA_MODEL", "qwen3.5:4b")
    OLLAMA_HOST: str = os.getenv("OLLAMA_HOST", "http://localhost:11434")

    POLL_INTERVAL_SECONDS: int = int(os.getenv("POLL_INTERVAL_SECONDS", "180"))
    AUTO_TIMEOUT_HOURS: int = int(os.getenv("AUTO_TIMEOUT_HOURS", "24"))
    STUCK_LOCK_MINUTES: int = int(os.getenv("STUCK_LOCK_MINUTES", "10"))

    DEFAULT_CURRENCY: str = os.getenv("DEFAULT_CURRENCY", "₹")

    def is_loopback_host(self) -> bool:
        return self.APP_HOST.lower() in LOOPBACK_HOSTS

    def is_auth_required(self) -> bool:
        return bool(self.APP_API_TOKEN) or not self.is_loopback_host()


settings = Settings()
