"""
Agent 1: Expense Categorisation Agent
Normalizes merchants, classifies spending into standardized categories, detects duplicates.
"""

from typing import Dict, Any, Optional
from pydantic import BaseModel, Field

from backend.ai.base_agent import BaseAgent, AgentMetadata, AgentRegistry
from backend.ai.contracts import (
    ExtractionPayloadData,
    SMSCategorisationInput,
    build_agent_response,
)
from backend.core.categories import (
    TRANSACTION_CATEGORIES,
    resolve_ai_transaction_category,
    is_non_spend_category_marker,
)
from analytics.merchant_normalizer import clean_merchant_name


class CategorisationSchema(BaseModel):
    merchant: str = Field(description="Clean merchant or payee name")
    category: str = Field(
        description=(
            "Strictly ONE of: " + ", ".join(TRANSACTION_CATEGORIES)
            + ". Never invent new categories; use Misc if uncertain."
        )
    )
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
        normalized_in = SMSCategorisationInput(
            raw_sms=str(payload.get("raw_sms") if payload.get("raw_sms") is not None else payload.get("sms_text") or ""),
            sms_amount=float(payload.get("sms_amount") if payload.get("sms_amount") is not None else (payload.get("amount") or 0.0)),
            user_note=str(payload.get("user_note") or ""),
        )

        if not normalized_in.raw_sms.strip() and not normalized_in.user_note.strip():
            return build_agent_response(
                ok=False,
                data=None,
                error="Empty SMS text and user note.",
                model_used="none",
                confidence=0.0,
            )

        prompt = (
            "Categorize this Indian bank expense transaction.\n"
            f"Allowed transaction categories (pick exactly one; use Misc if unsure): {', '.join(TRANSACTION_CATEGORIES)}.\n"
            "Set is_spend=false if this is a self-transfer, refund, or credit card bill payment.\n"
            "Do NOT fabricate line items from SMS.\n"
            f"Bank SMS: {normalized_in.raw_sms}\n"
            f"Amount (INR): {normalized_in.sms_amount}\n"
            f"User Note: {normalized_in.user_note or 'None'}\n"
            "Output strictly valid JSON matching schema."
        )

        if not self.model_adapter:
            return build_agent_response(
                ok=False,
                data=None,
                error="Model adapter is not configured.",
                model_used="none",
                confidence=0.0,
            )

        res = self.model_adapter.chat_structured(
            messages=[{"role": "user", "content": prompt}],
            schema=CategorisationSchema,
            temperature=0.0
        )
        if res.get("ok") and res.get("structured") is not None:
            structured = res["structured"]
            cleaned_merchant = clean_merchant_name(structured.merchant) or structured.merchant.strip() or "Unknown"
            raw_cat = structured.category
            resolved_category, _ = resolve_ai_transaction_category(raw_cat)
            is_spend_val = bool(structured.is_spend) and not is_non_spend_category_marker(raw_cat)
            data = ExtractionPayloadData(
                merchant=cleaned_merchant,
                bill_total=None,
                category=resolved_category,
                summary=structured.summary or normalized_in.user_note or "Bank expense",
                is_spend=is_spend_val,
                items=[],
            ).model_dump()
            return build_agent_response(
                ok=True,
                data=data,
                error=None,
                model_used=res.get("model") or "ollama",
                confidence=float(structured.confidence),
            )

        return build_agent_response(
            ok=False,
            data=None,
            error=res.get("error") or "Categorisation model call failed.",
            model_used=res.get("model") or "ollama",
            confidence=0.0,
        )
