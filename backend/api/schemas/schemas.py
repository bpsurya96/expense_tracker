"""
Pydantic v2 DTO Schemas for API Requests & Responses
"""

from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field

class TransactionCreate(BaseModel):
    date: Optional[str] = None
    amount: float = Field(gt=0, description="Expense amount in INR")
    merchant: str = Field(min_length=1, description="Merchant or payee name")
    category: str = Field(default="Misc", description="Expense category")
    payment_mode: str = Field(default="UPI", description="Payment mode")
    description: Optional[str] = None
    note: Optional[str] = None
    bill_link: Optional[str] = None

class TransactionUpdate(BaseModel):
    merchant: Optional[str] = None
    category: Optional[str] = None
    amount: Optional[float] = None
    payment_mode: Optional[str] = None
    description: Optional[str] = None
    date: Optional[str] = None

class ApprovalRequest(BaseModel):
    category: Optional[str] = None
    merchant: Optional[str] = None
    final_amount: Optional[float] = None
    description: Optional[str] = None

class RejectRequest(BaseModel):
    reason: Optional[str] = "Not a spend / Ignored in UI"

class BudgetSetRequest(BaseModel):
    month_key: str = Field(pattern=r"^\d{4}-\d{2}$", description="Month in YYYY-MM format")
    category: str
    amount_limit: float = Field(ge=0, description="Budget limit in INR")

class SettingUpdateRequest(BaseModel):
    currency: Optional[str] = None
    ollama_model: Optional[str] = None
