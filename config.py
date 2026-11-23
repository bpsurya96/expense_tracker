"""
Expense Tracker — Configuration
Loads credentials and runtime settings securely from environment variables or .env file.
"""

import os
from pathlib import Path

from typing import List, Optional

# Repository base path
REPO_ROOT = Path(__file__).resolve().parent

# Simple .env loader
def load_env_file(env_path: Path):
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

load_env_file(REPO_ROOT / ".env")

# === Database ===
DB_PATH = os.getenv("EXPENSE_DB_PATH", str(REPO_ROOT / "data" / "expense_tracker.db"))

# === Google Service Account ===
SERVICE_ACCOUNT_FILE = os.getenv(
    "SERVICE_ACCOUNT_FILE",
    str(REPO_ROOT / "service_account.json")
)

# === Google Sheet Configuration ===
# Default active sheet ID (Loaded securely from environment, no hardcoded fallbacks)
SHEET_ID = os.getenv("SHEET_ID", "")

# Two-Tab Sheet Architecture
INBOX_SHEET_NAME = os.getenv("INBOX_SHEET_NAME", "Inbox Queue")
APPROVED_SHEET_NAME = os.getenv("APPROVED_SHEET_NAME", "Approved")
LEGACY_INBOX_SHEET_NAME = "Inbox_Queue"
LEGACY_APPROVED_SHEET_NAME = "Approved_Expenses"

# === Google Drive Folder IDs ===
BILLS_ROOT_FOLDER_ID = os.getenv("BILLS_ROOT_FOLDER_ID", "")
BILLS_INBOX_FOLDER_ID = os.getenv("BILLS_INBOX_FOLDER_ID", "")
BACKUPS_FOLDER_ID = os.getenv("BACKUPS_FOLDER_ID", "")

# === Google Apps Script Web App URL ===
APPS_SCRIPT_URL = os.getenv("APPS_SCRIPT_URL", "")

# === Shared Secret ===
SMS_SECRET = os.getenv("SMS_SECRET", "")

# === Telegram Bot Configuration ===
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

# === Ollama ===
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen3.5:4b")
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")

# === Worker Tuning ===
POLL_INTERVAL_SECONDS = int(os.getenv("POLL_INTERVAL_SECONDS", "180"))
AUTO_TIMEOUT_HOURS = int(os.getenv("AUTO_TIMEOUT_HOURS", "24"))
STUCK_LOCK_MINUTES = int(os.getenv("STUCK_LOCK_MINUTES", "10"))

def validate_config(required_keys: Optional[List[str]] = None) -> List[str]:
    """
    Validates that required configuration variables are present and non-empty.
    Returns a list of missing configuration key names.
    NEVER logs or echoes actual secret values.
    """
    if required_keys is None:
        required_keys = ["SHEET_ID", "SERVICE_ACCOUNT_FILE"]
    missing = []
    for k in required_keys:
        val = globals().get(k) or os.getenv(k, "")
        if not val or not str(val).strip():
            missing.append(k)
    return missing

