"""
Unified AI Agent Input/Output Contracts
Defines strict Pydantic schemas and response builders shared across:
SyncWorker -> AgentSupervisor -> Agent -> ModelAdapter.
"""

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class ExtractionItemData(BaseModel):
    name: str
    original_description: Optional[str] = None
    normalized_name: Optional[str] = None
    brand: Optional[str] = None
    variant: Optional[str] = None
    category: str = "Misc"
    qty: float = 1.0
    unit: str = "pcs"
    normalized_quantity: Optional[float] = None
    normalized_unit: Optional[str] = None
    unit_price: Optional[float] = None
    original_price: Optional[float] = None
    discount: float = 0.0
    tax: Optional[float] = None
    price: float = 0.0
    item_type: str = "PRODUCT"
    pack_size: Optional[str] = None
    confidence: Optional[float] = None
    uncertain: bool = False
    extraction_source: Optional[str] = None
    match_confidence: Optional[float] = None
    match_reason: Optional[str] = None
    matching_candidates: List[Dict[str, Any]] = Field(default_factory=list)


class ExtractionDiscountData(BaseModel):
    type: str = "invoice"  # coupon, promo, bogo, loyalty, cashback, bank_offer, platform, delivery, invoice
    label: str = "Discount"
    amount: float = 0.0
    allocated_to_items: bool = False


class ExtractionPayloadData(BaseModel):
    merchant: str = "Unknown"
    merchant_address: Optional[str] = None
    receipt_number: Optional[str] = None
    invoice_date: Optional[str] = None
    invoice_time: Optional[str] = None
    gstin: Optional[str] = None
    payment_method: Optional[str] = None
    linked_account_or_card: Optional[str] = None
    bill_total: Optional[float] = None
    subtotal: Optional[float] = None
    total_discount: Optional[float] = None
    taxable_amount: Optional[float] = None
    cgst: Optional[float] = None
    sgst: Optional[float] = None
    igst: Optional[float] = None
    other_taxes: Optional[float] = None
    tax_inclusive: Optional[bool] = None
    delivery_charge: Optional[float] = None
    handling_charge: Optional[float] = None
    packaging_charge: Optional[float] = None
    platform_fee: Optional[float] = None
    other_charges: Optional[float] = None
    round_off: Optional[float] = None
    amount_paid: Optional[float] = None
    balance_due: Optional[float] = None
    category: str = "Misc"
    summary: str = ""
    is_spend: bool = True
    items: List[ExtractionItemData] = Field(default_factory=list)
    discounts: List[ExtractionDiscountData] = Field(default_factory=list)
    raw_text: Optional[str] = None
    uncertain_fields: List[str] = Field(default_factory=list)
    field_sources: Dict[str, str] = Field(default_factory=dict)
    vision_used: bool = True
    vision_reasons: List[str] = Field(default_factory=list)
    fees_total: Optional[float] = None
    tax_total: Optional[float] = None
    discount_total: Optional[float] = None


class SMSCategorisationInput(BaseModel):
    raw_sms: str = ""
    sms_amount: float = 0.0
    user_note: str = ""


class ReceiptProcessingInput(BaseModel):
    image_path: Optional[str] = None
    image_paths: Optional[List[str]] = None
    image_bytes: Optional[bytes] = None
    raw_text_hint: Optional[str] = None
    ocr_result: Optional[Dict[str, Any]] = None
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
