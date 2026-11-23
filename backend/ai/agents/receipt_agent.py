"""
Agent 2: Receipt Processing Agent
Vision-capable agent that extracts merchant, grand total, and individual line items from bill photos.
"""

from typing import Dict, Any, Optional, List
from pydantic import BaseModel, Field
from backend.ai.base_agent import BaseAgent, AgentMetadata, AgentRegistry

class ParsedItem(BaseModel):
    name: str = Field(description="Item name, e.g. Amul Milk 500ml")
    category: str = Field(default="Misc", description="Micro category: Dairy, Fruits & Veg, Snacks, Pantry, Bakery, Fees")
    qty: float = Field(default=1.0)
    unit: str = Field(default="pcs")
    price: float = Field(description="Line total in INR")

class ReceiptSchema(BaseModel):
    merchant: str = Field(description="Merchant name printed on bill")
    bill_total: Optional[float] = Field(description="Grand total printed on receipt")
    items: List[ParsedItem] = Field(default_factory=list)
    is_spend: bool = Field(default=True)
    summary: str = Field(description="Brief 1-line summary")
    confidence: float = Field(default=0.9)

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
        image_path = payload.get("image_path")
        sms_amount = payload.get("sms_amount", 0.0)

        prompt = (
            "Read this receipt photo carefully.\n"
            "Extract: merchant name, printed grand total, and ALL line items with quantity, unit, and item price in INR.\n"
            "Output strictly valid JSON matching schema."
        )

        if self.model_adapter and image_path:
            res = self.model_adapter.chat_structured(
                messages=[{"role": "user", "content": prompt}],
                schema=ReceiptSchema,
                images=[image_path],
                temperature=0.0
            )
            if res.get("ok"):
                structured = res["structured"]
                return {
                    "merchant": structured.merchant,
                    "bill_total": structured.bill_total,
                    "items": [itm.model_dump() for itm in structured.items],
                    "is_spend": structured.is_spend,
                    "summary": structured.summary,
                    "confidence": structured.confidence,
                    "model_used": res.get("model")
                }

        return {
            "merchant": "Unknown Merchant",
            "bill_total": sms_amount,
            "items": [],
            "is_spend": True,
            "summary": "Receipt processing fallback",
            "confidence": 0.4,
            "model_used": "fallback"
        }
