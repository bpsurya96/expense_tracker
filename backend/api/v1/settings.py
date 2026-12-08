"""
Settings API Router
Manages persistent application settings, 5-role AI model configuration, PaddleOCR settings,
Ollama/OCR health diagnostics, model usage observability, and safe integration status.
Never exposes API keys, bot tokens, secrets, or service-account credentials.
"""

import math
import os
import re
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlparse
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.core.config import settings, apply_persisted_settings
from backend.core.categories import get_active_categories, resolve_category_record
from backend.core.database import get_db
from backend.models.models import AppSetting, CategoryRule
from backend.api.schemas.schemas import (
    SettingUpdateRequest,
    CategoryRuleRequest,
    OllamaTestRequest,
    OllamaModelTestRequest,
)
from backend.ai.model_adapter import ModelAdapter, shared_model_adapter
from backend.ai.model_registry import (
    InvalidModelRoleError,
    ModelRole,
    model_matches_installed,
    normalize_role,
)
from backend.ai.ollama_health import OllamaHealthService, inspect_system_resources
from backend.ai.usage_logger import shared_usage_tracker
from backend.ocr.ocr_service import shared_ocr_service

from backend.services.category_service import CategoryService

router = APIRouter(prefix="/settings", tags=["Settings"])

STANDARD_CATEGORIES = get_active_categories()

SUPPORTED_CURRENCIES = [
    {"symbol": "₹", "code": "INR", "label": "Indian Rupee (INR)"},
    {"symbol": "$", "code": "USD", "label": "US Dollar (USD)"},
    {"symbol": "€", "code": "EUR", "label": "Euro (EUR)"},
    {"symbol": "£", "code": "GBP", "label": "British Pound (GBP)"},
]
VALID_CURRENCY_SYMBOLS = {c["symbol"] for c in SUPPORTED_CURRENCIES}
_MODEL_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,99}$")
_KEEP_ALIVE_RE = re.compile(r"^(?:-1|\d+(?:\.\d+)?(?:ns|us|µs|ms|s|m|h)?)$")


def _load_persisted_settings(db: Session) -> Dict[str, str]:
    rows = db.query(AppSetting).all()
    return {r.key: r.value for r in rows}


def _upsert_setting(
    db: Session,
    key: str,
    value: str,
    *,
    now_iso: Optional[str] = None,
    commit: bool = False,
) -> None:
    ts = now_iso or datetime.now(timezone.utc).isoformat()
    existing = db.query(AppSetting).filter(AppSetting.key == key).first()
    if existing:
        existing.value = value
        existing.updated_at = ts
    else:
        db.add(AppSetting(key=key, value=value, updated_at=ts))
    if commit:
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
        "categories": get_active_categories(),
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
def get_categories(db: Session = Depends(get_db)):
    """Returns authoritative user-managed categories."""
    return CategoryService(db).list_categories(include_inactive=True)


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
    try:
        validated_cat = validate_category_strict(payload.default_category, db_or_conn=db)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    crec = resolve_category_record(validated_cat, db_or_conn=db)
    cat_id = crec["category_id"] if crec else "cat_misc"
    existing = db.query(CategoryRule).filter(CategoryRule.keyword_or_vpa == kw).first()
    if existing:
        existing.default_category = validated_cat
        existing.category_id = cat_id
        existing.auto_ignore = 1 if payload.auto_ignore else 0
        existing.enabled = 1 if payload.enabled else 0
        existing.updated_at = now_iso
        db.commit()
        db.refresh(existing)
        rule = existing
    else:
        rule = CategoryRule(
            keyword_or_vpa=kw,
            default_category=validated_cat,
            category_id=cat_id,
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
    try:
        canon_role = normalize_role(payload.role)
    except InvalidModelRoleError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    persisted = _load_persisted_settings(db)
    _build_settings_response(persisted)
    target_host = (payload.host or settings.OLLAMA_HOST).strip()
    parsed = urlparse(target_host)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise HTTPException(status_code=400, detail="Ollama host must be a valid http:// or https:// URL.")
    if payload.model is not None and payload.model.strip():
        _validate_model_name(payload.model, f"test:{canon_role.value}")
    return OllamaHealthService(shared_model_adapter).test_role_model(
        role=canon_role.value,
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
    """
    Validate all submitted fields upfront (including model syntax, fallback safety,
    and live Ollama capability compatibility when reachable), then persist all changes
    atomically in a single SQLite transaction before refreshing runtime settings.
    """
    pending_updates: Dict[str, str] = {}
    role_model_checks: List[Tuple[ModelRole, str, str]] = []

    if payload.currency is not None:
        if payload.currency not in VALID_CURRENCY_SYMBOLS:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported currency '{payload.currency}'. Supported: {sorted(VALID_CURRENCY_SYMBOLS)}",
            )
        pending_updates["currency"] = payload.currency

    if payload.ollama_model is not None:
        cleaned_legacy = _validate_model_name(payload.ollama_model, "ollama_model")
        pending_updates["ollama_model"] = cleaned_legacy
        role_model_checks.append((ModelRole.MAIN_CHAT, cleaned_legacy, "legacy ollama_model"))

    effective_host = (settings.OLLAMA_HOST or "http://localhost:11434").strip().rstrip("/")
    if payload.ollama_host is not None:
        cleaned_host = payload.ollama_host.strip().rstrip("/")
        parsed = urlparse(cleaned_host)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise HTTPException(status_code=400, detail="Ollama host must be a valid http:// or https:// URL.")
        pending_updates["ollama_host"] = cleaned_host
        effective_host = cleaned_host

    primary_role_map = {
        "ollama_chat_model": ModelRole.MAIN_CHAT,
        "ollama_reasoning_model": ModelRole.REASONING,
        "ollama_fast_model": ModelRole.FAST_CLASSIFIER,
        "ollama_vision_model": ModelRole.VISION,
        "ollama_embed_model": ModelRole.EMBEDDING,
    }
    for field_name, role_enum in primary_role_map.items():
        val = getattr(payload, field_name)
        if val is not None:
            cleaned = _validate_model_name(val, field_name)
            pending_updates[field_name] = cleaned
            role_model_checks.append((role_enum, cleaned, field_name))

    effective_fast_model = pending_updates.get("ollama_fast_model") or settings.OLLAMA_FAST_MODEL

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
                ok_fb, err_fb = shared_model_adapter.registry.validate_fallback_candidate(
                    role_enum,
                    cleaned,
                    fast_model_override=effective_fast_model,
                )
                if not ok_fb:
                    raise HTTPException(status_code=400, detail=err_fb)
                role_model_checks.append((role_enum, cleaned, fb_field))
            pending_updates[fb_field] = cleaned

    if payload.ocr_model_name is not None:
        cleaned_ocr = payload.ocr_model_name.strip()
        if not cleaned_ocr or len(cleaned_ocr) > 100:
            raise HTTPException(status_code=400, detail="Invalid value for ocr_model_name.")
        pending_updates["ocr_model_name"] = cleaned_ocr

    if payload.ollama_keep_alive is not None:
        cleaned_ka = payload.ollama_keep_alive.strip()
        if not cleaned_ka or len(cleaned_ka) > 100 or not _KEEP_ALIVE_RE.match(cleaned_ka):
            raise HTTPException(
                status_code=400,
                detail="Invalid value for ollama_keep_alive (expected e.g. '5m', '30s', '1h', '0', or '-1').",
            )
        pending_updates["ollama_keep_alive"] = cleaned_ka

    if payload.ocr_device is not None:
        dev = payload.ocr_device.strip().lower()
        if dev not in ("cpu", "gpu"):
            raise HTTPException(status_code=400, detail="ocr_device must be 'cpu' or 'gpu'.")
        pending_updates["ocr_device"] = dev

    numeric_bounds = {
        "ollama_timeout_seconds": (5.0, 600.0, float),
        "ollama_context_window": (1024, 131072, int),
        "ollama_max_retries": (0, 5, int),
        "receipt_max_pages": (1, 30, int),
        "receipt_max_image_dimension": (512, 4096, int),
        "receipt_max_file_size_mb": (1, 50, int),
    }
    for num_field, (low_b, high_b, num_cls) in numeric_bounds.items():
        val = getattr(payload, num_field)
        if val is not None:
            if isinstance(val, bool) or not math.isfinite(float(val)):
                raise HTTPException(status_code=400, detail=f"Invalid numeric value for {num_field}.")
            casted = num_cls(val)
            if casted < low_b or casted > high_b:
                raise HTTPException(
                    status_code=400,
                    detail=f"{num_field} must be between {low_b} and {high_b}.",
                )
            pending_updates[num_field] = str(casted)

    for bool_field in ("enable_vision", "enable_embeddings", "enable_paddleocr"):
        val = getattr(payload, bool_field)
        if val is not None:
            if not isinstance(val, bool):
                raise HTTPException(status_code=400, detail=f"{bool_field} must be a boolean.")
            pending_updates[bool_field] = "true" if val else "false"

    # Capability validation against Ollama metadata when Ollama is reachable (never crashes when offline)
    if role_model_checks:
        check_adapter = (
            shared_model_adapter
            if effective_host == shared_model_adapter.host.rstrip("/")
            else ModelAdapter(host=effective_host, timeout_seconds=3.0)
        )
        try:
            installed_models = check_adapter.list_installed_models(use_cache=False)
        except Exception:
            installed_models = None

        if installed_models is not None:
            for role_enum, candidate_model, label_name in role_model_checks:
                if model_matches_installed(candidate_model, installed_models):
                    cap_res = check_adapter.validate_model_capability(
                        role_enum,
                        candidate_model,
                        use_cache=False,
                    )
                    if cap_res.get("compatible") is False:
                        raise HTTPException(
                            status_code=400,
                            detail=f"Incompatible model for {label_name} ({role_enum.value}): {cap_res.get('reason')}",
                        )

    # Persist all validated settings atomically in one transaction
    if pending_updates:
        now_iso = datetime.now(timezone.utc).isoformat()
        try:
            for key, val in pending_updates.items():
                _upsert_setting(db, key, val, now_iso=now_iso, commit=False)
            db.commit()
        except Exception as exc:
            db.rollback()
            raise HTTPException(
                status_code=500,
                detail="Failed to save settings; transaction was rolled back.",
            ) from exc

    persisted = _load_persisted_settings(db)
    response_settings = _build_settings_response(persisted)
    shared_model_adapter.invalidate_model_cache()
    return {"ok": True, "settings": response_settings}
