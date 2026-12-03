"""
Expense Tracker Core Settings
Robust configuration management loading from .env and system environment.
"""

import os
import sqlite3
from pathlib import Path
from typing import Dict, List, Optional

from config import (
    REPO_ROOT,
    resolve_database_config,
    DEFAULT_OLLAMA_CHAT_MODEL,
    DEFAULT_OLLAMA_REASONING_MODEL,
    DEFAULT_OLLAMA_FAST_MODEL,
    DEFAULT_OLLAMA_VISION_MODEL,
    DEFAULT_OLLAMA_EMBED_MODEL,
    OLLAMA_MODEL_EXPLICIT as _ENV_OLLAMA_MODEL_EXPLICIT,
    OLLAMA_MODEL as _ENV_OLLAMA_MODEL,
    OLLAMA_HOST as _ENV_OLLAMA_HOST,
    OLLAMA_CHAT_MODEL as _ENV_OLLAMA_CHAT_MODEL,
    OLLAMA_REASONING_MODEL as _ENV_OLLAMA_REASONING_MODEL,
    OLLAMA_FAST_MODEL as _ENV_OLLAMA_FAST_MODEL,
    OLLAMA_VISION_MODEL as _ENV_OLLAMA_VISION_MODEL,
    OLLAMA_EMBED_MODEL as _ENV_OLLAMA_EMBED_MODEL,
    OLLAMA_CHAT_FALLBACK_MODEL as _ENV_OLLAMA_CHAT_FALLBACK_MODEL,
    OLLAMA_REASONING_FALLBACK_MODEL as _ENV_OLLAMA_REASONING_FALLBACK_MODEL,
    OLLAMA_FAST_FALLBACK_MODEL as _ENV_OLLAMA_FAST_FALLBACK_MODEL,
    OLLAMA_VISION_FALLBACK_MODEL as _ENV_OLLAMA_VISION_FALLBACK_MODEL,
    OLLAMA_NUM_PARALLEL as _ENV_OLLAMA_NUM_PARALLEL,
    OLLAMA_MAX_LOADED_MODELS as _ENV_OLLAMA_MAX_LOADED_MODELS,
    OLLAMA_REQUEST_TIMEOUT as _ENV_OLLAMA_REQUEST_TIMEOUT,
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
    OLLAMA_REASONING_MODEL: str = _ENV_OLLAMA_REASONING_MODEL
    OLLAMA_FAST_MODEL: str = _ENV_OLLAMA_FAST_MODEL
    OLLAMA_VISION_MODEL: str = _ENV_OLLAMA_VISION_MODEL
    OLLAMA_EMBED_MODEL: str = _ENV_OLLAMA_EMBED_MODEL

    OLLAMA_CHAT_FALLBACK_MODEL: str = _ENV_OLLAMA_CHAT_FALLBACK_MODEL
    OLLAMA_REASONING_FALLBACK_MODEL: str = _ENV_OLLAMA_REASONING_FALLBACK_MODEL
    OLLAMA_FAST_FALLBACK_MODEL: str = _ENV_OLLAMA_FAST_FALLBACK_MODEL
    OLLAMA_VISION_FALLBACK_MODEL: str = _ENV_OLLAMA_VISION_FALLBACK_MODEL

    OLLAMA_NUM_PARALLEL: int = _ENV_OLLAMA_NUM_PARALLEL
    OLLAMA_MAX_LOADED_MODELS: int = _ENV_OLLAMA_MAX_LOADED_MODELS
    OLLAMA_REQUEST_TIMEOUT: float = _ENV_OLLAMA_REQUEST_TIMEOUT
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

    # Track whether role models or legacy OLLAMA_MODEL were explicitly overridden via env or DB settings
    _LEGACY_MODEL_EXPLICIT: bool = _ENV_OLLAMA_MODEL_EXPLICIT
    _CHAT_MODEL_EXPLICIT: bool = bool((os.getenv("OLLAMA_CHAT_MODEL") or "").strip())
    _REASONING_MODEL_EXPLICIT: bool = bool((os.getenv("OLLAMA_REASONING_MODEL") or "").strip())
    _FAST_MODEL_EXPLICIT: bool = bool((os.getenv("OLLAMA_FAST_MODEL") or "").strip())
    _VISION_MODEL_EXPLICIT: bool = bool((os.getenv("OLLAMA_VISION_MODEL") or "").strip())
    _EMBED_MODEL_EXPLICIT: bool = bool((os.getenv("OLLAMA_EMBED_MODEL") or "").strip())
    # Track which source currently supplies each setting ('db', 'env', 'legacy_fallback', or 'default')
    _ROLE_SOURCES: Dict[str, str] = {}

    POLL_INTERVAL_SECONDS: int = int(os.getenv("POLL_INTERVAL_SECONDS", "180"))
    AUTO_TIMEOUT_HOURS: int = int(os.getenv("AUTO_TIMEOUT_HOURS", "24"))
    STUCK_LOCK_MINUTES: int = int(os.getenv("STUCK_LOCK_MINUTES", "10"))

    DEFAULT_CURRENCY: str = os.getenv("DEFAULT_CURRENCY", "₹")

    def is_loopback_host(self) -> bool:
        return self.APP_HOST.lower() in LOOPBACK_HOSTS

    def is_auth_required(self) -> bool:
        return bool(self.APP_API_TOKEN) or not self.is_loopback_host()


settings = Settings()


def _parse_bool_setting(val: Optional[str], default: bool) -> bool:
    if val is None or not str(val).strip():
        return default
    return str(val).strip().lower() in ("1", "true", "yes", "on")


def apply_persisted_settings(persisted: Dict[str, str]) -> None:
    """
    Apply database-persisted settings onto the shared runtime `settings` object.

    Single authoritative precedence rule (highest -> lowest):
    1. Per-call explicit `model=` / `ModelAdapter(...)` constructor argument (where allowed)
    2. Non-empty database-persisted `app_settings` role-specific setting
    3. Non-empty role-specific environment variable (`OLLAMA_CHAT_MODEL`, `OLLAMA_REASONING_MODEL`,
       `OLLAMA_FAST_MODEL`, `OLLAMA_VISION_MODEL`, `OLLAMA_EMBED_MODEL`)
    4. Built-in role default (`qwen2.5:7b`, `deepseek-r1:8b`, `qwen3.5:4b`,
       `qwen2.5vl:7b`, `qwen3-embedding:0.6b`)
    Legacy compatibility:
    - `OLLAMA_MODEL` is preserved for older installations where no DB/env role-specific setting
      is configured, and applies ONLY to compatible completion roles (`main_chat`, `fast_classifier`).
    - Never overrides explicitly configured role-specific models.
    - Never used as a fallback for `embedding`, `vision`, or `reasoning`.
    """
    sources: Dict[str, str] = {}

    db_currency = (persisted.get("currency") or "").strip()
    settings.DEFAULT_CURRENCY = db_currency or (os.getenv("DEFAULT_CURRENCY", "₹") or "₹")

    db_host = (persisted.get("ollama_host") or "").strip().rstrip("/")
    settings.OLLAMA_HOST = db_host or (os.getenv("OLLAMA_HOST", "http://localhost:11434").strip() or "http://localhost:11434").rstrip("/")

    db_legacy = (persisted.get("ollama_model") or "").strip()
    env_legacy = (os.getenv("OLLAMA_MODEL") or "").strip()
    if db_legacy:
        settings.OLLAMA_MODEL = db_legacy
        settings._LEGACY_MODEL_EXPLICIT = True
    elif env_legacy:
        settings.OLLAMA_MODEL = env_legacy
        settings._LEGACY_MODEL_EXPLICIT = True
    else:
        settings.OLLAMA_MODEL = DEFAULT_OLLAMA_FAST_MODEL
        settings._LEGACY_MODEL_EXPLICIT = False

    role_specs = [
        ("main_chat", "ollama_chat_model", "OLLAMA_CHAT_MODEL", "_CHAT_MODEL_EXPLICIT", DEFAULT_OLLAMA_CHAT_MODEL, True),
        ("reasoning", "ollama_reasoning_model", "OLLAMA_REASONING_MODEL", "_REASONING_MODEL_EXPLICIT", DEFAULT_OLLAMA_REASONING_MODEL, False),
        ("fast_classifier", "ollama_fast_model", "OLLAMA_FAST_MODEL", "_FAST_MODEL_EXPLICIT", DEFAULT_OLLAMA_FAST_MODEL, True),
        ("vision", "ollama_vision_model", "OLLAMA_VISION_MODEL", "_VISION_MODEL_EXPLICIT", DEFAULT_OLLAMA_VISION_MODEL, False),
        ("embedding", "ollama_embed_model", "OLLAMA_EMBED_MODEL", "_EMBED_MODEL_EXPLICIT", DEFAULT_OLLAMA_EMBED_MODEL, False),
    ]
    for role_key, db_key, attr_name, explicit_attr, default_val, allow_legacy in role_specs:
        db_val = (persisted.get(db_key) or "").strip()
        if db_val:
            setattr(settings, attr_name, db_val)
            setattr(settings, explicit_attr, True)
            sources[role_key] = "db"
        else:
            env_val = (os.getenv(attr_name) or "").strip()
            if env_val:
                setattr(settings, attr_name, env_val)
                setattr(settings, explicit_attr, True)
                sources[role_key] = "env"
            elif allow_legacy and settings._LEGACY_MODEL_EXPLICIT and settings.OLLAMA_MODEL:
                setattr(settings, attr_name, settings.OLLAMA_MODEL)
                setattr(settings, explicit_attr, False)
                sources[role_key] = "legacy_fallback"
            else:
                setattr(settings, attr_name, default_val)
                setattr(settings, explicit_attr, False)
                sources[role_key] = "default"

    settings._ROLE_SOURCES = sources

    fallback_specs = [
        ("ollama_chat_fallback_model", "OLLAMA_CHAT_FALLBACK_MODEL", _ENV_OLLAMA_CHAT_FALLBACK_MODEL),
        ("ollama_reasoning_fallback_model", "OLLAMA_REASONING_FALLBACK_MODEL", _ENV_OLLAMA_REASONING_FALLBACK_MODEL),
        ("ollama_fast_fallback_model", "OLLAMA_FAST_FALLBACK_MODEL", _ENV_OLLAMA_FAST_FALLBACK_MODEL),
        ("ollama_vision_fallback_model", "OLLAMA_VISION_FALLBACK_MODEL", _ENV_OLLAMA_VISION_FALLBACK_MODEL),
    ]
    for db_key, attr_name, env_default in fallback_specs:
        if db_key in persisted:
            setattr(settings, attr_name, (persisted.get(db_key) or "").strip())
        else:
            setattr(settings, attr_name, (os.getenv(attr_name) or env_default or "").strip())

    if persisted.get("ollama_num_parallel"):
        try:
            settings.OLLAMA_NUM_PARALLEL = max(1, int(persisted["ollama_num_parallel"]))
        except ValueError:
            pass
    else:
        settings.OLLAMA_NUM_PARALLEL = _ENV_OLLAMA_NUM_PARALLEL

    if persisted.get("ollama_max_loaded_models"):
        try:
            settings.OLLAMA_MAX_LOADED_MODELS = max(1, int(persisted["ollama_max_loaded_models"]))
        except ValueError:
            pass
    else:
        settings.OLLAMA_MAX_LOADED_MODELS = _ENV_OLLAMA_MAX_LOADED_MODELS

    if persisted.get("ollama_timeout_seconds"):
        try:
            t_val = float(persisted["ollama_timeout_seconds"])
            settings.OLLAMA_TIMEOUT_SECONDS = t_val
            settings.OLLAMA_REQUEST_TIMEOUT = t_val
        except ValueError:
            pass
    else:
        settings.OLLAMA_TIMEOUT_SECONDS = _ENV_OLLAMA_TIMEOUT_SECONDS
        settings.OLLAMA_REQUEST_TIMEOUT = _ENV_OLLAMA_REQUEST_TIMEOUT

    if persisted.get("ollama_keep_alive"):
        settings.OLLAMA_KEEP_ALIVE = persisted["ollama_keep_alive"].strip()
    else:
        settings.OLLAMA_KEEP_ALIVE = _ENV_OLLAMA_KEEP_ALIVE

    if persisted.get("ollama_context_window"):
        try:
            settings.OLLAMA_CONTEXT_WINDOW = int(persisted["ollama_context_window"])
        except ValueError:
            pass
    else:
        settings.OLLAMA_CONTEXT_WINDOW = _ENV_OLLAMA_CONTEXT_WINDOW

    if persisted.get("ollama_max_retries"):
        try:
            settings.OLLAMA_MAX_RETRIES = max(0, int(persisted["ollama_max_retries"]))
        except ValueError:
            pass
    else:
        settings.OLLAMA_MAX_RETRIES = _ENV_OLLAMA_MAX_RETRIES

    settings.ENABLE_VISION = (
        _parse_bool_setting(persisted.get("enable_vision"), _ENV_ENABLE_VISION)
        if "enable_vision" in persisted
        else _ENV_ENABLE_VISION
    )
    settings.ENABLE_EMBEDDINGS = (
        _parse_bool_setting(persisted.get("enable_embeddings"), _ENV_ENABLE_EMBEDDINGS)
        if "enable_embeddings" in persisted
        else _ENV_ENABLE_EMBEDDINGS
    )
    settings.ENABLE_PADDLEOCR = (
        _parse_bool_setting(persisted.get("enable_paddleocr"), _ENV_ENABLE_PADDLEOCR)
        if "enable_paddleocr" in persisted
        else _ENV_ENABLE_PADDLEOCR
    )
    settings.OCR_DEVICE = (persisted.get("ocr_device") or _ENV_OCR_DEVICE).strip().lower()
    settings.OCR_MODEL_NAME = (persisted.get("ocr_model_name") or _ENV_OCR_MODEL_NAME).strip()

    if persisted.get("receipt_max_pages"):
        try:
            settings.RECEIPT_MAX_PAGES = int(persisted["receipt_max_pages"])
        except ValueError:
            pass
    else:
        settings.RECEIPT_MAX_PAGES = _ENV_RECEIPT_MAX_PAGES

    if persisted.get("receipt_max_image_dimension"):
        try:
            settings.RECEIPT_MAX_IMAGE_DIMENSION = int(persisted["receipt_max_image_dimension"])
        except ValueError:
            pass
    else:
        settings.RECEIPT_MAX_IMAGE_DIMENSION = _ENV_RECEIPT_MAX_IMAGE_DIMENSION

    if persisted.get("receipt_max_file_size_mb"):
        try:
            settings.RECEIPT_MAX_FILE_SIZE_MB = int(persisted["receipt_max_file_size_mb"])
        except ValueError:
            pass
    else:
        settings.RECEIPT_MAX_FILE_SIZE_MB = _ENV_RECEIPT_MAX_FILE_SIZE_MB


def sync_settings_from_db(db_path: Optional[str] = None) -> Dict[str, str]:
    """
    Read `app_settings` from SQLite (if present) and apply them onto `settings`.
    Safe to call from FastAPI startup, Settings API, or background SyncWorker.
    """
    target_path = (db_path or settings.DB_PATH or "").strip()
    if not target_path or target_path == ":memory:":
        return {}
    if not Path(target_path).exists():
        return {}
    try:
        conn = sqlite3.connect(target_path, timeout=5.0)
        try:
            cur = conn.cursor()
            cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='app_settings';")
            if not cur.fetchone():
                return {}
            cur.execute("SELECT key, value FROM app_settings;")
            persisted = {str(row[0]): str(row[1]) for row in cur.fetchall() if row[0] is not None}
        finally:
            conn.close()
        apply_persisted_settings(persisted)
        return persisted
    except Exception:
        return {}


apply_persisted_settings({})
