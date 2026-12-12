"""
Pydantic v2 DTO Schemas for API Requests & Responses
"""

import math
from typing import Optional
from urllib.parse import urlparse
from pydantic import BaseModel, Field, field_validator, model_validator

from backend.core.categories import clean_category_display_name


def _validate_safe_http_url(v: Optional[str]) -> Optional[str]:
    if v is None:
        return None
    cleaned = v.strip()
    if not cleaned:
        return ""
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("bill_link must be a valid http:// or https:// URL")
    return cleaned


class TransactionCreate(BaseModel):
    date: Optional[str] = None
    amount: float = Field(gt=0, description="Expense amount in INR")
    merchant: str = Field(min_length=1, description="Merchant or payee name")
    category: str = Field(default="Misc", description="Expense category")
    payment_mode: str = Field(default="UPI", description="Payment mode")
    bank_name: Optional[str] = None
    masked_account: Optional[str] = None
    description: Optional[str] = None
    note: Optional[str] = None
    bill_link: Optional[str] = None

    @field_validator("category")
    @classmethod
    def check_category(cls, v: str) -> str:
        cleaned = clean_category_display_name(v)
        if not cleaned:
            raise ValueError("category cannot be empty")
        return cleaned

    @field_validator("bill_link")
    @classmethod
    def check_bill_link(cls, v: Optional[str]) -> Optional[str]:
        return _validate_safe_http_url(v)


class TransactionUpdate(BaseModel):
    merchant: Optional[str] = None
    category: Optional[str] = None
    amount: Optional[float] = Field(default=None, gt=0)
    payment_mode: Optional[str] = None
    bank_name: Optional[str] = None
    masked_account: Optional[str] = None
    description: Optional[str] = None
    date: Optional[str] = None
    bill_link: Optional[str] = None

    @field_validator("category")
    @classmethod
    def check_category(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = clean_category_display_name(v)
        if not cleaned:
            raise ValueError("category cannot be empty")
        return cleaned

    @field_validator("bill_link")
    @classmethod
    def check_bill_link(cls, v: Optional[str]) -> Optional[str]:
        return _validate_safe_http_url(v)


class ApprovalRequest(BaseModel):
    category: Optional[str] = None
    merchant: Optional[str] = None
    final_amount: Optional[float] = None
    description: Optional[str] = None

    @field_validator("category")
    @classmethod
    def check_category(cls, v: Optional[str]) -> Optional[str]:
        if v is None or not v.strip():
            return None
        return clean_category_display_name(v)


class RejectRequest(BaseModel):
    reason: Optional[str] = "Not a spend / Ignored in UI"


class BillAdjustmentsRequest(BaseModel):
    gst: float = Field(default=0.0, ge=0.0)
    fees: float = Field(default=0.0, ge=0.0)
    discount: float = Field(default=0.0, ge=0.0)


class CategoryCreateRequest(BaseModel):
    category_name: str = Field(min_length=1, max_length=60)


class CategoryUpdateRequest(BaseModel):
    category_name: Optional[str] = Field(default=None, min_length=1, max_length=60)
    is_active: Optional[bool] = None


class BudgetSetRequest(BaseModel):
    month_key: str = Field(pattern=r"^\d{4}-\d{2}$", description="Month in YYYY-MM format")
    budget_amount: Optional[float] = Field(default=None, ge=0, description="Overall monthly budget limit")
    amount_limit: Optional[float] = Field(default=None, ge=0, description="Alias for monthly budget limit")
    notes: Optional[str] = Field(default=None, max_length=300)

    @property
    def resolved_amount(self) -> float:
        val = self.budget_amount if self.budget_amount is not None else self.amount_limit
        if val is None or not math.isfinite(float(val)) or float(val) < 0:
            raise ValueError("budget_amount must be a finite non-negative number.")
        return float(val)

    @field_validator("budget_amount", "amount_limit")
    @classmethod
    def check_finite_budget(cls, v: Optional[float]) -> Optional[float]:
        if v is not None and not math.isfinite(float(v)):
            raise ValueError("Budget amount must be finite.")
        return v

    @model_validator(mode="after")
    def ensure_amount_present(self):
        if self.budget_amount is None and self.amount_limit is None:
            raise ValueError("budget_amount is required.")
        return self


class CategoryRuleRequest(BaseModel):
    keyword_or_vpa: str = Field(min_length=1)
    default_category: str = Field(default="Misc")
    auto_ignore: bool = False
    enabled: bool = True

    @field_validator("default_category")
    @classmethod
    def check_category(cls, v: str) -> str:
        cleaned = clean_category_display_name(v)
        if not cleaned:
            raise ValueError("default_category cannot be empty")
        return cleaned


class SettingUpdateRequest(BaseModel):
    currency: Optional[str] = None
    ollama_model: Optional[str] = None
    ollama_host: Optional[str] = None
    ollama_chat_model: Optional[str] = None
    ollama_reasoning_model: Optional[str] = None
    ollama_fast_model: Optional[str] = None
    ollama_vision_model: Optional[str] = None
    ollama_embed_model: Optional[str] = None
    ollama_chat_fallback_model: Optional[str] = None
    ollama_reasoning_fallback_model: Optional[str] = None
    ollama_fast_fallback_model: Optional[str] = None
    ollama_vision_fallback_model: Optional[str] = None
    ollama_timeout_seconds: Optional[float] = Field(default=None, ge=5.0, le=600.0)
    ollama_keep_alive: Optional[str] = None
    ollama_context_window: Optional[int] = Field(default=None, ge=1024, le=131072)
    ollama_max_retries: Optional[int] = Field(default=None, ge=0, le=5)
    enable_vision: Optional[bool] = None
    enable_embeddings: Optional[bool] = None
    enable_paddleocr: Optional[bool] = None
    ocr_device: Optional[str] = None
    ocr_model_name: Optional[str] = None
    receipt_max_pages: Optional[int] = Field(default=None, ge=1, le=30)
    receipt_max_image_dimension: Optional[int] = Field(default=None, ge=512, le=4096)
    receipt_max_file_size_mb: Optional[int] = Field(default=None, ge=1, le=50)

    @field_validator("ollama_timeout_seconds")
    @classmethod
    def check_finite_timeout(cls, v: Optional[float]) -> Optional[float]:
        if v is not None and not math.isfinite(v):
            raise ValueError("ollama_timeout_seconds must be a finite number")
        return v


class OllamaTestRequest(BaseModel):
    host: Optional[str] = None


class OllamaModelTestRequest(BaseModel):
    role: str
    model: Optional[str] = None
    host: Optional[str] = None
