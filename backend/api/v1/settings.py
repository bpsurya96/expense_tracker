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
from backend.core.database import get_db
from backend.models.models import AppSetting
from backend.api.schemas.schemas import SettingUpdateRequest

router = APIRouter(prefix="/settings", tags=["Settings"])

STANDARD_CATEGORIES = [
    "Food", "Groceries", "Travel", "Utilities", "Shopping",
    "Health", "Entertainment", "Bills & Subscriptions",
    "Personal / Family", "Misc"
]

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
        "categories": STANDARD_CATEGORIES,
        "integrations": {
            "telegram": bool(settings.TELEGRAM_BOT_TOKEN and settings.TELEGRAM_CHAT_ID),
            "google_sheets": bool(settings.SHEET_ID and os.path.exists(settings.SERVICE_ACCOUNT_FILE)),
            "google_drive": bool(settings.BILLS_ROOT_FOLDER_ID and os.path.exists(settings.SERVICE_ACCOUNT_FILE)),
            "macro_droid": bool(settings.APPS_SCRIPT_URL and settings.SMS_SECRET),
            "ollama": bool(settings.OLLAMA_HOST),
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
