"""
Settings API Router
Manages persistent application settings, 5-role AI model configuration, PaddleOCR settings,
Ollama/OCR health diagnostics, model usage observability, and safe integration status.
Never exposes API keys, bot tokens, secrets, or service-account credentials.
"""

import os
import re
from datetime import datetime, timezone
from typing import Dict
from urllib.parse import urlparse
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.core.config import settings, apply_persisted_settings
from backend.core.categories import get_transaction_categories, get_micro_categories
from backend.core.database import get_db
from backend.models.models import AppSetting, CategoryRule
from backend.api.schemas.schemas import (
    SettingUpdateRequest,
    CategoryRuleRequest,
    OllamaTestRequest,
    OllamaModelTestRequest,
)
from backend.ai.model_adapter import shared_model_adapter
from backend.ai.model_registry import ModelRole, normalize_role
from backend.ai.ollama_health import OllamaHealthService, inspect_system_resources
from backend.ai.usage_logger import shared_usage_tracker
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
_MODEL_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,99}$")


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


def _validate_model_name(val: str, field_name: str) -> str:
    cleaned = val.strip()
    if not cleaned or len(cleaned) > 100 or not _MODEL_NAME_RE.match(cleaned):
        raise HTTPException(status_code=400, detail=f"Invalid model name for {field_name}: '{val}'.")
    return cleaned


def _build_settings_response(persisted: Dict[str, str]) -> Dict:
    apply_persisted_settings(persisted)
    role_summaries = shared_model_adapter.registry.get_all_role_summaries()

    currency = settings.DEFAULT_CURRENCY or "₹"
    ollama_model = settings.OLLAMA_MODEL
    ollama_host = settings.OLLAMA_HOST or "http://localhost:11434"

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
            "ollama_chat_model": settings.OLLAMA_CHAT_MODEL,
            "ollama_reasoning_model": settings.OLLAMA_REASONING_MODEL,
            "ollama_fast_model": settings.OLLAMA_FAST_MODEL,
            "ollama_vision_model": settings.OLLAMA_VISION_MODEL,
            "ollama_embed_model": settings.OLLAMA_EMBED_MODEL,
            "ollama_chat_fallback_model": settings.OLLAMA_CHAT_FALLBACK_MODEL,
            "ollama_reasoning_fallback_model": settings.OLLAMA_REASONING_FALLBACK_MODEL,
            "ollama_fast_fallback_model": settings.OLLAMA_FAST_FALLBACK_MODEL,
            "ollama_vision_fallback_model": settings.OLLAMA_VISION_FALLBACK_MODEL,
            "ollama_num_parallel": settings.OLLAMA_NUM_PARALLEL,
            "ollama_max_loaded_models": settings.OLLAMA_MAX_LOADED_MODELS,
            "ollama_timeout_seconds": settings.OLLAMA_TIMEOUT_SECONDS,
            "ollama_keep_alive": settings.OLLAMA_KEEP_ALIVE,
            "ollama_context_window": settings.OLLAMA_CONTEXT_WINDOW,
            "ollama_max_retries": settings.OLLAMA_MAX_RETRIES,
            "enable_vision": settings.ENABLE_VISION,
            "enable_embeddings": settings.ENABLE_EMBEDDINGS,
            "role_resolutions": role_summaries,
            "restart_required_settings": [
                "OLLAMA_NUM_PARALLEL (Ollama server)",
                "OLLAMA_MAX_LOADED_MODELS (Ollama server)",
            ],
        },
        "ocr_config": {
            "enable_paddleocr": settings.ENABLE_PADDLEOCR,
            "ocr_device": settings.OCR_DEVICE,
            "ocr_model_name": settings.OCR_MODEL_NAME,
            "ocr_timeout_seconds": settings.OCR_TIMEOUT_SECONDS,
        },
        "receipt_limits": {
            "max_pages": settings.RECEIPT_MAX_PAGES,
            "max_image_dimension": settings.RECEIPT_MAX_IMAGE_DIMENSION,
            "max_file_size_mb": settings.RECEIPT_MAX_FILE_SIZE_MB,
        },
        "integrations": {
            "telegram": bool(settings.TELEGRAM_BOT_TOKEN and settings.TELEGRAM_CHAT_ID),
            "google_sheets": bool(settings.SHEET_ID and os.path.exists(settings.SERVICE_ACCOUNT_FILE)),
            "google_drive": bool(settings.BILLS_ROOT_FOLDER_ID and os.path.exists(settings.SERVICE_ACCOUNT_FILE)),
            "macro_droid": bool(settings.APPS_SCRIPT_URL and settings.SMS_SECRET),
            "ollama": bool(ollama_host),
            "paddleocr": bool(settings.ENABLE_PADDLEOCR),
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
    """Returns live Ollama connectivity & 5-role model availability, PaddleOCR health, resources, and AI observability."""
    persisted = _load_persisted_settings(db)
    _build_settings_response(persisted)

    ollama_health = OllamaHealthService(shared_model_adapter).check_health()
    ocr_health = shared_ocr_service.check_health()
    resources = inspect_system_resources()
    resources["queue"] = shared_model_adapter.get_queue_status()
    observability = shared_usage_tracker.get_summary()

    return {
        "ollama": ollama_health,
        "ocr": ocr_health,
        "resources": resources,
        "observability": observability,
    }


@router.get("/ai-observability")
def get_ai_observability(db: Session = Depends(get_db)):
    """Returns central AI model usage metrics without exposing raw prompts or financial records."""
    persisted = _load_persisted_settings(db)
    _build_settings_response(persisted)
    summary = shared_usage_tracker.get_summary()
    summary["queue"] = shared_model_adapter.get_queue_status()
    summary["roles"] = shared_model_adapter.registry.get_all_role_summaries()
    return summary


@router.post("/ollama/test")
def test_ollama_connection(payload: OllamaTestRequest = OllamaTestRequest(), db: Session = Depends(get_db)):
    persisted = _load_persisted_settings(db)
    _build_settings_response(persisted)
    target_host = (payload.host or settings.OLLAMA_HOST).strip()
    parsed = urlparse(target_host)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise HTTPException(status_code=400, detail="Ollama host must be a valid http:// or https:// URL.")
    return OllamaHealthService(shared_model_adapter).check_health(host=target_host, timeout_seconds=5.0)


@router.post("/ollama/test-model")
def test_ollama_role_model(payload: OllamaModelTestRequest, db: Session = Depends(get_db)):
    persisted = _load_persisted_settings(db)
    _build_settings_response(persisted)
    target_host = (payload.host or settings.OLLAMA_HOST).strip()
    parsed = urlparse(target_host)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise HTTPException(status_code=400, detail="Ollama host must be a valid http:// or https:// URL.")
    if payload.model is not None and payload.model.strip():
        _validate_model_name(payload.model, f"test:{payload.role}")
    return OllamaHealthService(shared_model_adapter).test_role_model(
        role=payload.role,
        model=payload.model.strip() if payload.model else None,
        host=target_host,
    )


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
        cleaned_model = _validate_model_name(payload.ollama_model, "ollama_model")
        _upsert_setting(db, "ollama_model", cleaned_model)

    if payload.ollama_host is not None:
        cleaned_host = payload.ollama_host.strip().rstrip("/")
        parsed = urlparse(cleaned_host)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise HTTPException(status_code=400, detail="Ollama host must be a valid http:// or https:// URL.")
        _upsert_setting(db, "ollama_host", cleaned_host)

    for field_name in (
        "ollama_chat_model",
        "ollama_reasoning_model",
        "ollama_fast_model",
        "ollama_vision_model",
        "ollama_embed_model",
    ):
        val = getattr(payload, field_name)
        if val is not None:
            cleaned = _validate_model_name(val, field_name)
            _upsert_setting(db, field_name, cleaned)

    fallback_role_map = {
        "ollama_chat_fallback_model": ModelRole.MAIN_CHAT,
        "ollama_reasoning_fallback_model": ModelRole.REASONING,
        "ollama_fast_fallback_model": ModelRole.FAST_CLASSIFIER,
        "ollama_vision_fallback_model": ModelRole.VISION,
    }
    for fb_field, role_enum in fallback_role_map.items():
        val = getattr(payload, fb_field)
        if val is not None:
            cleaned = val.strip()
            if cleaned:
                cleaned = _validate_model_name(cleaned, fb_field)
                ok_fb, err_fb = shared_model_adapter.registry.validate_fallback_candidate(role_enum, cleaned)
                if not ok_fb:
                    raise HTTPException(status_code=400, detail=err_fb)
            _upsert_setting(db, fb_field, cleaned)

    for field_name in ("ocr_model_name", "ollama_keep_alive"):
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

    shared_model_adapter.invalidate_model_cache()
    persisted = _load_persisted_settings(db)
    return {"ok": True, "settings": _build_settings_response(persisted)}
