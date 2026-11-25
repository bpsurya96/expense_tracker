"""
Settings API Router
Manages persistent application settings, categories, and safe integration status.
Never exposes API keys, bot tokens, secrets, or service-account credentials.
"""

import os
from datetime import datetime, timezone
from typing import Dict
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.core.config import settings
from backend.core.categories import get_transaction_categories, get_micro_categories
from backend.core.database import get_db
from backend.models.models import AppSetting, CategoryRule
from backend.api.schemas.schemas import SettingUpdateRequest, CategoryRuleRequest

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


def _build_settings_response(persisted: Dict[str, str]) -> Dict:
    currency = persisted.get("currency") or settings.DEFAULT_CURRENCY or "₹"
    ollama_model = persisted.get("ollama_model") or settings.OLLAMA_MODEL or "qwen3.5:4b"
    settings.DEFAULT_CURRENCY = currency
    settings.OLLAMA_MODEL = ollama_model

    return {
        "currency": currency,
        "supported_currencies": SUPPORTED_CURRENCIES,
        "ollama_model": ollama_model,
        "timezone": "Asia/Kolkata",
        "categories": get_transaction_categories(),
        "micro_categories": get_micro_categories(),
        "integrations": {
            "telegram": bool(settings.TELEGRAM_BOT_TOKEN and settings.TELEGRAM_CHAT_ID),
            "google_sheets": bool(settings.SHEET_ID and os.path.exists(settings.SERVICE_ACCOUNT_FILE)),
            "google_drive": bool(settings.BILLS_ROOT_FOLDER_ID and os.path.exists(settings.SERVICE_ACCOUNT_FILE)),
            "macro_droid": bool(settings.APPS_SCRIPT_URL and settings.SMS_SECRET),
            "ollama": bool(settings.OLLAMA_HOST),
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

    persisted = _load_persisted_settings(db)
    return {"ok": True, "settings": _build_settings_response(persisted)}
