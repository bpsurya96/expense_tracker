"""
Product Name Normalizer, Unit Standardizer, and Variant-Preserving Classifier
Normalizes noisy receipt descriptions into clean canonical product names while
strictly preserving meaningful distinctions (variants) and audit trails.
"""

import re
from typing import Dict, Any, List, Optional, Tuple

from backend.core.categories import resolve_ai_category

# Known brands stripped into the `brand` field when present in receipt descriptions
KNOWN_BRANDS = [
    "mother dairy",
    "country delight",
    "milky mist",
    "india gate",
    "surf excel",
    "24 mantra",
    "organic tattva",
    "id fresh",
    "amul",
    "nandini",
    "aavin",
    "heritage",
    "britannia",
    "parle",
    "sunfeast",
    "lay's",
    "lays",
    "kurkure",
    "haldiram's",
    "haldirams",
    "haldiram",
    "bikano",
    "aashirvaad",
    "fortune",
    "saffola",
    "tata",
    "daawat",
    "kohinoor",
    "licious",
    "freshtohome",
    "nestle",
    "maggi",
    "kissan",
    "dettol",
    "dove",
    "colgate",
    "nivea",
    "cadbury",
    "oreo",
    "mtr",
    "everest",
    "mdh",
    "epigamia",
    "yakult",
    "itc",
    "godrej",
    "patanjali",
    "dabur",
    "himalaya",
    "pepsi",
    "coca cola",
    "coke",
    "sprite",
    "tropicana",
    "real",
]

# Brand sub-line / product-line words stripped only after extracting brand (e.g. Amul Taaza -> Toned Milk)
_BRAND_SUBLINE_MAP = {
    "taaza": "toned",
    "gold": "full cream",
    "shakti": "standardized",
}

# Meaningful variant keywords that MUST NEVER be stripped or merged away
VARIANT_TOKENS = {
    "full cream": "Full Cream",
    "double toned": "Double Toned",
    "toned": "Toned",
    "skimmed": "Skimmed",
    "standardized": "Standardized",
    "a2": "A2",
    "cow": "Cow",
    "buffalo": "Buffalo",
    "soy": "Soy",
    "almond": "Almond",
    "oat": "Oat",
    "brown": "Brown",
    "country": "Country",
    "desi": "Country",
    "organic": "Organic",
    "free range": "Free Range",
    "breast": "Breast",
    "boneless": "Boneless",
    "whole": "Whole",
    "drumstick": "Drumstick",
    "thigh": "Thigh",
    "wings": "Wings",
    "keema": "Keema",
    "mince": "Mince",
    "curry cut": "Curry Cut",
    "basmati": "Basmati",
    "sona masoori": "Sona Masoori",
    "idli": "Idli",
    "multigrain": "Multigrain",
    "whole wheat": "Whole Wheat",
    "olive": "Olive",
    "mustard": "Mustard",
    "coconut": "Coconut",
    "sunflower": "Sunflower",
    "groundnut": "Groundnut",
    "sesame": "Sesame",
    "unsalted": "Unsalted",
    "salted": "Salted",
    "green": "Green",
    "dark": "Dark",
}

# Abbreviation / synonym normalization on individual tokens
_TOKEN_SYNONYMS = {
    "chkn": "chicken",
    "chk": "chicken",
    "tom": "tomato",
    "tomatoes": "tomato",
    "onions": "onion",
    "potatoes": "potato",
    "apples": "apple",
    "bananas": "banana",
    "oranges": "orange",
    "carrots": "carrot",
    "egg": "eggs",
    "dahi": "curd",
    "atta": "wheat flour",
    "biscuit": "biscuits",
    "chip": "chips",
    "prawns": "prawns",
    "prawn": "prawns",
    "shrimp": "prawns",
    "mutton": "mutton",
    "goat": "mutton",
    "mtn": "mutton",
    "chilli": "chilli",
    "mirchi": "chilli",
}

# Multi-word canonical product mappings (checked on lowered cleaned name)
_CANONICAL_PRODUCT_PHRASES = {
    "potato chips": "Potato Chips",
    "wheat flour": "Wheat Flour",
    "whole wheat flour": "Whole Wheat Flour",
    "cooking oil": "Cooking Oil",
    "olive oil": "Olive Oil",
    "mustard oil": "Mustard Oil",
    "sunflower oil": "Sunflower Oil",
    "coconut oil": "Coconut Oil",
    "groundnut oil": "Groundnut Oil",
    "full cream milk": "Full Cream Milk",
    "double toned milk": "Double Toned Milk",
    "toned milk": "Toned Milk",
    "skimmed milk": "Skimmed Milk",
    "cow milk": "Cow Milk",
    "buffalo milk": "Buffalo Milk",
    "almond milk": "Almond Milk",
    "soy milk": "Soy Milk",
    "brown eggs": "Brown Eggs",
    "country eggs": "Country Eggs",
    "chicken breast": "Chicken Breast",
    "boneless chicken": "Boneless Chicken",
    "whole chicken": "Whole Chicken",
    "chicken drumstick": "Chicken Drumstick",
    "basmati rice": "Basmati Rice",
    "brown rice": "Brown Rice",
    "sona masoori rice": "Sona Masoori Rice",
    "brown bread": "Brown Bread",
    "multigrain bread": "Multigrain Bread",
    "whole wheat bread": "Whole Wheat Bread",
    "peanut butter": "Peanut Butter",
    "green tea": "Green Tea",
    "brown sugar": "Brown Sugar",
}

# Generic packaging / marketing noise words (only stripped if NOT a variant)
_NOISE_WORDS = {
    "fresh",
    "farm",
    "pure",
    "premium",
    "classic",
    "natural",
    "select",
    "choice",
    "best",
    "quality",
    "pack",
    "pouch",
    "tetra",
    "tetrapack",
    "carton",
    "bottle",
    "jar",
    "tin",
    "poly",
    "box",
    "cup",
    "tub",
    "combo",
    "offer",
    "super",
}

_UNIT_MAP = {
    "l": "L",
    "lt": "L",
    "ltr": "L",
    "ltrs": "L",
    "litre": "L",
    "litres": "L",
    "liter": "L",
    "liters": "L",
    "ml": "ml",
    "millilitre": "ml",
    "millilitres": "ml",
    "milliliter": "ml",
    "kg": "kg",
    "kgs": "kg",
    "kilogram": "kg",
    "kilograms": "kg",
    "g": "g",
    "gm": "g",
    "gms": "g",
    "gram": "g",
    "grams": "g",
    "pc": "pcs",
    "pcs": "pcs",
    "piece": "pcs",
    "pieces": "pcs",
    "no": "pcs",
    "nos": "pcs",
    "unit": "pcs",
    "units": "pcs",
    "ea": "pcs",
    "each": "pcs",
    "pack": "pack",
    "packs": "pack",
    "pkt": "pack",
    "pkts": "pack",
    "dozen": "dozen",
    "dz": "dozen",
}

_QTY_UNIT_RE = re.compile(
    r"(?<!\w)(\d+(?:\.\d+)?)\s*(ltrs?|litres?|liters?|lt|l|ml|kgs?|gms?|grams?|g|pcs?|pieces?|nos?|pack|packs|pkts?|dozen|dz)(?!\w)",
    re.IGNORECASE,
)

# Product keyword -> unified category fallback table
_PRODUCT_CATEGORY_HINTS = {
    "milk": "Groceries",
    "curd": "Groceries",
    "butter": "Groceries",
    "cheese": "Groceries",
    "eggs": "Groceries",
    "paneer": "Groceries",
    "ghee": "Groceries",
    "yogurt": "Groceries",
    "lassi": "Groceries",
    "buttermilk": "Groceries",
    "cream": "Groceries",
    "chicken": "Groceries",
    "mutton": "Groceries",
    "fish": "Groceries",
    "prawns": "Groceries",
    "crab": "Groceries",
    "lamb": "Groceries",
    "rice": "Groceries",
    "wheat flour": "Groceries",
    "flour": "Groceries",
    "cooking oil": "Groceries",
    "olive oil": "Groceries",
    "mustard oil": "Groceries",
    "sunflower oil": "Groceries",
    "coconut oil": "Groceries",
    "oil": "Groceries",
    "sugar": "Groceries",
    "salt": "Groceries",
    "dal": "Groceries",
    "masala": "Groceries",
    "spice": "Groceries",
    "tea": "Groceries",
    "coffee": "Groceries",
    "pasta": "Groceries",
    "noodles": "Groceries",
    "oats": "Groceries",
    "tomato": "Groceries",
    "onion": "Groceries",
    "potato": "Groceries",
    "brinjal": "Groceries",
    "eggplant": "Groceries",
    "cauliflower": "Groceries",
    "radish": "Groceries",
    "bottle gourd": "Groceries",
    "bottle guard": "Groceries",
    "gourd": "Groceries",
    "okra": "Groceries",
    "bhindi": "Groceries",
    "cabbage": "Groceries",
    "peas": "Groceries",
    "beans": "Groceries",
    "beetroot": "Groceries",
    "pumpkin": "Groceries",
    "palak": "Groceries",
    "drumstick": "Groceries",
    "apple": "Groceries",
    "banana": "Groceries",
    "orange": "Groceries",
    "mango": "Groceries",
    "carrot": "Groceries",
    "spinach": "Groceries",
    "coriander": "Groceries",
    "cucumber": "Groceries",
    "capsicum": "Groceries",
    "lemon": "Groceries",
    "garlic": "Groceries",
    "ginger": "Groceries",
    "batter": "Groceries",
    "potato chips": "Food",
    "chips": "Food",
    "biscuits": "Groceries",
    "cookies": "Groceries",
    "namkeen": "Food",
    "chocolate": "Food",
    "popcorn": "Food",
    "nuts": "Groceries",
    "nut": "Groceries",
    "dry fruit": "Groceries",
    "dry fruits": "Groceries",
    "flax": "Groceries",
    "flax seed": "Groceries",
    "flax seeds": "Groceries",
    "pumpkin seed": "Groceries",
    "pumpkin seeds": "Groceries",
    "chia": "Groceries",
    "sunflower seed": "Groceries",
    "sesame": "Groceries",
    "seeds": "Groceries",
    "almond": "Groceries",
    "almonds": "Groceries",
    "cashew": "Groceries",
    "cashews": "Groceries",
    "walnut": "Groceries",
    "walnuts": "Groceries",
    "pistachio": "Groceries",
    "raisin": "Groceries",
    "raisins": "Groceries",
    "dates": "Groceries",
    "peanut": "Groceries",
    "peanuts": "Groceries",
    "fig": "Groceries",
    "figs": "Groceries",
    "bread": "Groceries",
    "bun": "Groceries",
    "cake": "Food",
    "croissant": "Food",
    "muffin": "Food",
    "pav": "Groceries",
    "biryani": "Food",
    "pizza": "Food",
    "burger": "Food",
    "dosa": "Food",
    "idli": "Food",
    "juice": "Food",
    "soap": "Personal / Family",
    "shampoo": "Personal / Family",
    "toothpaste": "Personal / Family",
    "toothbrush": "Personal / Family",
    "face wash": "Personal / Family",
    "deodorant": "Personal / Family",
    "lotion": "Personal / Family",
    "sanitizer": "Personal / Family",
}

_LOOSE_WEIGHT_KEYWORDS = frozenset({
    "tomato", "onion", "potato", "brinjal", "eggplant", "cauliflower", "radish",
    "bottle gourd", "bottle guard", "gourd", "okra", "bhindi", "cabbage", "peas",
    "beans", "beetroot", "pumpkin", "palak", "drumstick", "apple", "banana",
    "orange", "mango", "carrot", "spinach", "coriander", "cucumber", "capsicum",
    "lemon", "garlic", "ginger", "chicken", "mutton", "fish", "prawns", "crab", "lamb",
})

_FEE_KEYWORDS = (
    "delivery fee",
    "delivery charge",
    "handling fee",
    "handling charge",
    "convenience fee",
    "platform fee",
    "packaging fee",
    "packaging charge",
    "small cart fee",
    "surge fee",
    "rain fee",
    "service charge",
    "bag fee",
    "carry bag",
)
_TAX_KEYWORDS = ("gst", "cgst", "sgst", "igst", "vat", "tax", "cess")
_DISCOUNT_KEYWORDS = ("discount", "coupon", "promo", "cashback", "savings", "off ")
_ADJUSTMENT_KEYWORDS = ("round off", "rounding", "tip", "adjustment")


def clean_alias_key(text: Optional[str]) -> str:
    """Normalized lower-case alias key preserving exact words & numbers for lookup."""
    if not text:
        return ""
    cleaned = re.sub(r"\s+", " ", str(text).strip().lower())
    return cleaned


def normalize_unit(unit: Optional[str]) -> str:
    """Canonicalize unit string (L, ml, kg, g, pcs, pack, dozen)."""
    if not unit or not str(unit).strip():
        return "pcs"
    low = str(unit).strip().lower()
    return _UNIT_MAP.get(low, low)


def to_base_quantity_and_unit(quantity: float, unit: str) -> Tuple[float, str]:
    """Convert comparable quantities to base unit (L, kg, pcs, pack)."""
    u = normalize_unit(unit)
    q = float(quantity or 0.0)
    if u == "ml":
        return round(q / 1000.0, 4), "L"
    if u == "g":
        return round(q / 1000.0, 4), "kg"
    if u == "dozen":
        return round(q * 12.0, 4), "pcs"
    return round(q, 4), u


def format_pack_size(quantity: float, unit: str) -> str:
    """Format a normalized pack size string such as '1 L', '500 ml', '1 kg', or '12 pcs'."""
    u = normalize_unit(unit)
    q = float(quantity or 1.0)
    q_str = str(int(q)) if q.is_integer() else f"{q:g}"
    return f"{q_str} {u}".strip()


def sizes_compatible(
    size_a: Optional[str],
    size_b: Optional[str],
    norm_qty_a: Optional[float] = None,
    norm_unit_a: Optional[str] = None,
    norm_qty_b: Optional[float] = None,
    norm_unit_b: Optional[str] = None,
) -> bool:
    """
    Exact size compatibility check before merging or auto-matching products.
    Converts ml<->L and g<->kg cleanly so '1000 ml' matches '1 L', while '500 ml' != '1 L'.
    """
    if norm_qty_a is not None and norm_unit_a and norm_qty_b is not None and norm_unit_b:
        ba_q, ba_u = to_base_quantity_and_unit(norm_qty_a, norm_unit_a)
        bb_q, bb_u = to_base_quantity_and_unit(norm_qty_b, norm_unit_b)
        if ba_u != bb_u:
            return False
        return abs(ba_q - bb_q) <= 1e-3

    sa = (size_a or "").strip().lower()
    sb = (size_b or "").strip().lower()
    if not sa or not sb:
        return True
    qa, ua, _ = _extract_embedded_qty_unit(sa)
    qb, ub, _ = _extract_embedded_qty_unit(sb)
    if qa is not None and ua and qb is not None and ub:
        ba_q, ba_u = to_base_quantity_and_unit(qa, ua)
        bb_q, bb_u = to_base_quantity_and_unit(qb, ub)
        return ba_u == bb_u and abs(ba_q - bb_q) <= 1e-3
    return sa == sb


def variants_compatible(variant_a: Optional[str], variant_b: Optional[str]) -> bool:
    """Ensure products with different variants (e.g. Toned vs Full Cream) are never merged."""
    va = (variant_a or "").strip().lower()
    vb = (variant_b or "").strip().lower()
    return va == vb


def detect_item_type(description: str, line_price: float = 0.0) -> str:
    """Classify a receipt line as PRODUCT, FEE, TAX, DISCOUNT, or ADJUSTMENT."""
    low = f" {description.lower()} "
    if line_price < 0 or any(k in low for k in _DISCOUNT_KEYWORDS):
        return "DISCOUNT"
    if any(k in low for k in _TAX_KEYWORDS):
        return "TAX"
    if any(k in low for k in _FEE_KEYWORDS):
        return "FEE"
    if any(k in low for k in _ADJUSTMENT_KEYWORDS):
        return "ADJUSTMENT"
    return "PRODUCT"


def _extract_brand(text_lower: str, explicit_brand: Optional[str] = None) -> Tuple[str, str]:
    """Extract brand if present and return (brand, text_without_brand)."""
    if explicit_brand and explicit_brand.strip():
        b_clean = explicit_brand.strip()
        pattern = re.compile(rf"\b{re.escape(b_clean.lower())}\b", re.IGNORECASE)
        remaining = pattern.sub(" ", text_lower).strip()
        return b_clean, re.sub(r"\s+", " ", remaining)

    for b in sorted(KNOWN_BRANDS, key=lambda x: -len(x)):
        pattern = re.compile(rf"(?<!\w){re.escape(b)}(?!\w)", re.IGNORECASE)
        if pattern.search(text_lower):
            remaining = pattern.sub(" ", text_lower).strip()
            pretty_brand = "Lay's" if b in ("lay's", "lays") else "Haldiram's" if "haldiram" in b else b.title()
            return pretty_brand, re.sub(r"\s+", " ", remaining)
    return "", text_lower


def _extract_embedded_qty_unit(text: str) -> Tuple[Optional[float], Optional[str], str]:
    """Extract embedded quantity and unit from a product description."""
    match = _QTY_UNIT_RE.search(text)
    if not match:
        return None, None, text
    qty_val = float(match.group(1))
    unit_val = normalize_unit(match.group(2))
    stripped = (text[: match.start()] + " " + text[match.end() :]).strip()
    stripped = re.sub(r"\s+", " ", stripped)
    return qty_val, unit_val, stripped


def infer_category(
    product_name: str,
    item_type: str = "PRODUCT",
    ai_category: Optional[str] = None,
    db_or_conn: Optional[Any] = None,
) -> str:
    """Resolve unified category using active DB category list + product keyword hints."""
    resolved, fell_back = resolve_ai_category(ai_category, db_or_conn=db_or_conn)
    if item_type in ("FEE", "TAX", "DISCOUNT", "ADJUSTMENT"):
        return resolved if not fell_back else "Misc"

    if not fell_back and resolved != "Misc":
        return resolved

    low = product_name.lower()
    for phrase in sorted(_PRODUCT_CATEGORY_HINTS.keys(), key=lambda x: -len(x)):
        if re.search(rf"\b{re.escape(phrase)}\b", low):
            hinted, _ = resolve_ai_category(_PRODUCT_CATEGORY_HINTS[phrase], db_or_conn=db_or_conn)
            return hinted
    return resolved


def normalize_product_item(
    raw_description: str,
    ai_category: Optional[str] = None,
    quantity: Optional[float] = None,
    unit: Optional[str] = None,
    line_price: float = 0.0,
    unit_price: Optional[float] = None,
    explicit_brand: Optional[str] = None,
    explicit_variant: Optional[str] = None,
    explicit_item_type: Optional[str] = None,
    ai_normalized_name: Optional[str] = None,
    db_or_conn: Optional[Any] = None,
) -> Dict[str, Any]:
    """
    Normalize a raw receipt line item into structured product & quantity fields
    while preserving the original receipt description and meaningful variants.
    """
    original = str(raw_description or "").strip() or "Item"
    item_type = explicit_item_type or detect_item_type(original, line_price)

    # 1. Quantity & unit extraction / normalization
    emb_qty, emb_unit, without_qty = _extract_embedded_qty_unit(original)
    raw_unit = normalize_unit(unit) if unit and str(unit).strip() else None
    final_qty = float(quantity) if quantity is not None and float(quantity) > 0 else None

    if emb_qty is not None and emb_unit is not None:
        unit_price_matches_qty = (
            final_qty is not None
            and unit_price is not None
            and float(unit_price) > 0
            and float(line_price) > 0
            and abs(final_qty * float(unit_price) - float(line_price)) <= 1.0
            and abs(emb_qty * float(unit_price) - float(line_price)) > 1.0
        )
        # If caller left defaults (1.0 / pcs) while description explicitly states pack size (unless unit_price*qty already matches line_price)
        if not unit_price_matches_qty and (final_qty is None or (final_qty == 1.0 and (raw_unit is None or raw_unit == "pcs"))):
            final_qty = emb_qty
            final_unit = emb_unit
        elif final_qty is None:
            final_qty = 1.0
            final_unit = raw_unit or emb_unit
        else:
            final_unit = raw_unit or (emb_unit if unit_price_matches_qty is False else "pcs")
    else:
        final_qty = final_qty if final_qty is not None else 1.0
        # Non-integer decimal quantities (e.g. 0.645, 1.980) with default 'pcs' indicate scale weight in kg
        if (raw_unit is None or raw_unit == "pcs") and abs(final_qty - round(final_qty)) > 1e-4:
            final_unit = "kg"
        else:
            final_unit = raw_unit or "pcs"

    norm_qty, norm_unit = to_base_quantity_and_unit(final_qty, final_unit)
    pack_size = format_pack_size(emb_qty, emb_unit) if (emb_qty is not None and emb_unit) else ""

    # 2. Fees / Taxes / Discounts keep clean descriptive names
    if item_type != "PRODUCT":
        clean_fee_name = re.sub(r"\s+", " ", original).strip()
        resolved_fee_cat, _ = resolve_ai_category(ai_category, db_or_conn=db_or_conn)
        calc_unit_price = round(float(unit_price), 2) if unit_price is not None else round(float(line_price) / final_qty, 2)
        return {
            "original_description": original,
            "normalized_name": clean_fee_name,
            "brand": "",
            "variant": "",
            "category": resolved_fee_cat,
            "quantity": final_qty,
            "unit": final_unit,
            "normalized_quantity": norm_qty,
            "normalized_unit": norm_unit,
            "pack_size": "",
            "unit_price": calc_unit_price,
            "line_price": round(float(line_price), 2),
            "item_type": item_type,
        }

    # 3. Clean product name while preserving variants and extracting brand
    candidate = re.sub(r"[^\w\s'&/-]", " ", without_qty.lower())
    candidate = re.sub(r"(?:^|\s)[-/]+|[-/]+(?=\s|$)", " ", candidate)
    candidate = re.sub(r"\s+", " ", candidate).strip(" -/")

    brand, after_brand = _extract_brand(candidate, explicit_brand=explicit_brand)

    # Replace brand sublines like "taaza" -> "toned"
    tokens = after_brand.split()
    mapped_tokens = []
    for tok in tokens:
        if tok in _BRAND_SUBLINE_MAP:
            mapped_tokens.extend(_BRAND_SUBLINE_MAP[tok].split())
        elif tok in _TOKEN_SYNONYMS:
            mapped_tokens.extend(_TOKEN_SYNONYMS[tok].split())
        else:
            mapped_tokens.append(tok)

    # Remove generic noise words ONLY (never remove variant tokens or vegetable compound 'bottle gourd')
    filtered_tokens = []
    for idx_t, t in enumerate(mapped_tokens):
        next_t = mapped_tokens[idx_t + 1] if idx_t + 1 < len(mapped_tokens) else ""
        if t == "bottle" and next_t in ("gourd", "guard"):
            filtered_tokens.append(t)
        elif t not in _NOISE_WORDS:
            filtered_tokens.append(t)
    if not filtered_tokens:
        filtered_tokens = mapped_tokens or original.lower().split()

    # Check variant tokens (ordered longest first)
    joined = " ".join(filtered_tokens)
    detected_variant = explicit_variant.strip() if explicit_variant and explicit_variant.strip() else ""
    if not detected_variant:
        for v_phrase, v_label in sorted(VARIANT_TOKENS.items(), key=lambda x: -len(x[0])):
            if re.search(rf"(?<!\w){re.escape(v_phrase)}(?!\w)", joined):
                detected_variant = v_label
                break

    # Match canonical multi-word product phrase or title-case cleanly
    canonical_name = ""
    for phrase, canon_label in sorted(_CANONICAL_PRODUCT_PHRASES.items(), key=lambda x: -len(x[0])):
        if re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", joined):
            canonical_name = canon_label
            break

    if not canonical_name:
        if ai_normalized_name and ai_normalized_name.strip():
            # Strip any embedded size/unit from AI suggestion too
            _, _, ai_no_qty = _extract_embedded_qty_unit(ai_normalized_name.strip())
            canonical_name = re.sub(r"\s+", " ", ai_no_qty).strip().title()
        else:
            canonical_name = " ".join(filtered_tokens).strip().title()

    if not canonical_name:
        canonical_name = original.title()

    category = infer_category(
        canonical_name,
        item_type=item_type,
        ai_category=ai_category,
        db_or_conn=db_or_conn,
    )

    # Preserve fixed pack sizes (e.g. '72.5 g', '1 L'); leave variable scale weights empty
    # so 0.645 kg Carrot and 1.200 kg Carrot merge under one loose-weight product.
    low_name = canonical_name.lower()
    is_loose_weight_item = any(re.search(rf"\b{re.escape(k)}\b", low_name) for k in _LOOSE_WEIGHT_KEYWORDS)
    if not pack_size and not (
        final_unit in ("kg", "g", "L", "ml")
        and (abs(final_qty - round(final_qty)) > 1e-4 or is_loose_weight_item)
    ):
        pack_size = format_pack_size(final_qty, final_unit) if emb_qty is None and final_unit in ("L", "ml", "kg", "g") else ""

    calc_unit_price = (
        round(float(unit_price), 2)
        if unit_price is not None and float(unit_price) >= 0
        else round(float(line_price) / final_qty, 2) if final_qty > 0 else round(float(line_price), 2)
    )

    return {
        "original_description": original,
        "normalized_name": canonical_name,
        "brand": brand,
        "variant": detected_variant,
        "category": category,
        "quantity": final_qty,
        "unit": final_unit,
        "normalized_quantity": norm_qty,
        "normalized_unit": norm_unit,
        "pack_size": pack_size,
        "unit_price": calc_unit_price,
        "line_price": round(float(line_price), 2),
        "item_type": item_type,
    }


_NOTE_PRICE_SUFFIX_RE = re.compile(
    r"(?:\s*(?:[-–—:@=]|₹|rs\.?|inr)\s*|\s+(?:₹|rs\.?|inr)\s*)(\d+(?:\.\d+)?)\s*$",
    re.IGNORECASE,
)
_NON_ITEM_NOTE_RE = re.compile(
    r"^(?:ignore|skip|self\s*transfer|transfer|upi\s*transfer|cc\s*bill|credit\s*card\s*bill|refund|na|n/a|none)$",
    re.IGNORECASE,
)


def parse_items_from_user_note(user_note: Optional[str], total_amount: float = 0.0) -> List[Dict[str, Any]]:
    """
    Parse item entries from a user-provided note (newline, semicolon, bullet, or comma list)
    into line-item payloads compatible with ProductService.save_transaction_items.
    """
    raw = str(user_note or "").strip()
    if not raw or _NON_ITEM_NOTE_RE.match(raw):
        return []

    # Split on newlines/semicolons first; split on commas when commas aren't thousands separators
    chunks: List[str] = []
    for line in re.split(r"[\r\n;]+", raw):
        for sub in re.split(r",\s*(?=\D)", line):
            cleaned = re.sub(r"^\s*(?:\d+[\.\)]\s*|[-*•]+\s*)", "", sub).strip()
            if not cleaned or _NON_ITEM_NOTE_RE.match(cleaned):
                continue
            # Skip pure URLs
            if re.match(r"^https?://", cleaned, re.IGNORECASE):
                continue
            chunks.append(cleaned)

    if not chunks:
        return []

    parsed: List[Dict[str, Any]] = []
    for entry in chunks:
        explicit_price: Optional[float] = None
        m_price = _NOTE_PRICE_SUFFIX_RE.search(entry)
        item_text = entry
        if m_price:
            explicit_price = float(m_price.group(1))
            item_text = entry[: m_price.start()].strip() or entry

        norm = normalize_product_item(
            raw_description=item_text,
            line_price=explicit_price if explicit_price is not None else 0.0,
        )
        parsed.append(
            {
                "name": item_text,
                "original_description": item_text,
                "normalized_name": norm["normalized_name"],
                "category": norm["category"],
                "qty": norm["quantity"],
                "unit": norm["unit"],
                "price": explicit_price,
                "extraction_source": "user_note",
                "verified_by_user": False,
            }
        )

    if len(parsed) == 1 and parsed[0]["price"] is None:
        parsed[0]["price"] = round(float(total_amount or 0.0), 2)
    else:
        for row in parsed:
            if row["price"] is None:
                row["price"] = 0.0

    return parsed
