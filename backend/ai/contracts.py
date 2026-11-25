"""
Unified AI Agent Input/Output Contracts
Defines strict Pydantic schemas and response builders shared across:
SyncWorker -> AgentSupervisor -> Agent -> ModelAdapter.
"""

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class ExtractionItemData(BaseModel):
    name: str
    category: str = "Misc"
    qty: float = 1.0
    unit: str = "pcs"
    price: float = 0.0


class ExtractionPayloadData(BaseModel):
    merchant: str = "Unknown"
    bill_total: Optional[float] = None
    category: str = "Misc"
    summary: str = ""
    is_spend: bool = True
    items: List[ExtractionItemData] = Field(default_factory=list)


class SMSCategorisationInput(BaseModel):
    raw_sms: str = ""
    sms_amount: float = 0.0
    user_note: str = ""


class ReceiptProcessingInput(BaseModel):
    image_path: Optional[str] = None
    image_bytes: Optional[bytes] = None
    user_note: str = ""
    sms_amount: float = 0.0
    filename: str = "receipt.jpg"


class AgentResponse(BaseModel):
    ok: bool
    data: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    model_used: str = "unknown"
    confidence: float = 0.0


def build_agent_response(
    ok: bool,
    data: Optional[Dict[str, Any]] = None,
    error: Optional[str] = None,
    model_used: str = "unknown",
    confidence: float = 0.0,
    **extra: Any,
) -> Dict[str, Any]:
    """Build a standardized agent response dictionary preserving extra top-level keys when needed."""
    payload: Dict[str, Any] = {
        "ok": bool(ok),
        "data": data,
        "error": error,
        "model_used": model_used,
        "confidence": float(confidence),
    }
    payload.update(extra)
    return payload
