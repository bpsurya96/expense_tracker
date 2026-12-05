"""
Agent 1: Expense Categorisation Agent
Runs deterministic bank SMS parsing first (Axis, IDFC FIRST, HDFC, IndusInd, ICICI),
normalizes merchants, classifies spending, and uses AI fallback ONLY when needed
without ever allowing AI to invent a merchant or transaction amount.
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
from backend.services.sms_parser import parse_bank_sms
from backend.services.product_normalizer import parse_items_from_user_note
from analytics.merchant_normalizer import clean_merchant_name


class CategorisationSchema(BaseModel):
    merchant: str = Field(description="Clean merchant or payee name ONLY if present in SMS or user note, else Unknown")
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
        description="Parses Indian bank SMS deterministically first, falling back to AI only when ambiguous.",
        model_role="fast_classifier",
        allowed_tools=["duplicate_detection"],
        timeout_seconds=15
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

        # Step 1: Deterministic Indian bank SMS parser (extracts bank, masked ref, date, time, merchant, amount)
        parsed_sms = parse_bank_sms(normalized_in.raw_sms, fallback_amount=normalized_in.sms_amount or None)
        sms_meta = {
            "bank_name": parsed_sms["bank_name"],
            "masked_account": parsed_sms["masked_account"],
            "sms_txn_type": parsed_sms["transaction_type"],
            "sms_txn_time": parsed_sms["transaction_time"],
            "parsed_amount": parsed_sms["amount"],
            "parsed_date": parsed_sms["transaction_date"],
            "original_sms": parsed_sms["original_sms"],
        }

        # Use deterministic-only shortcut if explicitly requested OR model_adapter is unavailable
        if payload.get("deterministic_first") and parsed_sms["parsed_ok"] and not parsed_sms["needs_ai_fallback"] and not normalized_in.user_note.strip():
            det_merchant = parsed_sms["merchant"] or ("Bank Credit / Transfer" if not parsed_sms["is_spend"] else "Unknown")
            data = ExtractionPayloadData(
                merchant=det_merchant,
                invoice_date=parsed_sms["transaction_date"],
                invoice_time=parsed_sms["transaction_time"],
                payment_method=parsed_sms["payment_mode"],
                linked_account_or_card=parsed_sms["masked_account"],
                bill_total=None,
                category=parsed_sms["category_hint"],
                summary=f"{parsed_sms['bank_name'] or 'Bank'} {parsed_sms['transaction_type']} to {det_merchant}".strip(),
                is_spend=parsed_sms["is_spend"],
                items=[],
            ).model_dump()
            data["sms_metadata"] = sms_meta
            return build_agent_response(
                ok=True,
                data=data,
                error=None,
                model_used="deterministic_sms_parser",
                confidence=float(parsed_sms["confidence"]),
            )

        # Step 2: AI fallback ONLY for ambiguous / uncategorized formats
        if not self.model_adapter:
            if parsed_sms["parsed_ok"]:
                det_merchant = parsed_sms["merchant"] or "Unknown"
                data = ExtractionPayloadData(
                    merchant=det_merchant,
                    invoice_date=parsed_sms["transaction_date"],
                    invoice_time=parsed_sms["transaction_time"],
                    payment_method=parsed_sms["payment_mode"],
                    linked_account_or_card=parsed_sms["masked_account"],
                    bill_total=None,
                    category=parsed_sms["category_hint"],
                    summary=normalized_in.user_note or f"{det_merchant} ({parsed_sms['transaction_type']})",
                    is_spend=parsed_sms["is_spend"],
                    items=[],
                ).model_dump()
                data["sms_metadata"] = sms_meta
                return build_agent_response(
                    ok=True,
                    data=data,
                    error=None,
                    model_used="deterministic_sms_parser",
                    confidence=float(parsed_sms["confidence"]),
                )
            return build_agent_response(
                ok=False,
                data=None,
                error="Model adapter is not configured.",
                model_used="none",
                confidence=0.0,
            )

        prompt = (
            "Categorize this Indian bank expense transaction.\n"
            f"Allowed transaction categories (pick exactly one; use Misc if unsure): {', '.join(TRANSACTION_CATEGORIES)}.\n"
            "Set is_spend=false if this is a self-transfer, refund, or credit card bill payment.\n"
            "STRICT RULE: Do NOT invent a merchant name or amount. If no merchant is visible in the SMS or note, return merchant='Unknown'.\n"
            "Do NOT fabricate line items from SMS.\n"
            f"Bank SMS: {normalized_in.raw_sms}\n"
            f"Deterministic Parser Hints: bank={parsed_sms['bank_name']}, merchant={parsed_sms['merchant']}, amount={parsed_sms['amount'] or normalized_in.sms_amount}\n"
            f"Amount (INR): {normalized_in.sms_amount or parsed_sms['amount'] or 0.0}\n"
            f"User Note: {normalized_in.user_note or 'None'}\n"
            "Output strictly valid JSON matching schema."
        )

        res = self.model_adapter.chat_structured(
            messages=[{"role": "user", "content": prompt}],
            schema=CategorisationSchema,
            role="fast_classifier",
            temperature=0.0,
            agent_name=self.metadata.agent_id,
            task_type="sms_categorisation",
        )
        if res.get("ok") and res.get("structured") is not None:
            structured = res["structured"]
            ai_merch = clean_merchant_name(structured.merchant) or structured.merchant.strip() or "Unknown"
            # Guard: never replace a deterministic SMS merchant with an AI hallucination,
            # and verify AI merchant isn't invented out of thin air when SMS has no user_note
            if parsed_sms["merchant"]:
                final_merchant = parsed_sms["merchant"]
            else:
                haystack_low = f"{normalized_in.raw_sms} {normalized_in.user_note}".lower()
                ai_tokens = [t for t in ai_merch.lower().split() if len(t) >= 3]
                grounded = any(tok in haystack_low for tok in ai_tokens) if ai_tokens else False
                final_merchant = ai_merch if (grounded or normalized_in.user_note.strip()) else "Unknown"

            raw_cat = structured.category
            resolved_category, fell_back = resolve_ai_transaction_category(raw_cat)
            if fell_back:
                resolved_category = "Misc"
            is_spend_val = (
                bool(structured.is_spend)
                and bool(parsed_sms["is_spend"])
                and not is_non_spend_category_marker(raw_cat)
            )
            data = ExtractionPayloadData(
                merchant=final_merchant,
                invoice_date=parsed_sms["transaction_date"],
                invoice_time=parsed_sms["transaction_time"],
                payment_method=parsed_sms["payment_mode"],
                linked_account_or_card=parsed_sms["masked_account"],
                bill_total=None,
                category=resolved_category,
                summary=structured.summary or normalized_in.user_note or "Bank expense",
                is_spend=is_spend_val,
                items=parse_items_from_user_note(normalized_in.user_note, normalized_in.sms_amount),
            ).model_dump()
            data["sms_metadata"] = sms_meta
            return build_agent_response(
                ok=True,
                data=data,
                error=None,
                model_used=res.get("model") or "ollama",
                confidence=float(structured.confidence),
            )

        # Graceful fallback if Ollama is offline/unavailable: still return deterministic parse if available!
        if parsed_sms["parsed_ok"]:
            det_merchant = parsed_sms["merchant"] or "Unknown"
            data = ExtractionPayloadData(
                merchant=det_merchant,
                invoice_date=parsed_sms["transaction_date"],
                invoice_time=parsed_sms["transaction_time"],
                payment_method=parsed_sms["payment_mode"],
                linked_account_or_card=parsed_sms["masked_account"],
                bill_total=None,
                category=parsed_sms["category_hint"],
                summary=normalized_in.user_note or f"{det_merchant} ({parsed_sms['transaction_type']})",
                is_spend=parsed_sms["is_spend"],
                items=parse_items_from_user_note(normalized_in.user_note, normalized_in.sms_amount),
            ).model_dump()
            data["sms_metadata"] = sms_meta
            return build_agent_response(
                ok=True,
                data=data,
                error=None,
                model_used="deterministic_sms_fallback",
                confidence=float(parsed_sms["confidence"]),
            )

        return build_agent_response(
            ok=False,
            data=None,
            error=res.get("error") or "Categorisation model call failed.",
            model_used=res.get("model") or "ollama",
            confidence=0.0,
        )
