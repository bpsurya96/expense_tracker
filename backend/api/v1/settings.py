"""
Settings API Router
Manages persistent application settings, role-based AI models, PaddleOCR settings,
Ollama/OCR health diagnostics, and safe integration status.
Never exposes API keys, bot tokens, secrets, or service-account credentials.
"""

import os
from datetime import datetime, timezone
from typing import Dict
from urllib.parse import urlparse
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.core.config import settings
from backend.core.categories import get_transaction_categories, get_micro_categories
from backend.core.database import get_db
from backend.models.models import AppSetting, CategoryRule
from backend.api.schemas.schemas import SettingUpdateRequest, CategoryRuleRequest, OllamaTestRequest
from backend.ai.model_adapter import shared_model_adapter
from backend.ai.ollama_health import OllamaHealthService, inspect_system_resources
from backend.ocr.ocr_service import shared_ocr_service

router = APIRouter(prefix="/settings", tags=["Settings"])

STANDARD_CATEGORIES = get_transaction_categories()
STANDARD_MICRO_CATEGORIES = get_micro_categories()

SUPPORTED_CURRENCIES = [
    {"symbol": "₹", "code": "INR", "label": "Indian Rupee (INR)"},
    {"symbol": "$", "code": "USD", "label": "US Dollar (USD)"},
    {"symbol": "€", "code": "EUR", "label": "Euro (EUR)"},
    {"symbol": "£", "code": "GBP", "label": "British Pound (GBP)"},
]
VALID_CURRENCY_SYMBOLS = {c["symbol"] for c in SUPPORTED_CURRENCIES}


def _load_persisted_settings(db: Session) -> Dict[str, str]:
    rows = db.query(AppSetting).all()
    return {r.key: r.value for r in rows}


def _upsert_setting(db: Session, key: str, value: str) -> None:
    now_iso = datetime.now(timezone.utc).isoformat()
    existing = db.query(AppSetting).filter(AppSetting.key == key).first()
    if existing:
        existing.value = value
        existing.updated_at = now_iso
    else:
        db.add(AppSetting(key=key, value=value, updated_at=now_iso))
    db.commit()


def _parse_bool_str(val: str, default: bool) -> bool:
    if val is None or val == "":
        return default
    return str(val).strip().lower() in ("1", "true", "yes", "on")


def _build_settings_response(persisted: Dict[str, str]) -> Dict:
    currency = persisted.get("currency") or settings.DEFAULT_CURRENCY or "₹"
    ollama_model = persisted.get("ollama_model") or settings.OLLAMA_MODEL or "qwen3.5:4b"
    ollama_host = persisted.get("ollama_host") or settings.OLLAMA_HOST or "http://localhost:11434"
    ollama_chat_model = persisted.get("ollama_chat_model") or settings.OLLAMA_CHAT_MODEL or ollama_model
    ollama_vision_model = persisted.get("ollama_vision_model") or settings.OLLAMA_VISION_MODEL or ollama_model
    ollama_embed_model = persisted.get("ollama_embed_model") or settings.OLLAMA_EMBED_MODEL or "qwen3-embedding:0.6b"

    timeout_sec = float(persisted.get("ollama_timeout_seconds") or settings.OLLAMA_TIMEOUT_SECONDS)
    keep_alive = persisted.get("ollama_keep_alive") or settings.OLLAMA_KEEP_ALIVE
    context_window = int(persisted.get("ollama_context_window") or settings.OLLAMA_CONTEXT_WINDOW)
    max_retries = int(persisted.get("ollama_max_retries") or settings.OLLAMA_MAX_RETRIES)

    enable_vision = _parse_bool_str(persisted.get("enable_vision"), settings.ENABLE_VISION)
    enable_embeddings = _parse_bool_str(persisted.get("enable_embeddings"), settings.ENABLE_EMBEDDINGS)
    enable_paddleocr = _parse_bool_str(persisted.get("enable_paddleocr"), settings.ENABLE_PADDLEOCR)

    ocr_device = (persisted.get("ocr_device") or settings.OCR_DEVICE or "cpu").lower()
    ocr_model_name = persisted.get("ocr_model_name") or settings.OCR_MODEL_NAME or "PP-OCRv6_small"
    max_pages = int(persisted.get("receipt_max_pages") or settings.RECEIPT_MAX_PAGES)
    max_dim = int(persisted.get("receipt_max_image_dimension") or settings.RECEIPT_MAX_IMAGE_DIMENSION)
    max_mb = int(persisted.get("receipt_max_file_size_mb") or settings.RECEIPT_MAX_FILE_SIZE_MB)

    settings.DEFAULT_CURRENCY = currency
    settings.OLLAMA_MODEL = ollama_model
    settings.OLLAMA_HOST = ollama_host
    settings.OLLAMA_CHAT_MODEL = ollama_chat_model
    settings.OLLAMA_VISION_MODEL = ollama_vision_model
    settings.OLLAMA_EMBED_MODEL = ollama_embed_model
    settings.OLLAMA_TIMEOUT_SECONDS = timeout_sec
    settings.OLLAMA_KEEP_ALIVE = keep_alive
    settings.OLLAMA_CONTEXT_WINDOW = context_window
    settings.OLLAMA_MAX_RETRIES = max_retries
    settings.ENABLE_VISION = enable_vision
    settings.ENABLE_EMBEDDINGS = enable_embeddings
    settings.ENABLE_PADDLEOCR = enable_paddleocr
    settings.OCR_DEVICE = ocr_device
    settings.OCR_MODEL_NAME = ocr_model_name
    settings.RECEIPT_MAX_PAGES = max_pages
    settings.RECEIPT_MAX_IMAGE_DIMENSION = max_dim
    settings.RECEIPT_MAX_FILE_SIZE_MB = max_mb

    if "ollama_chat_model" in persisted:
        settings._CHAT_MODEL_EXPLICIT = True
    if "ollama_vision_model" in persisted:
        settings._VISION_MODEL_EXPLICIT = True

    return {
        "currency": currency,
        "supported_currencies": SUPPORTED_CURRENCIES,
        "ollama_model": ollama_model,
        "timezone": "Asia/Kolkata",
        "categories": get_transaction_categories(),
        "micro_categories": get_micro_categories(),
        "ai_config": {
            "ollama_host": ollama_host,
            "ollama_model": ollama_model,
            "ollama_chat_model": ollama_chat_model,
            "ollama_vision_model": ollama_vision_model,
            "ollama_embed_model": ollama_embed_model,
            "ollama_num_parallel": settings.OLLAMA_NUM_PARALLEL,
            "ollama_max_loaded_models": settings.OLLAMA_MAX_LOADED_MODELS,
            "ollama_timeout_seconds": timeout_sec,
            "ollama_keep_alive": keep_alive,
            "ollama_context_window": context_window,
            "ollama_max_retries": max_retries,
            "enable_vision": enable_vision,
            "enable_embeddings": enable_embeddings,
        },
        "ocr_config": {
            "enable_paddleocr": enable_paddleocr,
            "ocr_device": ocr_device,
            "ocr_model_name": ocr_model_name,
            "ocr_timeout_seconds": settings.OCR_TIMEOUT_SECONDS,
        },
        "receipt_limits": {
            "max_pages": max_pages,
            "max_image_dimension": max_dim,
            "max_file_size_mb": max_mb,
        },
        "integrations": {
            "telegram": bool(settings.TELEGRAM_BOT_TOKEN and settings.TELEGRAM_CHAT_ID),
            "google_sheets": bool(settings.SHEET_ID and os.path.exists(settings.SERVICE_ACCOUNT_FILE)),
            "google_drive": bool(settings.BILLS_ROOT_FOLDER_ID and os.path.exists(settings.SERVICE_ACCOUNT_FILE)),
            "macro_droid": bool(settings.APPS_SCRIPT_URL and settings.SMS_SECRET),
            "ollama": bool(ollama_host),
            "paddleocr": bool(enable_paddleocr),
        },
    }


@router.get("/categories")
def get_categories():
    """Returns the canonical transaction-level and receipt micro-category lists."""
    return {
        "transaction_categories": get_transaction_categories(),
        "micro_categories": get_micro_categories(),
    }


@router.get("/rules")
def list_category_rules(db: Session = Depends(get_db)):
    rules = db.query(CategoryRule).order_by(CategoryRule.keyword_or_vpa.asc()).all()
    return {
        "rules": [
            {
                "id": r.id,
                "keyword_or_vpa": r.keyword_or_vpa,
                "default_category": r.default_category,
                "auto_ignore": bool(r.auto_ignore),
                "enabled": bool(r.enabled),
            }
            for r in rules
        ]
    }


@router.post("/rules")
def upsert_category_rule_endpoint(payload: CategoryRuleRequest, db: Session = Depends(get_db)):
    now_iso = datetime.now(timezone.utc).isoformat()
    kw = payload.keyword_or_vpa.strip().lower()
    if not kw:
        raise HTTPException(status_code=400, detail="keyword_or_vpa cannot be empty")
    existing = db.query(CategoryRule).filter(CategoryRule.keyword_or_vpa == kw).first()
    if existing:
        existing.default_category = payload.default_category
        existing.auto_ignore = 1 if payload.auto_ignore else 0
        existing.enabled = 1 if payload.enabled else 0
        existing.updated_at = now_iso
        db.commit()
        db.refresh(existing)
        rule = existing
    else:
        rule = CategoryRule(
            keyword_or_vpa=kw,
            default_category=payload.default_category,
            auto_ignore=1 if payload.auto_ignore else 0,
            enabled=1 if payload.enabled else 0,
            created_at=now_iso,
            updated_at=now_iso,
        )
        db.add(rule)
        db.commit()
        db.refresh(rule)
    return {
        "ok": True,
        "rule": {
            "id": rule.id,
            "keyword_or_vpa": rule.keyword_or_vpa,
            "default_category": rule.default_category,
            "auto_ignore": bool(rule.auto_ignore),
            "enabled": bool(rule.enabled),
        },
    }


@router.get("/system-status")
def get_system_status(db: Session = Depends(get_db)):
    """Returns live Ollama connectivity & model availability, PaddleOCR health, and honest RAM/GPU status."""
    persisted = _load_persisted_settings(db)
    _build_settings_response(persisted)

    ollama_health = OllamaHealthService(shared_model_adapter).check_health()
    ocr_health = shared_ocr_service.check_health()
    resources = inspect_system_resources()
    resources["queue"] = shared_model_adapter.get_queue_status()

    return {
        "ollama": ollama_health,
        "ocr": ocr_health,
        "resources": resources,
    }


@router.post("/ollama/test")
def test_ollama_connection(payload: OllamaTestRequest = OllamaTestRequest(), db: Session = Depends(get_db)):
    persisted = _load_persisted_settings(db)
    _build_settings_response(persisted)
    target_host = (payload.host or settings.OLLAMA_HOST).strip()
    parsed = urlparse(target_host)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise HTTPException(status_code=400, detail="Ollama host must be a valid http:// or https:// URL.")
    return OllamaHealthService(shared_model_adapter).check_health(host=target_host, timeout_seconds=5.0)


@router.post("/ocr/test")
def test_paddleocr_environment(db: Session = Depends(get_db)):
    persisted = _load_persisted_settings(db)
    _build_settings_response(persisted)
    return shared_ocr_service.check_health()


@router.get("")
def get_settings(db: Session = Depends(get_db)):
    persisted = _load_persisted_settings(db)
    return _build_settings_response(persisted)


@router.put("")
def update_settings(payload: SettingUpdateRequest, db: Session = Depends(get_db)):
    if payload.currency is not None:
        if payload.currency not in VALID_CURRENCY_SYMBOLS:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported currency '{payload.currency}'. Supported: {sorted(VALID_CURRENCY_SYMBOLS)}"
            )
        _upsert_setting(db, "currency", payload.currency)

    if payload.ollama_model is not None:
        cleaned_model = payload.ollama_model.strip()
        if not cleaned_model or len(cleaned_model) > 80:
            raise HTTPException(status_code=400, detail="Invalid Ollama model name.")
        _upsert_setting(db, "ollama_model", cleaned_model)

    if payload.ollama_host is not None:
        cleaned_host = payload.ollama_host.strip().rstrip("/")
        parsed = urlparse(cleaned_host)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise HTTPException(status_code=400, detail="Ollama host must be a valid http:// or https:// URL.")
        _upsert_setting(db, "ollama_host", cleaned_host)

    for field_name in ("ollama_chat_model", "ollama_vision_model", "ollama_embed_model", "ocr_model_name", "ollama_keep_alive"):
        val = getattr(payload, field_name)
        if val is not None:
            cleaned = val.strip()
            if not cleaned or len(cleaned) > 100:
                raise HTTPException(status_code=400, detail=f"Invalid value for {field_name}.")
            _upsert_setting(db, field_name, cleaned)

    if payload.ocr_device is not None:
        dev = payload.ocr_device.strip().lower()
        if dev not in ("cpu", "gpu"):
            raise HTTPException(status_code=400, detail="ocr_device must be 'cpu' or 'gpu'.")
        _upsert_setting(db, "ocr_device", dev)

    for int_or_float_field in (
        "ollama_timeout_seconds",
        "ollama_context_window",
        "ollama_max_retries",
        "receipt_max_pages",
        "receipt_max_image_dimension",
        "receipt_max_file_size_mb",
    ):
        val = getattr(payload, int_or_float_field)
        if val is not None:
            _upsert_setting(db, int_or_float_field, str(val))

    for bool_field in ("enable_vision", "enable_embeddings", "enable_paddleocr"):
        val = getattr(payload, bool_field)
        if val is not None:
            _upsert_setting(db, bool_field, "true" if val else "false")

    persisted = _load_persisted_settings(db)
    return {"ok": True, "settings": _build_settings_response(persisted)}
