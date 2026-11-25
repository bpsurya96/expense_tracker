"""
Agent 2: Receipt Processing Agent
Vision-capable agent that extracts merchant, grand total, and individual line items from bill photos.
"""

import os
import tempfile
from pathlib import Path
from typing import Dict, Any, Optional, List
from pydantic import BaseModel, Field

from backend.ai.base_agent import BaseAgent, AgentMetadata, AgentRegistry
from backend.ai.contracts import (
    ExtractionItemData,
    ExtractionPayloadData,
    ReceiptProcessingInput,
    build_agent_response,
)
from analytics.merchant_normalizer import clean_merchant_name


class ParsedItem(BaseModel):
    name: str = Field(description="Item name, e.g. Amul Milk 500ml")
    category: str = Field(default="Misc", description="Micro category: Dairy, Fruits & Veg, Snacks, Pantry, Bakery, Fees, Dining, Personal Care, Misc")
    qty: float = Field(default=1.0)
    unit: str = Field(default="pcs")
    price: float = Field(description="Line total in INR")


class ReceiptSchema(BaseModel):
    merchant: str = Field(description="Merchant name printed on bill")
    bill_total: Optional[float] = Field(default=None, description="Grand total printed on receipt, or null if unreadable")
    category: str = Field(default="Misc", description="One of: Food, Groceries, Travel, Utilities, Shopping, Health, Entertainment, Bills & Subscriptions, Personal / Family, Misc")
    items: List[ParsedItem] = Field(default_factory=list)
    is_spend: bool = Field(default=True)
    summary: str = Field(default="", description="Brief 1-line summary")
    confidence: float = Field(default=0.9, ge=0.0, le=1.0)


@AgentRegistry.register("agent_receipt_vision")
class ReceiptProcessingAgent(BaseAgent):
    metadata = AgentMetadata(
        agent_id="agent_receipt_vision",
        name="Receipt Processing Agent",
        description="Reads receipt photos and PDFs, extracts printed grand total, and parses individual line items.",
        model_role="vision",
        timeout_seconds=30
    )

    def execute(self, payload: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        req = ReceiptProcessingInput(
            image_path=payload.get("image_path"),
            image_bytes=payload.get("image_bytes"),
            user_note=str(payload.get("user_note") or ""),
            sms_amount=float(payload.get("sms_amount") if payload.get("sms_amount") is not None else (payload.get("amount") or 0.0)),
            filename=str(payload.get("filename") or "receipt.jpg"),
        )

        if not self.model_adapter:
            return build_agent_response(
                ok=False,
                data=None,
                error="Model adapter is not configured.",
                model_used="none",
                confidence=0.0,
            )

        temp_created_path: Optional[str] = None
        target_image_path: Optional[str] = None

        try:
            if req.image_path and Path(req.image_path).is_file():
                target_image_path = req.image_path
            elif req.image_bytes:
                suffix = Path(req.filename).suffix or ".jpg"
                tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
                tmp.write(req.image_bytes)
                tmp.close()
                temp_created_path = tmp.name
                target_image_path = temp_created_path
            else:
                return build_agent_response(
                    ok=False,
                    data=None,
                    error="No readable receipt image path or image bytes provided.",
                    model_used="none",
                    confidence=0.0,
                )

            prompt = (
                "Read this receipt photo carefully.\n"
                "Extract: merchant name, printed grand total, expense category, "
                "and ALL line items with quantity, unit, and item price in INR.\n"
                f"Context note: {req.user_note or 'None'}\n"
                "If the receipt is blurry or unreadable, return bill_total as null and empty items.\n"
                "Output strictly valid JSON matching schema."
            )

            res = self.model_adapter.chat_structured(
                messages=[{"role": "user", "content": prompt}],
                schema=ReceiptSchema,
                images=[target_image_path],
                temperature=0.0
            )
            if not res.get("ok") or res.get("structured") is None:
                return build_agent_response(
                    ok=False,
                    data=None,
                    error=res.get("error") or "Receipt vision extraction failed.",
                    model_used=res.get("model") or "vision",
                    confidence=0.0,
                )

            structured: ReceiptSchema = res["structured"]
            merchant_raw = (structured.merchant or "").strip()
            merchant_clean = clean_merchant_name(merchant_raw) or merchant_raw

            # Detect unreadable receipt responses rather than pretending extraction succeeded
            unreadable_markers = {"unknown", "unreadable", "n/a", "none", ""}
            if merchant_clean.lower() in unreadable_markers and structured.bill_total is None and not structured.items:
                return build_agent_response(
                    ok=False,
                    data=None,
                    error="Receipt image could not be read reliably.",
                    model_used=res.get("model") or "vision",
                    confidence=0.0,
                )

            items_payload = [
                ExtractionItemData(
                    name=itm.name,
                    category=itm.category or "Misc",
                    qty=float(itm.qty or 1.0),
                    unit=itm.unit or "pcs",
                    price=float(itm.price or 0.0),
                ).model_dump()
                for itm in structured.items
            ]

            data = ExtractionPayloadData(
                merchant=merchant_clean or "Unknown Merchant",
                bill_total=float(structured.bill_total) if structured.bill_total is not None else None,
                category=structured.category or "Misc",
                summary=structured.summary or req.user_note or f"Receipt from {merchant_clean or 'merchant'}",
                is_spend=bool(structured.is_spend),
                items=items_payload,
            ).model_dump()

            return build_agent_response(
                ok=True,
                data=data,
                error=None,
                model_used=res.get("model") or "vision",
                confidence=float(structured.confidence),
            )
        finally:
            if temp_created_path and os.path.exists(temp_created_path):
                try:
                    os.remove(temp_created_path)
                except Exception:
                    pass
