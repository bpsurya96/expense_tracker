"""
Agent 2: Receipt Processing Agent
Combines optional PaddleOCR text extraction + Qwen Vision inspection cleanly
without inventing missing values, and tracks provenance (printed / ocr / ai).
"""

import os
import re
import tempfile
from pathlib import Path
from typing import Dict, Any, Optional, List, Tuple
from pydantic import BaseModel, Field

from backend.core.config import settings
from backend.ai.base_agent import BaseAgent, AgentMetadata, AgentRegistry
from backend.ai.contracts import (
    ExtractionItemData,
    ExtractionDiscountData,
    ExtractionPayloadData,
    ReceiptProcessingInput,
    build_agent_response,
)
from backend.core.categories import (
    TRANSACTION_CATEGORIES,
    MICRO_CATEGORIES,
    resolve_ai_transaction_category,
    resolve_ai_micro_category,
)
from backend.services.product_normalizer import normalize_product_item
from analytics.merchant_normalizer import clean_merchant_name


class ParsedItem(BaseModel):
    name: str = Field(description="Exact item description as printed on receipt, e.g. Amul Toned Milk 500ml")
    normalized_name: Optional[str] = Field(
        default=None,
        description="Clean generic product name preserving variants, e.g. Milk, Toned Milk, Brown Eggs, Chicken Breast, Basmati Rice"
    )
    brand: Optional[str] = Field(default=None, description="Brand if printed on receipt, e.g. Amul, Aashirvaad")
    variant: Optional[str] = Field(default=None, description="Product variant if printed, e.g. Toned, Full Cream, Brown, Basmati")
    category: str = Field(
        default="Misc",
        description="Strictly ONE micro-category: " + ", ".join(MICRO_CATEGORIES)
    )
    qty: float = Field(default=1.0)
    unit: str = Field(default="pcs", description="Unit: kg, g, L, ml, pcs, pack")
    unit_price: Optional[float] = Field(default=None, description="Price per unit in INR if shown")
    original_price: Optional[float] = Field(default=None, description="Line amount before item-level discount, or null if not shown")
    discount: float = Field(default=0.0, description="Item-level discount in INR if printed on this item line, else 0")
    tax: Optional[float] = Field(default=None, description="Item-level tax in INR if printed, else null")
    price: float = Field(description="Final line amount in INR after item-level discount")
    item_type: str = Field(default="PRODUCT", description="PRODUCT, FEE, TAX, DISCOUNT, or ADJUSTMENT")
    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    uncertain: bool = Field(default=False, description="True if item name, qty, or price was blurry or ambiguous")


class ParsedDiscount(BaseModel):
    type: str = Field(
        default="invoice",
        description="One of: coupon, promo, bogo, loyalty, cashback, bank_offer, platform, delivery, invoice"
    )
    label: str = Field(default="Discount", description="Exact discount label on receipt, e.g. ZOMATO50, Membership Discount")
    amount: float = Field(default=0.0, description="Discount amount in INR (positive number)")
    allocated_to_items: bool = Field(
        default=False,
        description="True ONLY if this discount is already subtracted from individual item `price` values"
    )


class ReceiptSchema(BaseModel):
    merchant: str = Field(description="Merchant name printed on bill")
    merchant_address: Optional[str] = Field(default=None, description="Merchant address or branch if printed, else null")
    receipt_number: Optional[str] = Field(default=None, description="Invoice/bill/order number if printed, else null")
    invoice_date: Optional[str] = Field(default=None, description="Purchase date in YYYY-MM-DD if printed, else null")
    invoice_time: Optional[str] = Field(default=None, description="Purchase time (HH:MM) if printed, else null")
    gstin: Optional[str] = Field(default=None, description="15-char GSTIN if printed, else null")
    payment_method: Optional[str] = Field(default=None, description="Payment method if printed (UPI, Card, Cash, NetBanking), else null")
    linked_account_or_card: Optional[str] = Field(default=None, description="Masked card/UPI ID/bank if printed, else null")
    bill_total: Optional[float] = Field(default=None, description="Grand total printed on receipt, or null if unreadable")
    subtotal: Optional[float] = Field(default=None, description="Subtotal before taxes/receipt discounts/charges, or null")
    total_discount: Optional[float] = Field(default=None, description="Total discount/savings printed, or null")
    taxable_amount: Optional[float] = Field(default=None, description="Taxable value if printed, or null")
    cgst: Optional[float] = Field(default=None)
    sgst: Optional[float] = Field(default=None)
    igst: Optional[float] = Field(default=None)
    other_taxes: Optional[float] = Field(default=None)
    tax_inclusive: Optional[bool] = Field(default=None, description="True if item prices already include GST/tax, False if tax is added on top, null if unclear")
    delivery_charge: Optional[float] = Field(default=None)
    handling_charge: Optional[float] = Field(default=None)
    packaging_charge: Optional[float] = Field(default=None)
    platform_fee: Optional[float] = Field(default=None)
    other_charges: Optional[float] = Field(default=None)
    round_off: Optional[float] = Field(default=None, description="Signed round-off adjustment if printed")
    amount_paid: Optional[float] = Field(default=None, description="Actual amount paid if printed")
    balance_due: Optional[float] = Field(default=None, description="Balance due if printed")
    category: str = Field(
        default="Misc",
        description="Strictly ONE transaction category: " + ", ".join(TRANSACTION_CATEGORIES)
    )
    items: List[ParsedItem] = Field(default_factory=list)
    discounts: List[ParsedDiscount] = Field(default_factory=list, description="Receipt-level discounts/coupons/offers not already inside item prices")
    fees_total: Optional[float] = Field(default=None, description="Delivery/packaging/handling fees if separate")
    tax_total: Optional[float] = Field(default=None, description="Total tax/GST if separate")
    discount_total: Optional[float] = Field(default=None, description="Total discount if separate")
    raw_text: Optional[str] = Field(default=None, description="Key raw receipt text transcribed")
    uncertain_fields: List[str] = Field(default_factory=list, description="Field names that were hard to read")
    is_spend: bool = Field(default=True)
    summary: str = Field(default="", description="Brief 1-line summary")
    confidence: float = Field(default=0.9, ge=0.0, le=1.0)


def assess_ocr_for_vision_escalation(
    ocr_result: Optional[Dict[str, Any]],
    raw_text_hint: Optional[str],
) -> Tuple[bool, List[str]]:
    """
    Determine whether the original receipt image should be sent to Qwen Vision
    alongside OCR text (incomplete OCR, complex layout, unclear descriptions, or discounts/totals).
    """
    reasons: List[str] = []
    text = (raw_text_hint or "").strip()

    if not ocr_result or not ocr_result.get("ok"):
        if not text:
            reasons.append("OCR unavailable or produced no text")
        else:
            reasons.append("OCR engine inactive — verifying embedded text with vision")
        return True, reasons

    if len(text) < 60:
        reasons.append("OCR text is short or incomplete")

    avg_conf = float(ocr_result.get("avg_confidence") or 0.0)
    if 0.0 < avg_conf < 0.85:
        reasons.append(f"OCR confidence below threshold ({avg_conf:.2f})")

    low = text.lower()
    if not re.search(r"(?:total|grand\s*total|net\s*payable|amount\s*paid|payable)\D{0,15}\d", low):
        reasons.append("Totals require visual verification")

    if any(k in low for k in ("discount", "coupon", "savings", "off", "gst", "cgst", "sgst", "round off")):
        reasons.append("Discounts or taxes require visual layout verification")

    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if len(lines) >= 12:
        reasons.append("Multi-line or complex receipt layout")

    if not reasons:
        # Even when OCR looks clean, vision helps verify column alignment if enabled
        return False, []
    return True, reasons


@AgentRegistry.register("agent_receipt_vision")
class ReceiptProcessingAgent(BaseAgent):
    metadata = AgentMetadata(
        agent_id="agent_receipt_vision",
        name="Receipt Processing Agent",
        description="Reads receipt photos and PDFs via PaddleOCR + Qwen Vision, extracts grand total and line items.",
        model_role="vision",
        timeout_seconds=60
    )

    def execute(self, payload: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        req = ReceiptProcessingInput(
            image_path=payload.get("image_path"),
            image_paths=payload.get("image_paths"),
            image_bytes=payload.get("image_bytes"),
            raw_text_hint=payload.get("raw_text_hint"),
            ocr_result=payload.get("ocr_result"),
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
        target_images: List[str] = []

        try:
            if req.image_paths:
                target_images = [p for p in req.image_paths if p and Path(p).is_file()]
            elif req.image_path and Path(req.image_path).is_file():
                target_images = [req.image_path]
            elif req.image_bytes:
                suffix = Path(req.filename).suffix or ".jpg"
                tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
                tmp.write(req.image_bytes)
                tmp.close()
                temp_created_path = tmp.name
                target_images = [temp_created_path]

            ocr_text = (req.raw_text_hint or "").strip()
            if not target_images and not ocr_text:
                return build_agent_response(
                    ok=False,
                    data=None,
                    error="No readable receipt image path, image bytes, or OCR text provided.",
                    model_used="none",
                    confidence=0.0,
                )

            needs_vision, vision_reasons = assess_ocr_for_vision_escalation(req.ocr_result, ocr_text)
            use_vision = bool(target_images) and bool(settings.ENABLE_VISION) and (needs_vision or not ocr_text)

            if not use_vision and not ocr_text:
                return build_agent_response(
                    ok=False,
                    data=None,
                    error="Vision processing is disabled and no OCR text was extracted.",
                    model_used="none",
                    confidence=0.0,
                )

            raw_text_section = (
                f"\nExtracted OCR / PDF text (verify numbers carefully against the receipt, never invent missing values):\n{ocr_text[:5000]}\n"
                if ocr_text
                else ""
            )
            prompt = (
                "Read this receipt/invoice carefully across all provided pages.\n"
                "Extract ONLY values visible on the receipt — store unavailable fields as null (never invent values).\n"
                "Extract: merchant_name, merchant_address, receipt_number, invoice_date (YYYY-MM-DD), invoice_time, gstin, payment_method, "
                "subtotal, total_discount, taxable_amount, cgst, sgst, igst, other_taxes, tax_inclusive, "
                "delivery_charge, handling_charge, packaging_charge, platform_fee, other_charges, round_off, bill_total, amount_paid, balance_due, "
                "transaction category, and ALL line items.\n"
                f"Allowed transaction categories: {', '.join(TRANSACTION_CATEGORIES)}. Use Misc if unsure.\n"
                f"Allowed item micro-categories: {', '.join(MICRO_CATEGORIES)}. Use Meat & Seafood for chicken, mutton, fish, prawns; use Misc if unsure.\n"
                "For each line item: preserve exact printed text in `name`, set `original_price` (before item discount) and `discount` (item-level discount), and `price` (final item amount after item discount). Set `uncertain=true` if blurry.\n"
                "Distinguish item-level discounts from receipt-level discounts (coupon, promo, bogo, loyalty, cashback, bank_offer, platform, delivery, invoice) in `discounts` so nothing is double-counted.\n"
                f"Context note: {req.user_note or 'None'}"
                f"{raw_text_section}\n"
                "If unreadable, return bill_total as null and empty items.\n"
                "Output strictly valid JSON matching schema."
            )

            if use_vision:
                res = self.model_adapter.chat_structured(
                    messages=[{"role": "user", "content": prompt}],
                    schema=ReceiptSchema,
                    role="vision",
                    images=target_images,
                    temperature=0.0,
                )
            else:
                res = self.model_adapter.chat_structured(
                    messages=[{"role": "user", "content": prompt}],
                    schema=ReceiptSchema,
                    role="chat",
                    images=None,
                    temperature=0.0,
                )

            if not res.get("ok") or res.get("structured") is None:
                return build_agent_response(
                    ok=False,
                    data=None,
                    error=res.get("error") or "Receipt extraction failed.",
                    model_used=res.get("model") or ("vision" if use_vision else "chat"),
                    confidence=0.0,
                )

            structured: ReceiptSchema = res["structured"]
            merchant_raw = (structured.merchant or "").strip()
            merchant_clean = clean_merchant_name(merchant_raw) or merchant_raw

            unreadable_markers = {"unknown", "unreadable", "n/a", "none", ""}
            if merchant_clean.lower() in unreadable_markers and structured.bill_total is None and not structured.items:
                return build_agent_response(
                    ok=False,
                    data=None,
                    error="Receipt could not be read reliably.",
                    model_used=res.get("model") or "vision",
                    confidence=0.0,
                )

            resolved_txn_category, _ = resolve_ai_transaction_category(structured.category)
            has_ocr = bool(ocr_text and req.ocr_result and req.ocr_result.get("ok"))
            item_source = "ocr+ai" if (has_ocr and use_vision) else ("ai_vision" if use_vision else "ocr+ai")

            items_payload = []
            for itm in structured.items:
                norm = normalize_product_item(
                    raw_description=itm.name,
                    ai_micro_category=itm.category,
                    quantity=itm.qty,
                    unit=itm.unit,
                    line_price=itm.price,
                    unit_price=itm.unit_price,
                    explicit_brand=itm.brand,
                    explicit_variant=itm.variant,
                    explicit_item_type=itm.item_type if itm.item_type in ("PRODUCT", "FEE", "TAX", "DISCOUNT", "ADJUSTMENT") else None,
                    ai_normalized_name=itm.normalized_name,
                )
                micro_cat, _ = resolve_ai_micro_category(norm["micro_category"])
                item_disc = round(float(getattr(itm, "discount", 0.0) or 0.0), 2)
                orig_price = getattr(itm, "original_price", None)
                if orig_price is None:
                    orig_price = round(norm["line_price"] + item_disc, 2)
                else:
                    orig_price = round(float(orig_price), 2)

                # Mark if description appeared verbatim in OCR text ('printed'/'ocr' verified)
                in_ocr = bool(ocr_text and norm["original_description"].lower() in ocr_text.lower())

                items_payload.append(
                    ExtractionItemData(
                        name=norm["original_description"],
                        original_description=norm["original_description"],
                        normalized_name=norm["normalized_name"],
                        brand=norm["brand"] or None,
                        variant=norm["variant"] or None,
                        category=micro_cat,
                        qty=norm["quantity"],
                        unit=norm["unit"],
                        unit_price=norm["unit_price"],
                        original_price=orig_price,
                        discount=item_disc,
                        tax=float(itm.tax) if getattr(itm, "tax", None) is not None else None,
                        price=norm["line_price"],
                        item_type=norm["item_type"],
                        pack_size=norm.get("pack_size") or None,
                        confidence=itm.confidence if itm.confidence is not None else float(structured.confidence),
                        uncertain=bool(getattr(itm, "uncertain", False)),
                        extraction_source="ocr" if (in_ocr and not use_vision) else item_source,
                    ).model_dump()
                )

            discounts_payload = [
                ExtractionDiscountData(
                    type=d.type or "invoice",
                    label=d.label or "Discount",
                    amount=round(abs(float(d.amount or 0.0)), 2),
                    allocated_to_items=bool(d.allocated_to_items),
                ).model_dump()
                for d in (getattr(structured, "discounts", None) or [])
                if float(d.amount or 0.0) > 0
            ]

            # Track provenance for top-level receipt fields (printed/ocr vs ai_interpreted)
            field_sources: Dict[str, str] = {}
            header_checks = {
                "merchant_name": merchant_clean,
                "receipt_number": getattr(structured, "receipt_number", None),
                "invoice_date": getattr(structured, "invoice_date", None),
                "gstin": getattr(structured, "gstin", None),
                "payment_method": getattr(structured, "payment_method", None),
                "grand_total": structured.bill_total,
            }
            for fname, fval in header_checks.items():
                if fval is None or fval == "":
                    continue
                if ocr_text and str(fval).lower() in ocr_text.lower():
                    field_sources[fname] = "ocr"
                else:
                    field_sources[fname] = "ai_interpreted"

            data = ExtractionPayloadData(
                merchant=merchant_clean or "Unknown Merchant",
                merchant_address=getattr(structured, "merchant_address", None),
                receipt_number=getattr(structured, "receipt_number", None),
                invoice_date=getattr(structured, "invoice_date", None),
                invoice_time=getattr(structured, "invoice_time", None),
                gstin=getattr(structured, "gstin", None),
                payment_method=getattr(structured, "payment_method", None),
                linked_account_or_card=getattr(structured, "linked_account_or_card", None),
                bill_total=float(structured.bill_total) if structured.bill_total is not None else None,
                subtotal=float(structured.subtotal) if getattr(structured, "subtotal", None) is not None else None,
                total_discount=float(structured.total_discount) if getattr(structured, "total_discount", None) is not None else None,
                taxable_amount=float(structured.taxable_amount) if getattr(structured, "taxable_amount", None) is not None else None,
                cgst=float(structured.cgst) if getattr(structured, "cgst", None) is not None else None,
                sgst=float(structured.sgst) if getattr(structured, "sgst", None) is not None else None,
                igst=float(structured.igst) if getattr(structured, "igst", None) is not None else None,
                other_taxes=float(structured.other_taxes) if getattr(structured, "other_taxes", None) is not None else None,
                tax_inclusive=getattr(structured, "tax_inclusive", None),
                delivery_charge=float(structured.delivery_charge) if getattr(structured, "delivery_charge", None) is not None else None,
                handling_charge=float(structured.handling_charge) if getattr(structured, "handling_charge", None) is not None else None,
                packaging_charge=float(structured.packaging_charge) if getattr(structured, "packaging_charge", None) is not None else None,
                platform_fee=float(structured.platform_fee) if getattr(structured, "platform_fee", None) is not None else None,
                other_charges=float(structured.other_charges) if getattr(structured, "other_charges", None) is not None else None,
                round_off=float(structured.round_off) if getattr(structured, "round_off", None) is not None else None,
                amount_paid=float(structured.amount_paid) if getattr(structured, "amount_paid", None) is not None else None,
                balance_due=float(structured.balance_due) if getattr(structured, "balance_due", None) is not None else None,
                category=resolved_txn_category,
                summary=structured.summary or req.user_note or f"Receipt from {merchant_clean or 'merchant'}",
                is_spend=bool(structured.is_spend),
                items=items_payload,
                discounts=discounts_payload,
                raw_text=ocr_text or getattr(structured, "raw_text", None),
                uncertain_fields=list(getattr(structured, "uncertain_fields", None) or []),
                field_sources=field_sources,
                vision_used=use_vision,
                vision_reasons=vision_reasons,
                fees_total=float(structured.fees_total) if structured.fees_total is not None else None,
                tax_total=float(structured.tax_total) if structured.tax_total is not None else None,
                discount_total=float(structured.discount_total) if structured.discount_total is not None else None,
            ).model_dump()

            return build_agent_response(
                ok=True,
                data=data,
                error=None,
                model_used=res.get("model") or ("vision" if use_vision else "chat"),
                confidence=float(structured.confidence),
            )
        finally:
            if temp_created_path and os.path.exists(temp_created_path):
                try:
                    os.remove(temp_created_path)
                except Exception:
                    pass
