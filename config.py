"""
Expense Tracker — Configuration
Loads credentials and runtime settings securely from environment variables or .env file.
"""

import os
from pathlib import Path
from typing import List, Mapping, Optional, Tuple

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


def _extract_sqlite_path_from_url(database_url: str) -> Optional[str]:
    """Extract filesystem path from a SQLAlchemy sqlite:/// URL."""
    if not database_url.startswith("sqlite:///"):
        return None
    raw_path = database_url[len("sqlite:///"):]
    if not raw_path or raw_path == ":memory:":
        return raw_path or None
    return raw_path


def resolve_database_config(
    repo_root: Path = REPO_ROOT,
    environ: Optional[Mapping[str, str]] = None,
) -> Tuple[str, str]:
    """
    Resolve a single authoritative (DB_PATH, DATABASE_URL) pair across both
    the legacy worker and modern FastAPI backend.

    Precedence:
    1. Explicit DATABASE_URL (derives DB_PATH when it is a sqlite:/// URL and
       EXPENSE_DB_PATH is not explicitly set).
    2. Explicit EXPENSE_DB_PATH (builds matching sqlite:/// DATABASE_URL).
    3. Default <repo_root>/data/expense_tracker.db.
    """
    env = os.environ if environ is None else environ
    default_db_path = str(repo_root / "data" / "expense_tracker.db")
    explicit_db_path = (env.get("EXPENSE_DB_PATH") or "").strip()
    explicit_db_url = (env.get("DATABASE_URL") or "").strip()

    if explicit_db_url:
        extracted = _extract_sqlite_path_from_url(explicit_db_url)
        db_path = explicit_db_path or extracted or default_db_path
        return db_path, explicit_db_url

    db_path = explicit_db_path or default_db_path
    if db_path == ":memory:":
        return db_path, "sqlite:///:memory:"

    resolved_posix = Path(db_path).resolve().as_posix()
    database_url = f"sqlite:///{resolved_posix}"
    return db_path, database_url


# === Database ===
DB_PATH, DATABASE_URL = resolve_database_config(REPO_ROOT)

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

# === Ollama & Local AI ===
DEFAULT_OLLAMA_CHAT_MODEL = "qwen2.5:7b"
DEFAULT_OLLAMA_REASONING_MODEL = "deepseek-r1:8b"
DEFAULT_OLLAMA_FAST_MODEL = "qwen3.5:4b"
DEFAULT_OLLAMA_VISION_MODEL = "qwen2.5vl:7b"
DEFAULT_OLLAMA_EMBED_MODEL = "qwen3-embedding:0.6b"

OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434").strip() or "http://localhost:11434"
# Legacy single-model env var preserved strictly as backwards-compatible fallback
OLLAMA_MODEL_EXPLICIT = bool((os.getenv("OLLAMA_MODEL") or "").strip())
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", DEFAULT_OLLAMA_FAST_MODEL).strip() or DEFAULT_OLLAMA_FAST_MODEL

OLLAMA_CHAT_MODEL = (os.getenv("OLLAMA_CHAT_MODEL") or "").strip() or DEFAULT_OLLAMA_CHAT_MODEL
OLLAMA_REASONING_MODEL = (os.getenv("OLLAMA_REASONING_MODEL") or "").strip() or DEFAULT_OLLAMA_REASONING_MODEL
OLLAMA_FAST_MODEL = (os.getenv("OLLAMA_FAST_MODEL") or "").strip() or DEFAULT_OLLAMA_FAST_MODEL
OLLAMA_VISION_MODEL = (os.getenv("OLLAMA_VISION_MODEL") or "").strip() or DEFAULT_OLLAMA_VISION_MODEL
OLLAMA_EMBED_MODEL = (os.getenv("OLLAMA_EMBED_MODEL") or "").strip() or DEFAULT_OLLAMA_EMBED_MODEL

# Optional explicitly configured per-role fallbacks (never silently cross-routed)
OLLAMA_CHAT_FALLBACK_MODEL = (os.getenv("OLLAMA_CHAT_FALLBACK_MODEL") or "").strip()
OLLAMA_REASONING_FALLBACK_MODEL = (os.getenv("OLLAMA_REASONING_FALLBACK_MODEL") or "").strip()
OLLAMA_FAST_FALLBACK_MODEL = (os.getenv("OLLAMA_FAST_FALLBACK_MODEL") or "").strip()
OLLAMA_VISION_FALLBACK_MODEL = (os.getenv("OLLAMA_VISION_FALLBACK_MODEL") or "").strip()

OLLAMA_NUM_PARALLEL = max(1, int(os.getenv("OLLAMA_NUM_PARALLEL", "1")))
OLLAMA_MAX_LOADED_MODELS = max(1, int(os.getenv("OLLAMA_MAX_LOADED_MODELS", "1")))
_RAW_OLLAMA_TIMEOUT = (
    os.getenv("OLLAMA_REQUEST_TIMEOUT")
    or os.getenv("OLLAMA_TIMEOUT_SECONDS")
    or "180"
).strip() or "180"
OLLAMA_REQUEST_TIMEOUT = float(_RAW_OLLAMA_TIMEOUT)
OLLAMA_TIMEOUT_SECONDS = OLLAMA_REQUEST_TIMEOUT
OLLAMA_KEEP_ALIVE = os.getenv("OLLAMA_KEEP_ALIVE", "5m").strip() or "5m"
OLLAMA_CONTEXT_WINDOW = int(os.getenv("OLLAMA_CONTEXT_WINDOW", "8192"))
OLLAMA_MAX_RETRIES = max(0, int(os.getenv("OLLAMA_MAX_RETRIES", "2")))


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


ENABLE_VISION = _env_bool("ENABLE_VISION", True)
ENABLE_EMBEDDINGS = _env_bool("ENABLE_EMBEDDINGS", True)
ENABLE_PADDLEOCR = _env_bool("ENABLE_PADDLEOCR", True)

# === PaddleOCR (Separate WSL2 Virtualenv) ===
OCR_DEVICE = (os.getenv("OCR_DEVICE", "cpu").strip().lower() or "cpu")
if OCR_DEVICE not in ("cpu", "gpu"):
    OCR_DEVICE = "cpu"
OCR_MODEL_NAME = (os.getenv("OCR_MODEL_NAME", "PP-OCRv6_small").strip() or "PP-OCRv6_small")
OCR_PYTHON_PATH = (os.getenv("OCR_PYTHON_PATH") or str(REPO_ROOT / ".venv-ocr" / "bin" / "python")).strip()
OCR_TIMEOUT_SECONDS = float(os.getenv("OCR_TIMEOUT_SECONDS", "60"))

# === Receipt Processing Limits ===
RECEIPT_MAX_PAGES = int(os.getenv("RECEIPT_MAX_PAGES", "6"))
RECEIPT_MAX_IMAGE_DIMENSION = int(os.getenv("RECEIPT_MAX_IMAGE_DIMENSION", "1280"))
RECEIPT_MAX_FILE_SIZE_MB = int(os.getenv("RECEIPT_MAX_FILE_SIZE_MB", "15"))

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

