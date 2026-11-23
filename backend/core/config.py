"""
Expense Tracker Core Settings
Robust configuration management loading from .env and system environment.
"""

import os
from pathlib import Path
from typing import Optional, List

try:
    from pydantic_settings import BaseSettings
except ImportError:
    from pydantic import BaseModel as BaseSettings

# Root of the repository
REPO_ROOT = Path(__file__).resolve().parent.parent.parent

def _load_env_file(env_path: Path):
    if env_path.exists():
        with open(env_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, val = line.split("=", 1)
                    key = key.strip()
                    val = val.strip().strip('"').strip("'")
                    if key not in os.environ:
                        os.environ[key] = val

_load_env_file(REPO_ROOT / ".env")

class Settings:
    REPO_ROOT: Path = REPO_ROOT
    DB_PATH: str = os.getenv("EXPENSE_DB_PATH", str(REPO_ROOT / "data" / "expense_tracker.db"))
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL",
        f"sqlite:///{REPO_ROOT / 'data' / 'expense_tracker.db'}"
    )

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

settings = Settings()
