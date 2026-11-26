"""
Expense Tracker Core Settings
Robust configuration management loading from .env and system environment.
"""

import os
from pathlib import Path
from typing import List

from config import (
    REPO_ROOT,
    resolve_database_config,
    OLLAMA_MODEL as _ENV_OLLAMA_MODEL,
    OLLAMA_HOST as _ENV_OLLAMA_HOST,
    OLLAMA_CHAT_MODEL as _ENV_OLLAMA_CHAT_MODEL,
    OLLAMA_VISION_MODEL as _ENV_OLLAMA_VISION_MODEL,
    OLLAMA_EMBED_MODEL as _ENV_OLLAMA_EMBED_MODEL,
    OLLAMA_NUM_PARALLEL as _ENV_OLLAMA_NUM_PARALLEL,
    OLLAMA_MAX_LOADED_MODELS as _ENV_OLLAMA_MAX_LOADED_MODELS,
    OLLAMA_TIMEOUT_SECONDS as _ENV_OLLAMA_TIMEOUT_SECONDS,
    OLLAMA_KEEP_ALIVE as _ENV_OLLAMA_KEEP_ALIVE,
    OLLAMA_CONTEXT_WINDOW as _ENV_OLLAMA_CONTEXT_WINDOW,
    OLLAMA_MAX_RETRIES as _ENV_OLLAMA_MAX_RETRIES,
    ENABLE_VISION as _ENV_ENABLE_VISION,
    ENABLE_EMBEDDINGS as _ENV_ENABLE_EMBEDDINGS,
    ENABLE_PADDLEOCR as _ENV_ENABLE_PADDLEOCR,
    OCR_DEVICE as _ENV_OCR_DEVICE,
    OCR_MODEL_NAME as _ENV_OCR_MODEL_NAME,
    OCR_PYTHON_PATH as _ENV_OCR_PYTHON_PATH,
    OCR_TIMEOUT_SECONDS as _ENV_OCR_TIMEOUT_SECONDS,
    RECEIPT_MAX_PAGES as _ENV_RECEIPT_MAX_PAGES,
    RECEIPT_MAX_IMAGE_DIMENSION as _ENV_RECEIPT_MAX_IMAGE_DIMENSION,
    RECEIPT_MAX_FILE_SIZE_MB as _ENV_RECEIPT_MAX_FILE_SIZE_MB,
)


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

    OLLAMA_MODEL: str = _ENV_OLLAMA_MODEL
    OLLAMA_HOST: str = _ENV_OLLAMA_HOST
    OLLAMA_CHAT_MODEL: str = _ENV_OLLAMA_CHAT_MODEL
    OLLAMA_VISION_MODEL: str = _ENV_OLLAMA_VISION_MODEL
    OLLAMA_EMBED_MODEL: str = _ENV_OLLAMA_EMBED_MODEL
    OLLAMA_NUM_PARALLEL: int = _ENV_OLLAMA_NUM_PARALLEL
    OLLAMA_MAX_LOADED_MODELS: int = _ENV_OLLAMA_MAX_LOADED_MODELS
    OLLAMA_TIMEOUT_SECONDS: float = _ENV_OLLAMA_TIMEOUT_SECONDS
    OLLAMA_KEEP_ALIVE: str = _ENV_OLLAMA_KEEP_ALIVE
    OLLAMA_CONTEXT_WINDOW: int = _ENV_OLLAMA_CONTEXT_WINDOW
    OLLAMA_MAX_RETRIES: int = _ENV_OLLAMA_MAX_RETRIES

    ENABLE_VISION: bool = _ENV_ENABLE_VISION
    ENABLE_EMBEDDINGS: bool = _ENV_ENABLE_EMBEDDINGS
    ENABLE_PADDLEOCR: bool = _ENV_ENABLE_PADDLEOCR

    OCR_DEVICE: str = _ENV_OCR_DEVICE
    OCR_MODEL_NAME: str = _ENV_OCR_MODEL_NAME
    OCR_PYTHON_PATH: str = _ENV_OCR_PYTHON_PATH
    OCR_TIMEOUT_SECONDS: float = _ENV_OCR_TIMEOUT_SECONDS

    RECEIPT_MAX_PAGES: int = _ENV_RECEIPT_MAX_PAGES
    RECEIPT_MAX_IMAGE_DIMENSION: int = _ENV_RECEIPT_MAX_IMAGE_DIMENSION
    RECEIPT_MAX_FILE_SIZE_MB: int = _ENV_RECEIPT_MAX_FILE_SIZE_MB

    # Track whether chat/vision were explicitly set independently from OLLAMA_MODEL
    _CHAT_MODEL_EXPLICIT: bool = bool((os.getenv("OLLAMA_CHAT_MODEL") or "").strip())
    _VISION_MODEL_EXPLICIT: bool = bool((os.getenv("OLLAMA_VISION_MODEL") or "").strip())

    POLL_INTERVAL_SECONDS: int = int(os.getenv("POLL_INTERVAL_SECONDS", "180"))
    AUTO_TIMEOUT_HOURS: int = int(os.getenv("AUTO_TIMEOUT_HOURS", "24"))
    STUCK_LOCK_MINUTES: int = int(os.getenv("STUCK_LOCK_MINUTES", "10"))

    DEFAULT_CURRENCY: str = os.getenv("DEFAULT_CURRENCY", "₹")

    def is_loopback_host(self) -> bool:
        return self.APP_HOST.lower() in LOOPBACK_HOSTS

    def is_auth_required(self) -> bool:
        return bool(self.APP_API_TOKEN) or not self.is_loopback_host()


settings = Settings()
