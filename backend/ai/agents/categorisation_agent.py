"""
Agent 1: Expense Categorisation Agent
Normalizes merchants, classifies spending into standardized categories, detects duplicates.
"""

from typing import Dict, Any, Optional, List
from pydantic import BaseModel, Field

from backend.ai.base_agent import BaseAgent, AgentMetadata, AgentRegistry
from analytics.merchant_normalizer import clean_merchant_name, get_canonical_merchant

class CategorisationSchema(BaseModel):
    merchant: str = Field(description="Clean merchant or payee name")
    category: str = Field(description="One of: Food, Groceries, Travel, Utilities, Shopping, Health, Entertainment, Bills & Subscriptions, Personal / Family, Misc")
    is_spend: bool = Field(description="False if own account transfer, refund, or credit card bill payment")
    summary: str = Field(description="Brief 1-line description")
    confidence: float = Field(default=0.9, ge=0.0, le=1.0)

@AgentRegistry.register("agent_categorisation")
class CategorisationAgent(BaseAgent):
    metadata = AgentMetadata(
        agent_id="agent_categorisation",
        name="Expense Categorisation Agent",
        description="Classifies Indian UPI/Card SMS messages into standardized categories and cleans merchant names.",
        model_role="fast_classifier",
        allowed_tools=["duplicate_detection"],
        timeout_seconds=10
    )

    def execute(self, payload: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        raw_sms = payload.get("raw_sms", "")
        sms_amount = payload.get("sms_amount", 0.0)
        user_note = payload.get("user_note", "")

        prompt = (
            f"Categorize this Indian bank expense transaction:\n"
            f"Bank SMS: {raw_sms}\n"
            f"Amount (INR): {sms_amount}\n"
            f"User Note: {user_note or 'None'}\n"
            f"Output strictly valid JSON matching schema."
        )

        if self.model_adapter:
            res = self.model_adapter.chat_structured(
                messages=[{"role": "user", "content": prompt}],
                schema=CategorisationSchema,
                temperature=0.0
            )
            if res.get("ok"):
                structured = res["structured"]
                return {
                    "merchant": clean_merchant_name(structured.merchant),
                    "category": structured.category,
                    "is_spend": structured.is_spend,
                    "summary": structured.summary,
                    "confidence": structured.confidence,
                    "model_used": res.get("model")
                }

        # Fallback to deterministic merchant cleaner
        cleaned = clean_merchant_name(raw_sms[:20])
        return {
            "merchant": cleaned or "Unknown",
            "category": "Misc",
            "is_spend": True,
            "summary": user_note or "Automated bank debit",
            "confidence": 0.5,
            "model_used": "deterministic_fallback"
        }
