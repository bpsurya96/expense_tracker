"""
Merchant Normalizer & Alias Matcher
Provides consistent, case-insensitive, noise-tolerant merchant matching and normalization.
"""

import re
from typing import List, Tuple, Dict, Any, Optional

# Standard suffixes to strip when normalizing merchant names
COMMON_SUFFIXES = [
    r"\bpvt\.?\s*ltd\.?\b",
    r"\bprivate\s+limited\b",
    r"\bltd\.?\b",
    r"\blimited\b",
    r"\bindia\b",
    r"\bpay\s+india\s+privatet?\b",
    r"\bpay\b",
    r"\bcommerce\b",
    r"\bquick\b",
    r"\bonline\b",
    r"\bretail\b",
    r"\bservices\b",
    r"\bstore\b",
    r"\bmarket\b",
    r"\btechnologies\b"
]

# Canonical Merchant Aliases
MERCHANT_ALIASES = {
    "blinkit": ["blinkit", "grofers", "blinkit commerce", "blinkit ltd", "blinkit quick"],
    "zepto": ["zepto", "zepto quick", "zeptonow", "kiranakart"],
    "swiggy": ["swiggy", "swiggy instamart", "swiggy delivery", "swiggy food", "swiggy dineout"],
    "instamart": ["instamart", "swiggy instamart"],
    "zomato": ["zomato", "zomato limited", "zomato gold", "zomato feeding"],
    "amazon": ["amazon", "amazon pay", "amazon pay india privatet", "amazon.in", "amazon seller", "amazon marketplace"],
    "flipkart": ["flipkart", "flipkart internet", "flipkart payments"],
    "uber": ["uber", "uber india", "uber trip", "uber bv"],
    "ola": ["ola", "ola cabs", "ani technologies"],
    "bigbasket": ["bigbasket", "supermarket grocery", "bb daily", "bb instant"],
    "starbucks": ["starbucks", "tata starbucks", "starbucks coffee"],
    "mcdonalds": ["mcdonalds", "mcdonald's", "hardcastle restaurants"],
    "kfc": ["kfc", "yum restaurants", "devyani international"],
    "dominos": ["dominos", "domino's", "jubilant foodworks"],
}

def clean_merchant_name(name: str) -> str:
    """Cleans punctuation, casing, and corporate suffixes for consistent display."""
    if not name:
        return ""
    cleaned = name.strip()
    # Normalize excessive spaces
    cleaned = re.sub(r"\s+", " ", cleaned)
    # Strip common suffixes case-insensitively
    for pat in COMMON_SUFFIXES:
        cleaned = re.sub(pat, "", cleaned, flags=re.IGNORECASE).strip()
    return cleaned.strip()

def get_canonical_merchant(term: str) -> str:
    """Finds canonical key if the term belongs to a known alias group."""
    lowered = clean_merchant_name(term).lower()
    for canon, aliases in MERCHANT_ALIASES.items():
        if lowered == canon or any(lowered == a.lower() or a.lower() in lowered for a in aliases):
            return canon
    return lowered

def get_merchant_patterns(term: str) -> List[str]:
    """
    Returns search patterns for the given merchant term to ensure
    case-insensitive matching across variations (e.g. 'Blinkit', 'BLINKIT', 'Blinkit Ltd').
    """
    canon = get_canonical_merchant(term)
    patterns = set()
    cleaned = clean_merchant_name(term).strip().lower()
    if cleaned:
        patterns.add(cleaned)
    if canon in MERCHANT_ALIASES:
        for a in MERCHANT_ALIASES[canon]:
            patterns.add(a.lower())
    else:
        patterns.add(term.strip().lower())
    return sorted(list(patterns), key=lambda x: -len(x))

def build_sql_merchant_filter(
    term: str,
    column_name: str = "merchant",
    param_prefix: str = "merch"
) -> Tuple[str, Dict[str, Any]]:
    """
    Generates a robust, parameterized SQL WHERE clause condition for matching merchants.
    Uses COLLATE NOCASE and LIKE for suffix/prefix variations.
    """
    cleaned = clean_merchant_name(term).strip()
    if not cleaned:
        return f"{column_name} IS NOT NULL", {}

    patterns = get_merchant_patterns(cleaned)
    conditions = []
    params: Dict[str, Any] = {}

    # Exact case-insensitive match on canonical / clean name
    exact_param = f"{param_prefix}_exact"
    conditions.append(f"{column_name} COLLATE NOCASE = :{exact_param}")
    params[exact_param] = cleaned

    # Substring / pattern matches
    for i, p in enumerate(patterns[:4]):
        p_name = f"{param_prefix}_pat_{i}"
        conditions.append(f"{column_name} LIKE :{p_name}")
        params[p_name] = f"%{p}%"

    clause = f"({' OR '.join(conditions)})"
    return clause, params

def matches_merchant(query_term: str, candidate: str) -> bool:
    """In-memory case-insensitive and alias-aware matcher."""
    if not query_term or not candidate:
        return False
    q_canon = get_canonical_merchant(query_term)
    c_canon = get_canonical_merchant(candidate)
    if q_canon == c_canon:
        return True
    q_clean = clean_merchant_name(query_term).lower()
    c_clean = clean_merchant_name(candidate).lower()
    return q_clean in c_clean or c_clean in q_clean
