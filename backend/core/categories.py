"""
Centralized Three-Level Expense Classification Definitions & Validation
Single source of truth for:
- Level 1: Fixed Transaction-Level Categories (10 canonical categories)
- Level 2: Fixed Receipt Micro-Categories (10 canonical micro-categories, incl. Meat & Seafood)
- Validation & safe AI fallback helpers
"""

from typing import Tuple, List, Optional, Dict

# Level 1: Fixed Transaction-Level Categories (exact canonical spelling)
TRANSACTION_CATEGORIES: Tuple[str, ...] = (
    "Food",
    "Groceries",
    "Travel",
    "Utilities",
    "Shopping",
    "Health",
    "Entertainment",
    "Bills & Subscriptions",
    "Personal / Family",
    "Misc",
)

# Level 2: Fixed Receipt Micro-Categories (exact canonical spelling)
MICRO_CATEGORIES: Tuple[str, ...] = (
    "Dairy",
    "Fruits & Veg",
    "Meat & Seafood",
    "Snacks",
    "Pantry",
    "Bakery",
    "Fees",
    "Dining",
    "Personal Care",
    "Misc",
)

_TXN_CANONICAL_BY_LOWER: Dict[str, str] = {c.lower(): c for c in TRANSACTION_CATEGORIES}
_MICRO_CANONICAL_BY_LOWER: Dict[str, str] = {c.lower(): c for c in MICRO_CATEGORIES}

# Safe synonym aliases ONLY for AI micro-category prompt resilience (never creates new categories)
_AI_MICRO_SYNONYMS: Dict[str, str] = {
    "delivery fee": "Fees",
    "delivery fees": "Fees",
    "handling fee": "Fees",
    "convenience fee": "Fees",
    "packaging fee": "Fees",
    "tax": "Fees",
    "gst": "Fees",
    "fruits & vegetables": "Fruits & Veg",
    "fruits and vegetables": "Fruits & Veg",
    "vegetables": "Fruits & Veg",
    "fruits": "Fruits & Veg",
    "meat": "Meat & Seafood",
    "seafood": "Meat & Seafood",
    "poultry": "Meat & Seafood",
    "restaurant": "Dining",
}

# Explicit non-spend markers an LLM may emit during SMS classification
_NON_SPEND_MARKERS = {
    "not a spend / transfer",
    "not a spend",
    "transfer",
    "refund",
    "self transfer",
}


def get_transaction_categories() -> List[str]:
    """Return a copy of the 10 fixed transaction-level categories."""
    return list(TRANSACTION_CATEGORIES)


def get_micro_categories() -> List[str]:
    """Return a copy of the 10 fixed receipt micro-categories."""
    return list(MICRO_CATEGORIES)


def is_valid_transaction_category(value: Optional[str]) -> bool:
    """Return True if value exactly matches one of the 10 canonical transaction categories."""
    return isinstance(value, str) and value.strip() in TRANSACTION_CATEGORIES


def is_valid_micro_category(value: Optional[str]) -> bool:
    """Return True if value exactly matches one of the 10 canonical micro-categories."""
    return isinstance(value, str) and value.strip() in MICRO_CATEGORIES


def validate_transaction_category_strict(value: Optional[str]) -> str:
    """
    Strictly validate a manual/user/rule/budget transaction category.
    Preserves exact canonical spelling; rejects unknown or micro-category values.
    """
    if not isinstance(value, str) or not value.strip():
        raise ValueError(
            f"Transaction category is required. Allowed categories: {', '.join(TRANSACTION_CATEGORIES)}"
        )
    cleaned = value.strip()
    if cleaned not in TRANSACTION_CATEGORIES:
        # Check if someone passed a case variant to provide a clearer error
        canonical = _TXN_CANONICAL_BY_LOWER.get(cleaned.lower())
        if canonical:
            return canonical
        raise ValueError(
            f"Invalid transaction category '{cleaned}'. Allowed categories: {', '.join(TRANSACTION_CATEGORIES)}"
        )
    return cleaned


def validate_micro_category_strict(value: Optional[str]) -> str:
    """
    Strictly validate a receipt micro-category.
    Never allows transaction-level categories (unless coincidentally 'Misc').
    """
    if not isinstance(value, str) or not value.strip():
        raise ValueError(
            f"Micro-category is required. Allowed micro-categories: {', '.join(MICRO_CATEGORIES)}"
        )
    cleaned = value.strip()
    if cleaned not in MICRO_CATEGORIES:
        canonical = _MICRO_CANONICAL_BY_LOWER.get(cleaned.lower())
        if canonical:
            return canonical
        raise ValueError(
            f"Invalid micro-category '{cleaned}'. Allowed micro-categories: {', '.join(MICRO_CATEGORIES)}"
        )
    return cleaned


def resolve_ai_transaction_category(value: Optional[str]) -> Tuple[str, bool]:
    """
    Resolve an AI-generated transaction category safely.
    Returns (canonical_category, fell_back_to_misc).
    Unknown, empty, or micro-category-only values safely fall back to 'Misc'.
    """
    if not isinstance(value, str) or not value.strip():
        return "Misc", True
    cleaned = value.strip()
    if cleaned in TRANSACTION_CATEGORIES:
        return cleaned, False
    canonical = _TXN_CANONICAL_BY_LOWER.get(cleaned.lower())
    if canonical:
        return canonical, False
    # Never allow micro-categories or invented categories as transaction categories
    return "Misc", True


def is_non_spend_category_marker(value: Optional[str]) -> bool:
    """Detect whether an AI model returned a transfer/non-spend marker string."""
    if not isinstance(value, str):
        return False
    return value.strip().lower() in _NON_SPEND_MARKERS


def resolve_ai_micro_category(value: Optional[str]) -> Tuple[str, bool]:
    """
    Resolve an AI-generated receipt micro-category safely.
    Returns (canonical_micro_category, fell_back_to_misc).
    Unknown values or transaction-level-only categories fall back to 'Misc'.
    """
    if not isinstance(value, str) or not value.strip():
        return "Misc", True
    cleaned = value.strip()
    if cleaned in MICRO_CATEGORIES:
        return cleaned, False
    lowered = cleaned.lower()
    if lowered in _MICRO_CANONICAL_BY_LOWER:
        return _MICRO_CANONICAL_BY_LOWER[lowered], False
    if lowered in _AI_MICRO_SYNONYMS:
        return _AI_MICRO_SYNONYMS[lowered], False
    return "Misc", True
