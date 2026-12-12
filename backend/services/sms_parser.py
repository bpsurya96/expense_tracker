"""
Deterministic Indian Bank SMS Parser
Supports Axis Bank, IDFC FIRST Bank, HDFC Bank, IndusInd Bank, and ICICI Bank.
Extracts:
- bank_name
- transaction_amount (strictly ignoring Avl Bal / Available Limit / Credit Limit false positives)
- transaction_date (YYYY-MM-DD)
- transaction_time (HH:MM)
- merchant_or_beneficiary
- masked_account_or_card
- transaction_type (UPI, CARD, ATM, NETBANKING, REFUND, CC_BILL, TRANSFER)
- is_spend
- category_hint
- original_sms

AI fallback is invoked ONLY for unknown or ambiguous formats, and AI is never allowed
to invent a merchant or transaction amount.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Dict, Optional, Tuple

from analytics.merchant_normalizer import clean_merchant_name

# Balance & credit-limit phrases that must NEVER be parsed as transaction amounts
_BALANCE_OR_LIMIT_TAIL_RE = re.compile(
    r"(?:"
    r"(?:avl\.?|avail(?:able)?|clear|rem(?:aining)?|closing|total|current|net)\s*"
    r"(?:bal(?:ance)?|l(?:imi)?t|credit\s*limit|cr\.?\s*limit)"
    r"|credit\s*limit"
    r"|bal(?:ance)?\s*(?:is|:)"
    r"|lmt\s*(?:is|:)"
    r")"
    r"\s*(?:is|:|=|-)?\s*(?:rs\.?|inr|₹)?\s*[0-9,]+(?:\.[0-9]{1,2})?",
    re.IGNORECASE,
)

# OTP / declined / failed / pure-balance-inquiry non-transaction SMS patterns
_NON_TXN_ALERT_RE = re.compile(
    r"\b(?:otp|one\s+time\s+password|cvv|declined|failed|unsuccessful|verification\s+code|do\s+not\s+share)\b",
    re.IGNORECASE,
)

_TXN_VERB_RE = re.compile(
    r"\b(?:spent|debited|paid|withdrawn|charged|purchase|txn|transaction|sent|transferred|credited|refunded|received)\b",
    re.IGNORECASE,
)

_CREDIT_OR_NON_SPEND_RE = re.compile(
    r"\b(?:credited\s+to|received\s+in|refund(?:ed)?|reversed|cashback\s+credited|credit\s+card\s+(?:bill\s+)?payment\s+received|payment\s+towards\s+credit\s+card|own\s+a/c|self\s+transfer)\b",
    re.IGNORECASE,
)

_BANK_PATTERNS = [
    ("IDFC FIRST Bank", re.compile(r"\bidfc\s*first(?:\s*bank)?\b|\bidfc\b", re.IGNORECASE)),
    ("Axis Bank", re.compile(r"\baxis\s*bank\b|\baxis\b", re.IGNORECASE)),
    ("HDFC Bank", re.compile(r"\bhdfc\s*bank\b|\bhdfc\b", re.IGNORECASE)),
    ("IndusInd Bank", re.compile(r"\bindusind(?:\s*bank)?\b", re.IGNORECASE)),
    ("ICICI Bank", re.compile(r"\bicici\s*bank\b|\bicici\b", re.IGNORECASE)),
]

_MASKED_REF_RE = re.compile(
    r"(?:(?:a/c|acct|account|card(?:\s*no\.?)?|credit\s*card|debit\s*card)\s*(?:no\.?\s*)?(?:ending\s*(?:with|in)?\s*)?)?"
    r"([Xx*]{2,12}\s*\d{3,4}|(?<=ending\s)\d{4}|(?<=ending\swith\s)\d{4})",
    re.IGNORECASE,
)


def normalize_masked_account(raw_ref: Optional[str]) -> Optional[str]:
    """Normalize account/card masks like 'XXXXXXXX6705' or '4725' -> 'XX6705' / 'XX4725' (keeping 3-digit masks like 'XX749')."""
    if not raw_ref:
        return None
    cleaned = re.sub(r"\s+", "", str(raw_ref)).upper()
    if not cleaned:
        return None
    m_digits = re.search(r"(\d{3,4})$", cleaned)
    if m_digits:
        return f"XX{m_digits.group(1)}"
    return cleaned


def normalize_payment_mode(mode: Optional[str]) -> str:
    low = (mode or "UPI").strip().lower()
    if low in ("card", "credit card", "debit card", "credit", "debit"):
        return "Card"
    if low in ("upi",):
        return "UPI"
    if low in ("netbanking", "net banking", "imps", "neft", "rtgs", "bank transfer"):
        return "NetBanking"
    if low in ("cash",):
        return "Cash"
    if low in ("wallet",):
        return "Wallet"
    return (mode or "UPI").strip() or "UPI"


def resolve_payment_account(
    payment_mode: Optional[str],
    bank_name: Optional[str],
    masked_account: Optional[str],
) -> Tuple[str, str, str]:
    """
    Returns (account_key, account_label, normalized_payment_mode) for consistent grouping & filtering.
    Example labels: 'HDFC Bank ••4725', 'Axis Bank ••7785', 'ICICI Bank ••749', 'UPI ••6705', 'UPI (Unlinked)'.
    """
    mode = normalize_payment_mode(payment_mode)
    bank = (bank_name or "").strip()
    mask = normalize_masked_account(masked_account)
    key = f"{mode}|{bank}|{mask or 'Unlinked'}"
    digits = mask[2:] if (mask and mask.startswith("XX")) else mask

    if bank and digits:
        label = f"{bank} ••{digits}"
    elif bank:
        label = f"{bank} ({mode})"
    elif digits:
        label = f"{mode} ••{digits}"
    else:
        label = f"{mode} (Unlinked / Manual)"
    return key, label, mode

_AMOUNT_ACTION_RE = re.compile(
    r"(?:spent|debited(?:\s+(?:by|for|with))?|paid|txn\s+(?:of|for)|purchase\s+of|charged|withdrawn|sent|transferred|credited(?:\s+(?:by|with))?)"
    r"\s*(?:rs\.?|inr|₹)?\s*([0-9,]+(?:\.[0-9]{1,2})?)",
    re.IGNORECASE,
)

_AMOUNT_CURRENCY_RE = re.compile(
    r"(?:rs\.?|inr|₹)\s*([0-9,]+(?:\.[0-9]{1,2})?)",
    re.IGNORECASE,
)

_DATE_RE = re.compile(
    r"\b(\d{4}-\d{2}-\d{2}|\d{1,2}[-/][A-Za-z]{3}[-/]\d{2,4}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4})\b"
)

_TIME_RE = re.compile(
    r"\b(\d{1,2}:\d{2}(?::\d{2})?(?:\s*(?:AM|PM|am|pm))?)\b"
)

_MERCHANT_CATEGORY_KEYWORDS = {
    "Groceries": ("blinkit", "zepto", "bigbasket", "instamart", "dmart", "d-mart", "more retail", "reliance fresh", "spencer", "jiomart", "milk"),
    "Food": ("swiggy", "zomato", "starbucks", "mcdonald", "kfc", "domino", "pizza", "burger", "cafe", "restaurant", "bakery", "biryani", "eatclub"),
    "Travel": ("uber", "ola", "rapido", "metro", "irctc", "indigo", "air india", "makemytrip", "goibibo", "redbus", "petrol", "fuel", "hpcl", "bpcl", "iocl", "fastag", "toll"),
    "Shopping": ("amazon", "flipkart", "myntra", "ajio", "nykaa", "meesho", "decathlon", "croma", "reliance digital", "ikea"),
    "Utilities": ("bescom", "tata power", "adani", "electricity", "water", "gas", "airtel", "jio", "vi ", "vodafone", "broadband", "act fibernet", "recharge"),
    "Health": ("apollo", "pharmeasy", "1mg", "netmeds", "medplus", "hospital", "clinic", "pharmacy", "diagnostic", "lab"),
    "Entertainment": ("bookmyshow", "pvr", "inox", "netflix", "spotify", "prime video", "hotstar", "youtube", "steam"),
    "Bills & Subscriptions": ("cred", "rent", "insurance", "lic", "emi", "subscription", "icloud", "google one"),
}


def _parse_date_normalized(raw_date: str) -> Optional[str]:
    clean = raw_date.strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d-%m-%y", "%d/%m/%y", "%d-%b-%Y", "%d-%b-%y", "%d/%b/%Y", "%d/%b/%y"):
        try:
            return datetime.strptime(clean, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def _parse_time_normalized(raw_time: str) -> Optional[str]:
    clean = raw_time.strip().upper()
    for fmt in ("%I:%M:%S %p", "%I:%M %p", "%I:%M%p", "%H:%M:%S", "%H:%M"):
        try:
            return datetime.strptime(clean, fmt).strftime("%H:%M")
        except ValueError:
            continue
    return None


def _detect_bank(text: str) -> Optional[str]:
    for name, pat in _BANK_PATTERNS:
        if pat.search(text):
            return name
    return None


def _detect_masked_account(text: str) -> Optional[str]:
    # Try explicit card/account ref patterns first
    m_explicit = re.search(
        r"(?:a/c|acct|account|card(?:\s*no\.?)?)\s*(?:no\.?\s*)?(?:ending\s*(?:with|in)?\s*)?([Xx*]{2,12}\s*\d{3,4}|\d{4})",
        text,
        re.IGNORECASE,
    )
    if m_explicit:
        return normalize_masked_account(m_explicit.group(1))
    m_any = _MASKED_REF_RE.search(text)
    if m_any:
        return normalize_masked_account(m_any.group(1))
    return None


def _detect_txn_type(text: str, is_credit_or_refund: bool) -> Tuple[str, str]:
    """Returns (txn_type, payment_mode)."""
    low = text.lower()
    if "credit card" in low and ("payment" in low or "bill" in low) and is_credit_or_refund:
        return "CC_BILL", "Card"
    if is_credit_or_refund and "refund" in low:
        return "REFUND", "UPI" if ("upi" in low or "@" in low) else "Card"
    if is_credit_or_refund:
        return "CREDIT", "UPI" if ("upi" in low or "@" in low) else "NetBanking"
    if "atm" in low or "withdrawn" in low:
        return "ATM_WITHDRAWAL", "Card"
    if "upi" in low or "vpa" in low or "@" in low:
        return "UPI", "UPI"
    if "credit card" in low or "debit card" in low or "card" in low or "pos" in low:
        return "CARD", "Card"
    if "imps" in low or "neft" in low or "rtgs" in low or "netbanking" in low:
        return "NETBANKING", "NetBanking"
    return "DEBIT", "UPI"


def _strip_merchant_noise(raw: str) -> str:
    txt = re.sub(r"\s+", " ", (raw or "").strip())
    # Cut off common SMS tails
    txt = re.split(
        r"\b(?:on\s+\d{1,2}[-/]|at\s+\d{1,2}:\d{2}|avl\.?\s*bal|avail(?:able)?\s*(?:bal|lmt|limit)|not\s+you|sms\s+block|call\s+\d|upi\s*ref|ref\s*(?:no)?\b|if\s+not\s+done)",
        txt,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0]
    txt = re.sub(r"^(?:to|at|towards|for|vpa|info[:\s]*|merchant[:\s]*)\s*", "", txt, flags=re.IGNORECASE)
    txt = txt.strip(" .,:;-/|")
    # If UPI/P2M/<ref>/<Merchant> format, pick the last meaningful segment
    if "/" in txt:
        parts = [p.strip() for p in txt.split("/") if p.strip() and not p.strip().isdigit()]
        # Skip technical prefixes like UPI, P2M, P2A, IMPS
        non_tech = [p for p in parts if p.upper() not in ("UPI", "P2M", "P2A", "IMPS", "NEFT", "POS", "ECOM")]
        if non_tech:
            txt = non_tech[-1]
    if ":" in txt and txt.lower().startswith("upi:"):
        parts = [p.strip() for p in txt.split(":") if p.strip() and not p.strip().isdigit()]
        if parts:
            txt = parts[-1]
    # Strip trailing date/time tokens if still attached
    txt = re.sub(r"\s+\d{1,2}[-/][A-Za-z0-9]{2,3}[-/]\d{2,4}.*$", "", txt).strip(" .,:;-")
    if "@" in txt:
        handle = txt.split("@", 1)[0].strip()
        if handle and not handle.isdigit():
            txt = handle.replace(".", " ").replace("-", " ")
    cleaned = clean_merchant_name(txt) or txt
    cleaned = cleaned.strip()
    if cleaned.isupper() and len(cleaned) > 3:
        cleaned = cleaned.title()
    return cleaned


def _extract_merchant(text: str) -> Optional[str]:
    patterns = [
        # Axis/HDFC/ICICI/IDFC Card: "spent INR 450 at Swiggy on 20-11-26"
        re.compile(r"\bat\s+([A-Za-z0-9&'._\-/*\s]{2,50}?)(?=\s+(?:on|at\s+\d|avl|avail|not\s+you|ref|upi)|[.,;]|$)", re.IGNORECASE),
        # Info: UPI/P2M/12345/ZEPTO or Info: AMAZON
        re.compile(r"\bInfo\s*:\s*([A-Za-z0-9&'._\-/@:\s]{2,60}?)(?=\s+(?:Avl|Avail|Bal|Not\s+you)|[.;]|$)", re.IGNORECASE),
        # UPI paid/sent/debited ... to <Merchant>
        re.compile(r"\b(?:paid\s+to|sent\s+to|transfer(?:red)?\s+to|towards|to)\s+([A-Za-z0-9&'._\-/@\s]{2,50}?)(?=\s+(?:on|via|from|ref|upi|avl|avail|if\s+not)|[.,;]|$)", re.IGNORECASE),
        # HDFC "To ZEPTO On 21/11/26"
        re.compile(r"\bTo\s+([A-Za-z0-9&'._\-/\s]{2,45}?)\s+On\s+\d", re.IGNORECASE),
    ]
    for pat in patterns:
        m = pat.search(text)
        if m:
            candidate = _strip_merchant_noise(m.group(1))
            if candidate and len(candidate) >= 2 and not candidate.isdigit():
                # Reject generic words
                if candidate.lower() not in ("your account", "account", "a/c", "card", "upi", "bank"):
                    return candidate
    return None


def infer_category_from_merchant(merchant: Optional[str], sms_text: str) -> str:
    haystack = f"{merchant or ''} {sms_text}".lower()
    for cat, kws in _MERCHANT_CATEGORY_KEYWORDS.items():
        if any(kw in haystack for kw in kws):
            return cat
    return "Misc"


def parse_bank_sms(
    raw_sms: str,
    fallback_amount: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Deterministically parse Indian bank SMS messages from Axis, IDFC FIRST, HDFC,
    IndusInd, ICICI, and generic UPI/Card templates.
    Guarantees available balance and credit limit numbers are NEVER extracted as transaction amounts.
    """
    text = (raw_sms or "").strip()
    if not text:
        return {
            "parsed_ok": False,
            "needs_ai_fallback": True,
            "original_sms": raw_sms or "",
            "bank_name": None,
            "amount": None,
            "transaction_date": None,
            "transaction_time": None,
            "merchant": None,
            "masked_account": None,
            "transaction_type": "UNKNOWN",
            "payment_mode": "UPI",
            "is_spend": True,
            "category_hint": "Misc",
            "confidence": 0.0,
        }

    bank_name = _detect_bank(text)
    masked_account = _detect_masked_account(text)

    # Mask out available balance and credit limit phrases BEFORE amount extraction
    txn_segment = _BALANCE_OR_LIMIT_TAIL_RE.sub(" <BAL_MASKED> ", text)

    # Check if this is an OTP/declined or pure balance alert with no transaction verb
    has_non_txn = bool(_NON_TXN_ALERT_RE.search(text))
    has_txn_verb = bool(_TXN_VERB_RE.search(text))

    amount: Optional[float] = None
    if not has_non_txn:
        m_act = _AMOUNT_ACTION_RE.search(txn_segment)
        if m_act:
            amount = float(m_act.group(1).replace(",", ""))
        elif has_txn_verb:
            m_cur = _AMOUNT_CURRENCY_RE.search(txn_segment)
            if m_cur:
                amount = float(m_cur.group(1).replace(",", ""))

    if amount is None and fallback_amount is not None and float(fallback_amount) > 0 and has_txn_verb and not has_non_txn:
        amount = float(fallback_amount)

    # Date & Time (strip matched date before scanning time so YYYY-MM-DD:HH:MM doesn't confuse DD:HH)
    txn_date: Optional[str] = None
    time_scan_text = text
    m_dt = _DATE_RE.search(text)
    if m_dt:
        txn_date = _parse_date_normalized(m_dt.group(1))
        time_scan_text = text[:m_dt.start()] + " " + text[m_dt.end():]

    txn_time: Optional[str] = None
    m_tm = _TIME_RE.search(time_scan_text)
    if m_tm:
        txn_time = _parse_time_normalized(m_tm.group(1))

    is_debit_then_credited = bool(
        re.search(r"\b(?:debited|spent|paid)\b.*?\band\s+credited\s+to\b", text, re.IGNORECASE)
    )
    is_credit_or_non_spend = bool(_CREDIT_OR_NON_SPEND_RE.search(text)) and not is_debit_then_credited
    txn_type, payment_mode = _detect_txn_type(text, is_credit_or_non_spend)
    is_spend = (not is_credit_or_non_spend) and (not has_non_txn) and (txn_type not in ("REFUND", "CC_BILL", "CREDIT"))

    merchant = _extract_merchant(text)
    category_hint = infer_category_from_merchant(merchant, text)

    # Decide if deterministic parsing is sufficient or AI fallback is needed
    deterministic_complete = bool(
        not has_non_txn
        and amount is not None
        and amount > 0
        and (merchant is not None or not is_spend)
    )
    confidence = 0.0
    if deterministic_complete and bank_name:
        confidence = 0.92 if category_hint != "Misc" else 0.85
    elif deterministic_complete:
        confidence = 0.82
    elif amount is not None:
        confidence = 0.55

    return {
        "parsed_ok": deterministic_complete,
        "needs_ai_fallback": not deterministic_complete or (is_spend and category_hint == "Misc"),
        "original_sms": text,
        "bank_name": bank_name,
        "amount": round(amount, 2) if amount is not None else None,
        "transaction_date": txn_date,
        "transaction_time": txn_time,
        "merchant": merchant,
        "masked_account": masked_account,
        "transaction_type": txn_type,
        "payment_mode": payment_mode,
        "is_spend": is_spend,
        "category_hint": category_hint,
        "confidence": confidence,
    }
