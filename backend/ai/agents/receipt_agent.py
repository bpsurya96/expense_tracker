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
from pydantic import BaseModel, Field, field_validator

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
    DEFAULT_CATEGORIES,
    get_active_categories,
    resolve_ai_category,
)
from backend.services.product_normalizer import normalize_product_item, normalize_unit
from analytics.merchant_normalizer import clean_merchant_name


def _normalize_confidence_value(val: Any) -> Optional[float]:
    if val is None or val == "":
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    if num > 1.0 and num <= 100.0:
        num = num / 100.0
    return max(0.0, min(1.0, round(num, 4)))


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
        description="Strictly ONE active user category (e.g. " + ", ".join(DEFAULT_CATEGORIES) + "). Never invent new categories; use Misc if uncertain."
    )
    qty: float = Field(
        default=1.0,
        description="Exact quantity or weight purchased (e.g. 0.105 for 0.105 kg, 2 for 2 pcs). Do NOT default to 1 if a weight/quantity is printed."
    )
    unit: str = Field(default="pcs", description="Unit printed on receipt: kg, g, L, ml, pcs, pack")
    unit_price: Optional[float] = Field(default=None, description="Per-unit or per-kg Price/Rate in INR if shown (NOT the final line total)")
    original_price: Optional[float] = Field(default=None, description="Line amount before item-level discount, or null if not shown")
    discount: float = Field(default=0.0, description="Item-level discount in INR if printed on this item line, else 0")
    tax: Optional[float] = Field(default=None, description="Item-level tax in INR if printed, else null")
    price: float = Field(description="Final line total amount (Amount / Item Total) paid for this item in INR after item-level discount — NOT the per-unit or per-kg Price/Rate")
    item_type: str = Field(default="PRODUCT", description="Strictly one of: PRODUCT, FEE, TAX, DISCOUNT, or ADJUSTMENT (NOT a spend category)")
    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    uncertain: bool = Field(default=False, description="True if item name, qty, or price was blurry or ambiguous")

    @field_validator("confidence", mode="before")
    @classmethod
    def _norm_item_confidence(cls, v: Any) -> Optional[float]:
        return _normalize_confidence_value(v)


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
    round_off: Optional[float] = Field(default=None, description="Signed round-off / rounding adjustment printed near total (e.g. -0.05). Do NOT put Rounding into discounts.")
    amount_paid: Optional[float] = Field(default=None, description="Actual amount paid if printed")
    balance_due: Optional[float] = Field(default=None, description="Balance due if printed")
    category: str = Field(
        default="Misc",
        description="Strictly ONE active user category (e.g. " + ", ".join(DEFAULT_CATEGORIES) + ")."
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

    @field_validator("confidence", mode="before")
    @classmethod
    def _norm_receipt_confidence(cls, v: Any) -> float:
        norm = _normalize_confidence_value(v)
        return norm if norm is not None else 0.9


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


_DATE_PATTERNS = (
    re.compile(r"(?:bill\s*dt|inv(?:oice)?\s*dt|date|dt)\s*[:\-]?\s*(\d{1,2})[/\-](\d{1,2})[/\-](20\d{2})", re.IGNORECASE),
    re.compile(r"\b(\d{1,2})[/\-](\d{1,2})[/\-](20\d{2})\b"),
)
_GSTIN_RE = re.compile(r"\b(\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z])\b")
_BILL_NO_RE = re.compile(
    r"(?:bi[1l]{2}\s*no|inv(?:oice)?\s*no|receipt\s*no|order\s*no)\s*[:#.\-]*\s*([A-Z0-9][A-Z0-9\-/]{3,28})",
    re.IGNORECASE,
)
_OCR_ROW_NUMS_RE = re.compile(
    r"^(?P<desc>.+?)\s+(?P<qty>\d+(?:\.\d+)?)(?:\s+0)?\s+(?P<rate>\d+(?:\.\d{1,2})?)\s+(?P<amt>\d+(?:\.\d{1,2})?)$"
)
_OCR_NUM_UNIT_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9.])(\d+(?:\.\d+)?)\s*(kgs?|gms?|grams?|g|ltrs?|litres?|liters?|lt|l|ml|pcs?|pieces?|nos?|pack|packs|pkts?|dozen|dz)?\b",
    re.IGNORECASE,
)
_OCR_SKIP_LINE_RE = re.compile(
    r"^(?:#\s*item\b|item\s+price|hsn|sac|tax\s*@|tax\d|item\s+total|total\b|sub\s*total|cgst|sgst|igst|round|taxable|card\b|bill\b|invoice|phone|gst|customer|user|app\s*ver|\d+\s*items\b|t\s*:)",
    re.IGNORECASE,
)
_GST_SUMMARY_ROW_RE = re.compile(
    r"^(?:T\s*:|Total\s*:?)\s+\d+(?:\.\d+)?\s+(\d+\.\d{2})\s+(\d+\.\d{2})\s+\d+(?:\.\d+)?",
    re.IGNORECASE | re.MULTILINE,
)
_ROUND_OFF_RE = re.compile(
    r"(?:round\s*off|rounding)(?:\s*:\s*|\s+)([+-]?\s*\d+(?:\.\d{1,2})?)",
    re.IGNORECASE,
)
_OCR_FEE_LINE_PATTERNS = (
    ("packaging_charge", re.compile(r"(?:restaurant\s*)?packag(?:ing|e)(?:\s*(?:fee|charge|charges))?\b", re.IGNORECASE)),
    ("platform_fee", re.compile(r"platform\s*(?:fee|charge)(?:\s*with\s*gst)?\b", re.IGNORECASE)),
    ("handling_charge", re.compile(r"handling\s*(?:fee|charge|charges)\b", re.IGNORECASE)),
    ("delivery_charge", re.compile(r"delivery\s*(?:fee|charge|charges)\b", re.IGNORECASE)),
)
_OCR_CGST_LINE_RE = re.compile(r"\bcgst\b(?:\s*\d+(?:\.\d+)?\s*%?)?[^0-9\n]*?(\d+\.\d{2})\b", re.IGNORECASE)
_OCR_SGST_LINE_RE = re.compile(r"\bsgst\b(?:\s*\d+(?:\.\d+)?\s*%?)?[^0-9\n]*?(\d+\.\d{2})\b", re.IGNORECASE)


def _desc_token_similarity(a: str, b: str) -> float:
    ta = {t for t in re.findall(r"[a-z0-9]+", a.lower()) if len(t) >= 2 and not (t.isdigit() and len(t) >= 5)}
    tb = {t for t in re.findall(r"[a-z0-9]+", b.lower()) if len(t) >= 2 and not (t.isdigit() and len(t) >= 5)}
    if not ta or not tb:
        return 0.0
    inter = len(ta & tb)
    return inter / max(1, min(len(ta), len(tb)))


def _extract_ocr_item_row(
    clean_ln: str,
    rate_before_qty: bool = False,
) -> Optional[Tuple[str, float, Optional[str], float, float]]:
    """
    Parse an OCR receipt item row into (description, qty, unit_or_none, unit_price, line_amount).
    Supports both `desc qty [0] rate amt` and POS tables like `1. Pumpkin Seed 1070.00 0.105 kg 5 112.35`.
    """
    if not clean_ln or _OCR_SKIP_LINE_RE.match(clean_ln):
        return None

    # Strip leading serial numbers such as `1. ` or `2.`
    line_work = re.sub(r"^\d+\.\s*", "", clean_ln).strip()
    matches = list(_OCR_NUM_UNIT_TOKEN_RE.finditer(line_work))
    if len(matches) >= 3:
        tail = matches[-6:] if len(matches) >= 6 else matches
        amt_m = tail[-1]
        amt_val = float(amt_m.group(1))
        if amt_val > 0 and not amt_m.group(2):
            # Evaluate pairs (a, b) among preceding trailing tokens (closest to amt first) for qty * rate == amt
            candidates = tail[:-1]
            for j in range(len(candidates) - 1, 0, -1):
                for i in range(j - 1, -1, -1):
                    m_a, m_b = candidates[i], candidates[j]
                    a_val = float(m_a.group(1))
                    b_val = float(m_b.group(1))
                    if a_val <= 0 or b_val <= 0:
                        continue
                    u_a = normalize_unit(m_a.group(2)) if m_a.group(2) else None
                    u_b = normalize_unit(m_b.group(2)) if m_b.group(2) else None

                    direct_match = abs((a_val * b_val) - amt_val) <= 0.15
                    a_sub_match = u_a in ("g", "ml") and abs(((a_val / 1000.0) * b_val) - amt_val) <= 0.15
                    b_sub_match = u_b in ("g", "ml") and abs(((b_val / 1000.0) * a_val) - amt_val) <= 0.15
                    if not (direct_match or a_sub_match or b_sub_match):
                        continue

                    desc_part = line_work[: m_a.start()].strip(" -:")
                    if not desc_part or re.match(r"^(?:\d+|T)\s*[:.]?$", desc_part, re.IGNORECASE):
                        continue

                    if a_sub_match or (u_a and not u_b):
                        return desc_part, a_val, u_a, b_val, amt_val
                    if b_sub_match or (u_b and not u_a):
                        return desc_part, b_val, u_b, a_val, amt_val
                    if rate_before_qty or (
                        abs(b_val - round(b_val)) > 1e-4
                        and abs(a_val - round(a_val)) <= 1e-4
                        and b_val < a_val
                        and b_val < 10.0
                        and a_val >= 20.0
                    ):
                        return desc_part, b_val, u_b, a_val, amt_val
                    return desc_part, a_val, u_a, b_val, amt_val

    mrow = _OCR_ROW_NUMS_RE.match(line_work)
    if mrow:
        desc_part = mrow.group("desc").strip()
        if re.match(r"^(?:\d+|T)\s*[:.]?$", desc_part, re.IGNORECASE):
            return None
        q_val = float(mrow.group("qty"))
        r_val = float(mrow.group("rate"))
        a_val = float(mrow.group("amt"))
        if q_val > 0 and r_val > 0 and a_val > 0:
            return desc_part, q_val, None, r_val, a_val
    return None


def _merge_ocr_and_vision(structured: ReceiptSchema, ocr_text: str) -> None:
    """
    Step 7 deterministic merge: backfill missing/skewed header fields and
    cross-check qty/unit_price/line_total using aligned OCR rows without inventing data.
    """
    if not ocr_text or not ocr_text.strip():
        return

    # 1. Invoice date: normalize or recover exact DD/MM/YYYY from printed OCR date
    parsed_ocr_date: Optional[str] = None
    for pat in _DATE_PATTERNS:
        m = pat.search(ocr_text)
        if m:
            d_i, m_i, y_i = int(m.group(1)), int(m.group(2)), int(m.group(3))
            if 1 <= m_i <= 12 and 1 <= d_i <= 31:
                parsed_ocr_date = f"{y_i:04d}-{m_i:02d}-{d_i:02d}"
                break

    if parsed_ocr_date:
        cur_date = (structured.invoice_date or "").strip()
        if not cur_date:
            structured.invoice_date = parsed_ocr_date
        else:
            # Normalize DD/MM/YYYY -> YYYY-MM-DD, and fix single-digit year misreads like 2028 vs 2026
            m_dmy = re.match(r"^(\d{1,2})[/\-](\d{1,2})[/\-](20\d{2})$", cur_date)
            if m_dmy:
                cur_iso = f"{int(m_dmy.group(3)):04d}-{int(m_dmy.group(2)):02d}-{int(m_dmy.group(1)):02d}"
            else:
                cur_iso = cur_date
            ocr_y = int(parsed_ocr_date[:4])
            m_yr = re.match(r"^(20\d{2})-(\d{2})-(\d{2})$", cur_iso)
            if m_yr and int(m_yr.group(1)) != ocr_y and cur_iso[5:] == parsed_ocr_date[5:]:
                structured.invoice_date = parsed_ocr_date
            else:
                structured.invoice_date = cur_iso

    # 2. Missing GSTIN, receipt number, payment method
    if not structured.gstin:
        mg = _GSTIN_RE.search(ocr_text)
        if mg:
            structured.gstin = mg.group(1).upper()

    if not structured.receipt_number:
        mb = _BILL_NO_RE.search(ocr_text)
        if mb:
            structured.receipt_number = mb.group(1).strip()

    if not structured.payment_method:
        low_ocr = ocr_text.lower()
        if "upi" in low_ocr or "gpay" in low_ocr or "phonepe" in low_ocr or "paytm" in low_ocr:
            structured.payment_method = "UPI"
        elif "credit card" in low_ocr or "debit card" in low_ocr or "visa" in low_ocr or "mastercard" in low_ocr or "diners" in low_ocr:
            structured.payment_method = "Card"
        elif re.search(r"\bcash\b", low_ocr):
            structured.payment_method = "Cash"

    # 2b. Rounding / Round-off recovery (do not confuse Rounding with Discount)
    m_round = _ROUND_OFF_RE.search(ocr_text)
    if m_round:
        try:
            r_val = float(m_round.group(1).replace(" ", ""))
            if abs(r_val) <= 5.0:
                if structured.round_off is None:
                    structured.round_off = r_val
                has_discount_word = bool(re.search(r"\b(?:discount|coupon|promo|savings)\b", ocr_text, re.IGNORECASE))
                if not has_discount_word:
                    if structured.discounts:
                        structured.discounts = [
                            d for d in structured.discounts
                            if abs(float(d.amount or 0.0) - abs(r_val)) > 0.02
                        ]
                    if structured.discount_total is not None and abs(float(structured.discount_total) - abs(r_val)) <= 0.02:
                        structured.discount_total = None
        except ValueError:
            pass

    # 3. GST breakup summary fallback (e.g. Indian retail `T: taxable cgst sgst total` or separate CGST/SGST lines)
    if structured.cgst is None and structured.sgst is None and not (structured.tax_total and structured.tax_total > 0):
        mgst = _GST_SUMMARY_ROW_RE.search(ocr_text)
        if mgst:
            structured.cgst = float(mgst.group(1))
            structured.sgst = float(mgst.group(2))

    if structured.cgst is None and structured.sgst is None:
        m_cgst = _OCR_CGST_LINE_RE.search(ocr_text)
        m_sgst = _OCR_SGST_LINE_RE.search(ocr_text)
        if m_cgst and m_sgst:
            c_val = float(m_cgst.group(1))
            s_val = float(m_sgst.group(1))
            if (structured.bill_total is None or (c_val + s_val) < float(structured.bill_total) * 0.4):
                structured.cgst = c_val
                structured.sgst = s_val
                # If Vision only captured one half (e.g. 1.31 instead of 2.62), fix tax_total
                if structured.tax_total is not None and abs(float(structured.tax_total) - c_val) <= 0.05 and c_val > 0 and s_val > 0:
                    structured.tax_total = round(c_val + s_val, 2)

    # 3b. Recover packaging, platform, handling, and non-FREE delivery fees from OCR lines if Vision missed them
    for raw_line in ocr_text.splitlines():
        clean_ln = re.sub(r"\s+", " ", raw_line).strip()
        if not clean_ln or re.search(r"\bfree\b", clean_ln, re.IGNORECASE):
            continue
        for attr_name, fee_pat in _OCR_FEE_LINE_PATTERNS:
            m_fee = fee_pat.search(clean_ln)
            if not m_fee:
                continue
            tail_txt = clean_ln[m_fee.end():]
            nums = re.findall(r"(?:₹|rs\.?|inr)?\s*(\d+(?:\.\d{1,2})?)", tail_txt, re.IGNORECASE)
            if nums:
                val = float(nums[-1])
                cur = getattr(structured, attr_name, None)
                if val > 0 and (cur is None or float(cur) == 0.0) and (structured.bill_total is None or val <= float(structured.bill_total)):
                    setattr(structured, attr_name, val)

    # 4. Line-item qty / unit / unit_price / self-consistent qty*rate verification
    rate_before_qty = bool(re.search(r"\b(?:price|rate)\b.*\bqty\b", ocr_text, re.IGNORECASE))
    ocr_rows: List[Tuple[str, float, Optional[str], float, float]] = []
    for raw_line in ocr_text.splitlines():
        clean_ln = re.sub(r"\s+", " ", raw_line).strip()
        parsed_row = _extract_ocr_item_row(clean_ln, rate_before_qty=rate_before_qty)
        if parsed_row:
            ocr_rows.append(parsed_row)

    for itm in structured.items or []:
        best_row = None
        best_score = 0.0
        for row in ocr_rows:
            sc = _desc_token_similarity(itm.name, row[0])
            if sc > best_score:
                best_score = sc
                best_row = row
        if not best_row or best_score < 0.4:
            continue
        _, q_ocr, u_ocr, r_ocr, a_ocr = best_row
        if u_ocr in ("g", "ml") and abs(((q_ocr / 1000.0) * r_ocr) - a_ocr) <= 0.15:
            expected_amt = round((q_ocr / 1000.0) * r_ocr, 2)
        else:
            expected_amt = round(q_ocr * r_ocr, 2)
        ocr_math_ok = abs(expected_amt - a_ocr) <= 0.15
        vision_matches_qr = abs(expected_amt - float(itm.price)) <= 0.15
        vision_swapped_rate = (
            ocr_math_ok
            and abs(float(itm.price) - r_ocr) <= 0.15
            and abs(float(itm.qty) - 1.0) <= 1e-4
            and abs(q_ocr - 1.0) > 1e-4
        )

        if vision_matches_qr:
            # Vision price is confirmed by OCR's qty * rate (even if OCR misread `a_ocr` like 82 vs 62)
            qty_disagrees = abs(float(itm.qty) - q_ocr) > 1e-4 and (
                abs(float(itm.qty) - 1.0) <= 1e-4
                or abs(float(itm.qty) - float(itm.price)) <= 0.15
                or (itm.unit_price is not None and abs((float(itm.qty) * float(itm.unit_price)) - float(itm.price)) > 0.5)
            )
            if qty_disagrees:
                itm.qty = q_ocr
                itm.unit_price = r_ocr
                if (itm.unit or "pcs").strip().lower() == "kg" and abs(q_ocr - round(q_ocr)) <= 1e-4 and not u_ocr:
                    itm.unit = "pcs"
            if itm.unit_price is None:
                itm.unit_price = r_ocr
        elif vision_swapped_rate or (
            ocr_math_ok
            and (
                abs(float(itm.price) - a_ocr) <= 5.0
                or (abs(itm.qty - 1.0) <= 1e-4 and abs(q_ocr - 1.0) > 1e-4 and abs(float(itm.price) - a_ocr) <= 0.15)
            )
        ):
            # OCR row passes qty * rate == amt while Vision swapped rate into price, drifted by a digit, or defaulted qty=1.0
            itm.price = a_ocr
            if abs(itm.qty - 1.0) <= 1e-4 or abs(q_ocr - 1.0) > 1e-4:
                itm.qty = q_ocr
            if itm.unit_price is None or abs(float(itm.unit_price) - a_ocr) <= 0.15 or vision_swapped_rate:
                itm.unit_price = r_ocr
            if itm.tax is not None and abs(float(itm.tax) - a_ocr) <= 0.15:
                itm.tax = None

        if u_ocr and (itm.unit or "pcs").strip().lower() == "pcs" and abs(float(itm.qty) - q_ocr) <= 1e-4:
            itm.unit = u_ocr

        # Fractional scale weights (e.g. 0.645, 1.980, 0.445) are weight in kg when unit defaulted to 'pcs'
        if (itm.unit or "pcs").strip().lower() == "pcs" and abs(float(itm.qty) - round(float(itm.qty))) > 1e-4:
            itm.unit = "kg"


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

            active_cats = get_active_categories()
            cats_str = ", ".join(active_cats)
            note_line = f"\nUser note: {req.user_note}" if req.user_note else ""
            prompt = (
                "Extract merchant, invoice_date, bill_total, all line items, discounts, taxes, charges, round_off, and payment_method from this receipt."
                "\nIMPORTANT line-item rules:"
                "\n- `price` MUST be the final line Amount / Item Total paid for that item (qty * unit_price after item discount), NEVER the per-kg or per-unit Price/Rate."
                "\n- Put the per-kg or per-unit rate (e.g. 1070.00/kg) in `unit_price`, and put the actual line Amount (e.g. 112.35) in `price`."
                "\n- Always extract exact `qty` and `unit` as printed (e.g. qty=0.105, unit='kg'; or qty=500, unit='g')."
                "\n- Put `Rounding` / `Round Off` (e.g. -0.05) in `round_off`, NOT in `discounts` or `discount_total`."
                "\n- Put actual GST/tax value (`Tax Val` or total CGST+SGST, e.g. 7.43) in `cgst`/`sgst`/`tax_total`, NOT `Taxable Amt`."
                "\n- Extract all non-FREE fees (`handling_charge`, `packaging_charge`, `platform_fee`, `delivery_charge`) and coupon/offer discounts into `discounts` (skip items marked FREE)."
                f"\nAssign ONE unified category to the overall bill AND to EVERY extracted item strictly from this active list: {cats_str}."
                "\nUse 'Groceries' for food staples, dry fruits, seeds, nuts, dairy, produce, and household provisions; 'Food' for restaurant/cafe/ready meals; never invent new categories, and use 'Misc' only if genuinely ambiguous."
                f"{note_line}"
            )

            if use_vision:
                # Visual inspection uses the image cleanly so noisy OCR numbers do not bias vision digits;
                # OCR findings are merged deterministically below via _merge_ocr_and_vision.
                res = self.model_adapter.chat_structured(
                    messages=[{"role": "user", "content": prompt}],
                    schema=ReceiptSchema,
                    role="vision",
                    images=target_images,
                    temperature=0.0,
                    agent_name=self.metadata.agent_id,
                    task_type="receipt_vision_extraction",
                )
                if (not res.get("ok") or res.get("structured") is None) and len(ocr_text) >= 40:
                    text_prompt = f"{prompt}\n\nOCR text:\n{ocr_text[:4500]}"
                    res = self.model_adapter.chat_structured(
                        messages=[{"role": "user", "content": text_prompt}],
                        schema=ReceiptSchema,
                        role="fast_classifier",
                        images=None,
                        temperature=0.0,
                        agent_name=self.metadata.agent_id,
                        task_type="receipt_text_extraction_fallback",
                    )
                    use_vision = False
            else:
                if ocr_text:
                    prompt = f"{prompt}\n\nOCR text:\n{ocr_text[:4500]}"
                res = self.model_adapter.chat_structured(
                    messages=[{"role": "user", "content": prompt}],
                    schema=ReceiptSchema,
                    role="fast_classifier",
                    images=None,
                    temperature=0.0,
                    agent_name=self.metadata.agent_id,
                    task_type="receipt_text_extraction",
                )

            if not res.get("ok") or res.get("structured") is None:
                return build_agent_response(
                    ok=False,
                    data=None,
                    error=res.get("error") or "Receipt extraction failed.",
                    model_used=res.get("model") or ("vision" if use_vision else "fast_classifier"),
                    confidence=0.0,
                )

            structured: ReceiptSchema = res["structured"]
            if ocr_text:
                _merge_ocr_and_vision(structured, ocr_text)
            # If tax_total was confused with taxable_amount (>40% of bill_total while item taxes are printed & smaller), recover from item taxes
            if (
                structured.bill_total is not None
                and structured.tax_total is not None
                and float(structured.tax_total) > float(structured.bill_total) * 0.4
            ):
                item_taxes = [float(i.tax) for i in (structured.items or []) if i.tax is not None and float(i.tax) >= 0]
                if item_taxes and sum(item_taxes) <= float(structured.bill_total) * 0.35:
                    structured.tax_total = round(sum(item_taxes), 2)
                elif structured.cgst is not None or structured.sgst is not None or structured.igst is not None:
                    hdr_tax = round(float(structured.cgst or 0.0) + float(structured.sgst or 0.0) + float(structured.igst or 0.0), 2)
                    if hdr_tax <= float(structured.bill_total) * 0.35:
                        structured.tax_total = hdr_tax
            # Validate extracted date and non-negative monetary totals / quantities
            if structured.invoice_date:
                cleaned_dt = str(structured.invoice_date).strip()
                if not re.match(r"^\d{4}-\d{2}-\d{2}$", cleaned_dt):
                    structured.invoice_date = None
            if structured.bill_total is not None and float(structured.bill_total) < 0:
                structured.bill_total = None
            for itm in structured.items or []:
                if itm.qty is not None and float(itm.qty) <= 0:
                    itm.qty = 1.0
                if itm.item_type == "PRODUCT" and float(itm.price) < 0:
                    itm.price = abs(float(itm.price))
                    itm.uncertain = True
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

            resolved_txn_category, _ = resolve_ai_category(structured.category)
            has_ocr = bool(ocr_text and req.ocr_result and req.ocr_result.get("ok"))
            item_source = "ocr+ai" if (has_ocr and use_vision) else ("ai_vision" if use_vision else "ocr+ai")

            items_payload = []
            for itm in structured.items:
                raw_itype = str(itm.item_type or "PRODUCT").strip()
                valid_itypes = ("PRODUCT", "FEE", "TAX", "DISCOUNT", "ADJUSTMENT")
                if raw_itype.upper() not in valid_itypes and (not itm.category or itm.category == "Misc"):
                    rescued_cat, used_fb = resolve_ai_category(raw_itype)
                    if not used_fb:
                        itm.category = rescued_cat
                    itm.item_type = "PRODUCT"
                norm = normalize_product_item(
                    raw_description=itm.name,
                    ai_category=itm.category,
                    quantity=itm.qty,
                    unit=itm.unit,
                    line_price=itm.price,
                    unit_price=itm.unit_price,
                    explicit_brand=itm.brand,
                    explicit_variant=itm.variant,
                    explicit_item_type=itm.item_type if itm.item_type in valid_itypes else None,
                    ai_normalized_name=itm.normalized_name,
                )
                item_cat, item_cat_uncertain = resolve_ai_category(norm["category"])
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
                        category=item_cat,
                        qty=norm["quantity"],
                        unit=norm["unit"],
                        normalized_quantity=norm["normalized_quantity"],
                        normalized_unit=norm["normalized_unit"],
                        unit_price=norm["unit_price"],
                        original_price=orig_price,
                        discount=item_disc,
                        tax=float(itm.tax) if getattr(itm, "tax", None) is not None else None,
                        price=norm["line_price"],
                        item_type=norm["item_type"],
                        pack_size=norm.get("pack_size") or None,
                        confidence=itm.confidence if itm.confidence is not None else float(structured.confidence),
                        uncertain=bool(getattr(itm, "uncertain", False)) or item_cat_uncertain,
                        extraction_source="ocr" if (in_ocr and not use_vision) else item_source,
                    ).model_dump()
                )

            if resolved_txn_category == "Misc" and items_payload:
                cat_spend: Dict[str, float] = {}
                for ip in items_payload:
                    if ip.get("item_type") == "PRODUCT" and ip.get("category") and ip.get("category") != "Misc":
                        c_name = str(ip["category"])
                        cat_spend[c_name] = cat_spend.get(c_name, 0.0) + float(ip.get("price") or 0.0)
                if cat_spend:
                    resolved_txn_category = max(cat_spend.items(), key=lambda kv: kv[1])[0]

            discounts_payload = [
                ExtractionDiscountData(
                    type=d.type or "invoice",
                    label=d.label or "Discount",
                    amount=round(abs(float(d.amount or 0.0)), 2),
                    allocated_to_items=bool(d.allocated_to_items),
                ).model_dump()
                for d in (getattr(structured, "discounts", None) or [])
                if float(d.amount or 0.0) > 0
                and not re.search(r"(?:saved\s+(?:rs\.?\s*)?.*on\s+mrp|mrp\s*savings|you\s*saved|total\s*savings)", str(d.label or ""), re.IGNORECASE)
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
