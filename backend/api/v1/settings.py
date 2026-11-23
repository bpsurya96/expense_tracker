"""
Settings API Router
Manages general application settings, categories, and integration status.
"""

import os
from fastapi import APIRouter
from backend.core.config import settings
from backend.api.schemas.schemas import SettingUpdateRequest

router = APIRouter(prefix="/settings", tags=["Settings"])

STANDARD_CATEGORIES = [
    "Food", "Groceries", "Travel", "Utilities", "Shopping",
    "Health", "Entertainment", "Bills & Subscriptions",
    "Personal / Family", "Misc"
]

@router.get("")
def get_settings():
    return {
        "currency": settings.DEFAULT_CURRENCY,
        "ollama_model": settings.OLLAMA_MODEL,
        "ollama_host": settings.OLLAMA_HOST,
        "categories": STANDARD_CATEGORIES,
        "integrations": {
            "telegram": bool(settings.TELEGRAM_BOT_TOKEN and settings.TELEGRAM_CHAT_ID),
            "google_sheets": bool(settings.SHEET_ID and os.path.exists(settings.SERVICE_ACCOUNT_FILE)),
            "google_drive": bool(settings.BILLS_ROOT_FOLDER_ID and os.path.exists(settings.SERVICE_ACCOUNT_FILE)),
            "macro_droid": bool(settings.APPS_SCRIPT_URL and settings.SMS_SECRET)
        }
    }

@router.put("")
def update_settings(payload: SettingUpdateRequest):
    if payload.currency:
        settings.DEFAULT_CURRENCY = payload.currency
    if payload.ollama_model:
        settings.OLLAMA_MODEL = payload.ollama_model
    return {"ok": True, "settings": get_settings()}
