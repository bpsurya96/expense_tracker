"""
Product Master, Alias Resolution, Receipt Reconciliation, and Item Management Service
"""

import json
import uuid
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional, Tuple
from sqlalchemy.orm import Session
from sqlalchemy import func

from backend.core.categories import (
    validate_category_strict,
    resolve_ai_category,
    resolve_category_record,
)
from backend.models.models import Transaction, BillItem, Product, ProductAlias
from backend.services.product_normalizer import (
    clean_alias_key,
    normalize_product_item,
    normalize_unit,
    sizes_compatible,
    to_base_quantity_and_unit,
    variants_compatible,
)
from backend.services.embedding_service import EmbeddingService, build_product_embedding_text


def compute_receipt_reconciliation(
    items: List[Dict[str, Any]],
    printed_bill_total: Optional[float] = None,
    fees_total: Optional[float] = None,
    tax_total: Optional[float] = None,
    discount_total: Optional[float] = None,
    round_off: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Calculate receipt item totals, fees, discounts, and detect any discrepancy
    against printed bill total without silently altering transaction amounts.
    """
    products_sum = 0.0
    fees_sum = 0.0
    discounts_sum = 0.0
    has_fee_lines = False
    has_tax_lines = False
    has_discount_lines = False

    for itm in items:
        itype = (itm.get("item_type") or "PRODUCT").upper()
        price = float(itm.get("line_price") if itm.get("line_price") is not None else itm.get("price") or 0.0)
        if itype == "DISCOUNT":
            has_discount_lines = True
            discounts_sum += abs(price)
        elif itype == "FEE":
            has_fee_lines = True
            fees_sum += price
        elif itype == "TAX":
            has_tax_lines = True
            fees_sum += price
        elif itype == "ADJUSTMENT":
            fees_sum += price
        else:
            products_sum += price

    if fees_total is not None and not has_fee_lines:
        fees_sum += float(fees_total)
    if tax_total is not None and not has_tax_lines:
        fees_sum += float(tax_total)
    if discount_total is not None and not has_discount_lines:
        discounts_sum += abs(float(discount_total))
    round_off_val = float(round_off) if round_off is not None else 0.0

    computed_total = round(products_sum + fees_sum + round_off_val - discounts_sum, 2)
    mismatch_amount = 0.0
    mismatch_flag = False
    if printed_bill_total is not None:
        mismatch_amount = round(float(printed_bill_total) - computed_total, 2)
        mismatch_flag = abs(mismatch_amount) > 1.0

    return {
        "products_total": round(products_sum, 2),
        "fees_total": round(fees_sum, 2),
        "discount_total": round(discounts_sum, 2),
        "items_total": computed_total,
        "printed_bill_total": round(float(printed_bill_total), 2) if printed_bill_total is not None else None,
        "mismatch_amount": mismatch_amount,
        "mismatch_flag": mismatch_flag,
    }


def _find_or_create_product_sqlalchemy(
    db: Session,
    canonical_name: str,
    variant: str,
    brand: str,
    category: str,
    default_unit: str,
    now_iso: str,
    pack_size: str = "",
) -> Product:
    clean_name = canonical_name.strip() or "Item"
    clean_variant = (variant or "").strip()
    crec = resolve_category_record(category, db_or_conn=db)
    cat_name = crec["category_name"] if crec else (category or "Misc")
    cat_id = crec["category_id"] if crec else "cat_misc"

    existing = (
        db.query(Product)
        .filter(
            func.lower(Product.canonical_name) == clean_name.lower(),
            func.lower(Product.variant) == clean_variant.lower(),
        )
        .first()
    )
    if existing:
        if existing.category == "Misc" and cat_name != "Misc":
            existing.category = cat_name
            existing.category_id = cat_id
            existing.needs_review = 0
            existing.updated_at = now_iso
        if not existing.brand and brand:
            existing.brand = brand
        if not getattr(existing, "pack_size", "") and pack_size:
            existing.pack_size = pack_size
        return existing

    needs_review = 1 if cat_name == "Misc" else 0
    prod = Product(
        product_id=f"prod_{uuid.uuid4().hex[:12]}",
        canonical_name=clean_name,
        variant=clean_variant,
        brand=(brand or "").strip(),
        category=cat_name,
        category_id=cat_id,
        default_unit=default_unit or "pcs",
        pack_size=(pack_size or "").strip(),
        needs_review=needs_review,
        created_at=now_iso,
        updated_at=now_iso,
    )
    db.add(prod)
    db.flush()
    return prod


class ProductService:
    def __init__(self, db: Session, embedding_service: Optional[EmbeddingService] = None):
        self.db = db
        self.embedding_svc = embedding_service or EmbeddingService()

    def match_product_candidate(
        self,
        raw_item: Dict[str, Any],
        use_embeddings: bool = True,
        ai_fallback_fn=None,
    ) -> Dict[str, Any]:
        """
        Multi-tier product identification:
        1. Exact original description matching (confirmed BillItems / aliases)
        2. Existing ProductAlias matching
        3. Brand + Variant + Exact Size matching
        4. Normalized product name + Variant matching
        5. Embedding similarity via qwen3-embedding:0.6b (supporting only, NEVER unconditional merge)
        6. AI fallback ONLY when deterministic & embedding matching are insufficient
        """
        raw_desc = str(
            raw_item.get("original_description")
            or raw_item.get("name")
            or raw_item.get("item_name")
            or "Item"
        ).strip()
        qty = raw_item.get("qty") if raw_item.get("qty") is not None else raw_item.get("quantity")
        unit = raw_item.get("unit")
        line_price = float(
            raw_item.get("price") if raw_item.get("price") is not None else (raw_item.get("line_price") or 0.0)
        )
        unit_price = raw_item.get("unit_price")
        ai_cat = raw_item.get("category")

        norm = normalize_product_item(
            raw_description=raw_desc,
            ai_category=ai_cat,
            quantity=float(qty) if qty is not None else None,
            unit=unit,
            line_price=line_price,
            unit_price=float(unit_price) if unit_price is not None else None,
            explicit_brand=raw_item.get("brand"),
            explicit_variant=raw_item.get("variant"),
            explicit_item_type=raw_item.get("item_type"),
            ai_normalized_name=raw_item.get("normalized_name"),
            db_or_conn=self.db,
        )
        if raw_item.get("pack_size") is not None:
            norm["pack_size"] = str(raw_item.get("pack_size") or "").strip()

        if norm["item_type"] != "PRODUCT":
            return {
                "norm": norm,
                "matched_product": None,
                "match_tier": "non_product",
                "match_confidence": 1.0,
                "match_reason": f"Line item classified deterministically as {norm['item_type']}.",
                "needs_user_review": False,
                "matching_candidates": [],
            }

        alias_key = clean_alias_key(raw_desc)
        # Tier 1 & 2: Exact description / learned alias lookup (avoids repeated AI calls)
        if alias_key:
            alias_row = (
                self.db.query(ProductAlias)
                .filter(ProductAlias.normalized_alias == alias_key)
                .first()
            )
            if alias_row and alias_row.product:
                prod = alias_row.product
                tier = "exact_description" if alias_row.source == "user_correction" else "alias"
                conf = 1.0 if alias_row.source == "user_correction" else float(alias_row.confidence or 0.96)
                reason = (
                    f"Matched user-confirmed alias '{alias_row.alias_text}'"
                    if alias_row.source == "user_correction"
                    else f"Matched existing product alias '{alias_row.alias_text}'"
                )
                return {
                    "norm": {
                        **norm,
                        "normalized_name": prod.canonical_name,
                        "variant": prod.variant or norm["variant"],
                        "brand": alias_row.brand or prod.brand or norm["brand"],
                        "category": norm["category"] if (raw_item.get("category") and norm["category"] != "Misc") else (prod.category or norm["category"]),
                    },
                    "matched_product": prod,
                    "match_tier": tier,
                    "match_confidence": round(conf, 3),
                    "match_reason": reason,
                    "needs_user_review": False,
                    "matching_candidates": [],
                }

        # Tier 3 & 4: Deterministic Brand + Variant + Size / Normalized Name matching
        all_products = self.db.query(Product).all()
        exact_bvs_matches: List[Product] = []
        norm_name_matches: List[Product] = []
        plausible_conflicts: List[Dict[str, Any]] = []

        for p in all_products:
            same_name = p.canonical_name.strip().lower() == norm["normalized_name"].strip().lower()
            same_var = variants_compatible(p.variant, norm["variant"])
            same_brand = (
                not norm["brand"]
                or not p.brand
                or p.brand.strip().lower() == norm["brand"].strip().lower()
            )
            same_size = sizes_compatible(
                getattr(p, "pack_size", ""),
                norm.get("pack_size", ""),
            )

            if same_name and same_var and same_brand and same_size:
                if norm["brand"] and p.brand and p.brand.strip().lower() == norm["brand"].strip().lower():
                    exact_bvs_matches.append(p)
                else:
                    norm_name_matches.append(p)
            elif same_name and (not same_var or not same_size):
                # Same base product name, but variant or size differs -> NEVER merge automatically
                mismatch_parts = []
                if not same_var:
                    mismatch_parts.append(f"variant '{p.variant or 'standard'}' vs '{norm['variant'] or 'standard'}'")
                if not same_size:
                    mismatch_parts.append(f"size '{getattr(p, 'pack_size', '')}' vs '{norm.get('pack_size', '')}'")
                plausible_conflicts.append({
                    "product_id": p.product_id,
                    "canonical_name": p.canonical_name,
                    "brand": p.brand or "",
                    "variant": p.variant or "",
                    "pack_size": getattr(p, "pack_size", "") or "",
                    "score": 0.7,
                    "reason": "Blocked auto-merge due to " + " & ".join(mismatch_parts),
                })

        if len(exact_bvs_matches) == 1:
            p = exact_bvs_matches[0]
            return {
                "norm": norm,
                "matched_product": p,
                "match_tier": "brand_variant_size",
                "match_confidence": 0.95,
                "match_reason": f"Exact brand ({p.brand}), variant ({p.variant or 'standard'}), and size match.",
                "needs_user_review": False,
                "matching_candidates": [],
            }

        if len(norm_name_matches) == 1 and not plausible_conflicts:
            p = norm_name_matches[0]
            return {
                "norm": norm,
                "matched_product": p,
                "match_tier": "normalized_name",
                "match_confidence": 0.9,
                "match_reason": f"Exact normalized product '{p.canonical_name}' and variant match.",
                "needs_user_review": False,
                "matching_candidates": [],
            }

        # Multiple exact-name candidates or conflicting sizes/variants
        if len(exact_bvs_matches) > 1 or len(norm_name_matches) > 1:
            cands = [
                {
                    "product_id": p.product_id,
                    "canonical_name": p.canonical_name,
                    "brand": p.brand or "",
                    "variant": p.variant or "",
                    "pack_size": getattr(p, "pack_size", "") or "",
                    "score": 0.88,
                    "reason": "Multiple matching products found — please confirm.",
                }
                for p in (exact_bvs_matches or norm_name_matches)[:5]
            ]
            return {
                "norm": norm,
                "matched_product": None,
                "match_tier": "ambiguous_deterministic",
                "match_confidence": 0.65,
                "match_reason": "Multiple plausible products found; user selection required.",
                "needs_user_review": True,
                "matching_candidates": cands,
            }

        # Tier 5: Embedding similarity (supporting mechanism only; exact size & variant checked!)
        if use_embeddings and all_products and self.embedding_svc.is_enabled():
            query_txt = build_product_embedding_text(
                canonical_name=norm["normalized_name"],
                brand=norm["brand"],
                variant=norm["variant"],
                pack_size=norm.get("pack_size", ""),
                category=norm["category"],
            )
            sim_hits = self.embedding_svc.find_similar_products(
                self.db, query_txt, products=all_products, min_similarity=0.72, top_k=4
            )
            if sim_hits:
                compatible_cands: List[Dict[str, Any]] = []
                blocked_cands: List[Dict[str, Any]] = []
                for cand_prod, sim_score in sim_hits:
                    var_ok = variants_compatible(cand_prod.variant, norm["variant"])
                    size_ok = sizes_compatible(
                        getattr(cand_prod, "pack_size", ""),
                        norm.get("pack_size", ""),
                    )
                    entry = {
                        "product_id": cand_prod.product_id,
                        "canonical_name": cand_prod.canonical_name,
                        "brand": cand_prod.brand or "",
                        "variant": cand_prod.variant or "",
                        "pack_size": getattr(cand_prod, "pack_size", "") or "",
                        "score": sim_score,
                        "compatible": var_ok and size_ok,
                        "reason": (
                            f"Embedding similarity {sim_score:.2f} with exact variant/size match"
                            if (var_ok and size_ok)
                            else f"Similar name ({sim_score:.2f}) but different {'variant' if not var_ok else 'size'}"
                        ),
                    }
                    if var_ok and size_ok:
                        compatible_cands.append(entry)
                    else:
                        blocked_cands.append(entry)

                all_cands = compatible_cands + blocked_cands
                if len(compatible_cands) == 1 and compatible_cands[0]["score"] >= 0.88 and not blocked_cands:
                    top_p = next(p for p in all_products if p.product_id == compatible_cands[0]["product_id"])
                    return {
                        "norm": norm,
                        "matched_product": top_p,
                        "match_tier": "embedding_candidate",
                        "match_confidence": compatible_cands[0]["score"],
                        "match_reason": compatible_cands[0]["reason"],
                        "needs_user_review": compatible_cands[0]["score"] < 0.94,
                        "matching_candidates": all_cands,
                    }

                return {
                    "norm": norm,
                    "matched_product": None,
                    "match_tier": "embedding_review",
                    "match_confidence": all_cands[0]["score"] if all_cands else 0.5,
                    "match_reason": "Embedding similarity found candidate products; user confirmation required before merging.",
                    "needs_user_review": True,
                    "matching_candidates": all_cands[:4],
                }

        # Tier 6: AI fallback ONLY if deterministic + embedding matching were insufficient
        if ai_fallback_fn is not None and norm["category"] == "Misc":
            ai_out = ai_fallback_fn(raw_desc, norm)
            if isinstance(ai_out, dict) and ai_out.get("normalized_name"):
                norm["normalized_name"] = ai_out.get("normalized_name") or norm["normalized_name"]
                if ai_out.get("category"):
                    norm["category"], _ = resolve_ai_category(ai_out["category"], db_or_conn=self.db)
                if ai_out.get("brand") and not norm["brand"]:
                    norm["brand"] = ai_out["brand"]
                if ai_out.get("variant") and not norm["variant"]:
                    norm["variant"] = ai_out["variant"]
                return {
                    "norm": norm,
                    "matched_product": None,
                    "match_tier": "ai_fallback",
                    "match_confidence": float(ai_out.get("confidence") or 0.7),
                    "match_reason": "Classified via AI fallback after deterministic matching was insufficient.",
                    "needs_user_review": True,
                    "matching_candidates": plausible_conflicts,
                }

        return {
            "norm": norm,
            "matched_product": None,
            "match_tier": "new_product",
            "match_confidence": 0.85 if norm["category"] != "Misc" else 0.55,
            "match_reason": "New product normalized deterministically.",
            "needs_user_review": bool(plausible_conflicts) or norm["category"] == "Misc",
            "matching_candidates": plausible_conflicts,
        }

    def resolve_item_with_aliases(self, raw_item: Dict[str, Any]) -> Dict[str, Any]:
        """
        Normalize a raw receipt item and resolve against user-learned aliases
        and the product master table.
        """
        raw_desc = str(
            raw_item.get("original_description")
            or raw_item.get("name")
            or raw_item.get("item_name")
            or "Item"
        ).strip()
        qty = raw_item.get("qty") if raw_item.get("qty") is not None else raw_item.get("quantity")
        unit = raw_item.get("unit")
        line_price = float(
            raw_item.get("price") if raw_item.get("price") is not None else (raw_item.get("line_price") or 0.0)
        )
        unit_price = raw_item.get("unit_price")
        explicit_cat = raw_item.get("category")
        has_explicit_cat = bool(explicit_cat and str(explicit_cat).strip()) and bool(
            raw_item.get("verified_by_user") or raw_item.get("user_corrected") or str(explicit_cat).strip().lower() != "misc"
        )

        norm = normalize_product_item(
            raw_description=raw_desc,
            ai_category=explicit_cat,
            quantity=float(qty) if qty is not None else None,
            unit=unit,
            line_price=line_price,
            unit_price=float(unit_price) if unit_price is not None else None,
            explicit_brand=raw_item.get("brand"),
            explicit_variant=raw_item.get("variant"),
            explicit_item_type=raw_item.get("item_type"),
            ai_normalized_name=raw_item.get("normalized_name"),
            db_or_conn=self.db,
        )
        if raw_item.get("pack_size") is not None:
            norm["pack_size"] = str(raw_item.get("pack_size") or "").strip()

        now_iso = datetime.now(timezone.utc).isoformat()
        alias_key = clean_alias_key(raw_desc)
        product_id: Optional[str] = None

        if norm["item_type"] == "PRODUCT":
            alias_row = (
                self.db.query(ProductAlias)
                .filter(ProductAlias.normalized_alias == alias_key)
                .first()
            )
            if alias_row and alias_row.product:
                prod = alias_row.product
                product_id = prod.product_id
                norm["normalized_name"] = prod.canonical_name
                norm["variant"] = prod.variant or norm["variant"]
                if not has_explicit_cat:
                    norm["category"] = prod.category or norm["category"]
                if alias_row.brand and not norm["brand"]:
                    norm["brand"] = alias_row.brand
                alias_row.usage_count = (alias_row.usage_count or 0) + 1
                alias_row.updated_at = now_iso
            else:
                prod = _find_or_create_product_sqlalchemy(
                    self.db,
                    canonical_name=norm["normalized_name"],
                    variant=norm["variant"],
                    brand=norm["brand"],
                    category=norm["category"],
                    default_unit=norm["normalized_unit"],
                    now_iso=now_iso,
                    pack_size=norm.get("pack_size", ""),
                )
                product_id = prod.product_id
                crec = resolve_category_record(norm["category"], db_or_conn=self.db)
                if alias_key:
                    self.db.add(
                        ProductAlias(
                            alias_text=raw_desc,
                            normalized_alias=alias_key,
                            product_id=product_id,
                            brand=norm["brand"] or None,
                            variant=norm["variant"] or None,
                            category=norm["category"],
                            category_id=crec["category_id"] if crec else "cat_misc",
                            source="ai" if raw_item.get("normalized_name") else "system",
                            confidence=float(raw_item.get("confidence") or 0.9),
                            usage_count=1,
                            created_at=now_iso,
                            updated_at=now_iso,
                        )
                    )
                    self.db.flush()

        norm["product_id"] = product_id
        norm["ai_confidence"] = raw_item.get("confidence")
        norm["match_confidence"] = raw_item.get("match_confidence") or (
            1.0 if (norm["item_type"] == "PRODUCT" and product_id) else 0.85
        )
        norm["match_reason"] = raw_item.get("match_reason") or (
            "Resolved via product alias/master" if product_id else "Normalized line item"
        )
        norm["matching_candidates"] = raw_item.get("matching_candidates") or []
        item_disc = round(max(0.0, float(raw_item.get("discount") if raw_item.get("discount") is not None else (raw_item.get("item_discount") or 0.0))), 2)
        orig_amt = raw_item.get("original_price") if raw_item.get("original_price") is not None else raw_item.get("original_amount")
        norm["item_discount"] = item_disc
        norm["original_amount"] = round(float(orig_amt), 2) if orig_amt is not None else round(norm["line_price"] + item_disc, 2)
        norm["item_tax"] = round(float(raw_item["tax"]), 2) if raw_item.get("tax") is not None else (
            round(float(raw_item["item_tax"]), 2) if raw_item.get("item_tax") is not None else None
        )
        norm["uncertain_flag"] = 1 if (raw_item.get("uncertain") or raw_item.get("uncertain_flag")) else 0
        norm["extraction_source"] = raw_item.get("extraction_source") or "ai_receipt"
        return norm

    def save_transaction_items(
        self,
        txn_id: str,
        raw_items: List[Dict[str, Any]],
        bill_link: str = "",
        printed_bill_total: Optional[float] = None,
        fees_total: Optional[float] = None,
        tax_total: Optional[float] = None,
        discount_total: Optional[float] = None,
        round_off: Optional[float] = None,
        receipt_id: Optional[str] = None,
        replace_existing: bool = True,
    ) -> Dict[str, Any]:
        """
        Normalize, resolve products, persist BillItems, and reconcile totals on parent Transaction.
        Does NOT modify Transaction.final_amount.
        """
        txn = self.db.query(Transaction).filter(Transaction.txn_id == txn_id).first()
        if not txn:
            raise ValueError(f"Transaction '{txn_id}' not found.")

        if replace_existing:
            self.db.query(BillItem).filter(BillItem.txn_id == txn_id).delete()
            self.db.flush()

        now_iso = datetime.now(timezone.utc).isoformat()
        resolved_items: List[Dict[str, Any]] = []
        for idx, raw_itm in enumerate(raw_items, 1):
            norm = self.resolve_item_with_aliases(raw_itm)
            item_id = raw_itm.get("item_id") or f"{txn_id}_i{idx}_{uuid.uuid4().hex[:4]}"
            crec = resolve_category_record(norm["category"], db_or_conn=self.db)
            b_item = BillItem(
                item_id=item_id,
                txn_id=txn_id,
                item_name=norm["original_description"],
                original_description=norm["original_description"],
                normalized_name=norm["normalized_name"],
                product_id=norm.get("product_id"),
                brand=norm.get("brand") or None,
                variant=norm.get("variant") or None,
                category=norm["category"],
                category_id=crec["category_id"] if crec else "cat_misc",
                quantity=norm["quantity"],
                unit=norm["unit"],
                normalized_quantity=norm["normalized_quantity"],
                normalized_unit=norm["normalized_unit"],
                unit_price=norm["unit_price"],
                original_amount=norm.get("original_amount"),
                item_discount=norm.get("item_discount", 0.0),
                item_tax=norm.get("item_tax"),
                line_price=norm["line_price"],
                item_type=norm["item_type"],
                ai_confidence=norm.get("ai_confidence"),
                extraction_source=norm.get("extraction_source", "ai_receipt"),
                uncertain_flag=norm.get("uncertain_flag", 0),
                verified_by_user=1 if (raw_itm.get("verified_by_user") and not norm.get("uncertain_flag")) else 0,
                receipt_id=receipt_id or txn.receipt_id,
                bill_link=bill_link or txn.bill_link or "",
                pack_size=norm.get("pack_size") or None,
                match_confidence=norm.get("match_confidence"),
                match_reason=norm.get("match_reason"),
                matching_candidates_json=json.dumps(norm.get("matching_candidates") or []) if norm.get("matching_candidates") else None,
                created_at=now_iso,
                updated_at=now_iso,
            )
            self.db.add(b_item)
            resolved_items.append({**norm, "item_id": item_id})

        self.db.flush()
        reconcile = self.recalculate_transaction_receipt(
            txn_id=txn_id,
            printed_bill_total=printed_bill_total,
            fees_total=fees_total,
            tax_total=tax_total,
            discount_total=discount_total,
            round_off=round_off,
        )
        self.db.commit()
        return {"items": resolved_items, "reconciliation": reconcile}

    def recalculate_transaction_receipt(
        self,
        txn_id: str,
        printed_bill_total: Optional[float] = None,
        fees_total: Optional[float] = None,
        tax_total: Optional[float] = None,
        discount_total: Optional[float] = None,
        round_off: Optional[float] = None,
    ) -> Dict[str, Any]:
        txn = self.db.query(Transaction).filter(Transaction.txn_id == txn_id).first()
        if not txn:
            return {}
        db_items = self.db.query(BillItem).filter(BillItem.txn_id == txn_id).all()
        item_dicts = [
            {
                "item_type": i.item_type or "PRODUCT",
                "line_price": float(i.line_price or 0.0),
            }
            for i in db_items
        ]
        target_total = (
            printed_bill_total
            if printed_bill_total is not None
            else (txn.bill_amount if txn.bill_amount is not None else txn.final_amount)
        )
        reconcile = compute_receipt_reconciliation(
            item_dicts,
            printed_bill_total=target_total,
            fees_total=fees_total,
            tax_total=tax_total,
            discount_total=discount_total,
            round_off=round_off,
        )
        txn.receipt_items_total = reconcile["items_total"]
        txn.receipt_fees_total = reconcile["fees_total"]
        txn.receipt_discount_total = reconcile["discount_total"]
        txn.receipt_mismatch_amount = reconcile["mismatch_amount"]
        txn.receipt_mismatch_flag = 1 if reconcile["mismatch_flag"] else 0
        txn.updated_at = datetime.now(timezone.utc).isoformat()
        self.db.flush()
        return reconcile

    # ── Product Master Management ─────────────────────────────────────────
    def list_products(
        self,
        search: Optional[str] = None,
        category: Optional[str] = None,
        needs_review: Optional[bool] = None,
    ) -> List[Dict[str, Any]]:
        query = self.db.query(Product)
        if category and category != "All":
            query = query.filter(Product.category == category)
        if needs_review is not None:
            query = query.filter(Product.needs_review == (1 if needs_review else 0))
        if search and search.strip():
            term = f"%{search.strip()}%"
            query = query.filter(
                Product.canonical_name.ilike(term)
                | Product.variant.ilike(term)
                | Product.brand.ilike(term)
                | Product.category.ilike(term)
            )
        products = query.order_by(Product.canonical_name.asc(), Product.variant.asc()).all()

        # Aggregate approved spending per product_id
        rows = (
            self.db.query(
                BillItem.product_id,
                func.coalesce(func.sum(BillItem.line_price), 0.0).label("total_spent"),
                func.count(BillItem.item_id).label("purchase_count"),
                func.coalesce(func.sum(func.coalesce(BillItem.normalized_quantity, BillItem.quantity, 1.0)), 0.0).label("total_qty"),
                func.max(func.coalesce(Transaction.transaction_date, func.substr(Transaction.sms_timestamp, 1, 10))).label("last_date"),
            )
            .join(Transaction, BillItem.txn_id == Transaction.txn_id)
            .filter(
                BillItem.product_id.isnot(None),
                Transaction.status == "APPROVED",
                Transaction.is_spend == 1,
            )
            .group_by(BillItem.product_id)
            .all()
        )
        stats_map = {
            r.product_id: {
                "total_spent": round(float(r.total_spent or 0.0), 2),
                "purchase_count": int(r.purchase_count or 0),
                "total_quantity": round(float(r.total_qty or 0.0), 3),
                "last_purchased_at": r.last_date,
            }
            for r in rows
        }

        alias_counts = {
            pid: cnt
            for pid, cnt in self.db.query(ProductAlias.product_id, func.count(ProductAlias.id))
            .group_by(ProductAlias.product_id)
            .all()
        }

        results = []
        for p in products:
            st = stats_map.get(
                p.product_id,
                {"total_spent": 0.0, "purchase_count": 0, "total_quantity": 0.0, "last_purchased_at": None},
            )
            avg_price = round(st["total_spent"] / st["purchase_count"], 2) if st["purchase_count"] > 0 else 0.0
            results.append({
                "product_id": p.product_id,
                "canonical_name": p.canonical_name,
                "variant": p.variant or "",
                "brand": p.brand or "",
                "category": p.category,
                "category_id": p.category_id,
                "default_unit": p.default_unit or "pcs",
                "needs_review": bool(p.needs_review),
                "total_spent": st["total_spent"],
                "purchase_count": st["purchase_count"],
                "total_quantity": st["total_quantity"],
                "avg_purchase_price": avg_price,
                "last_purchased_at": st["last_purchased_at"],
                "aliases_count": int(alias_counts.get(p.product_id, 0)),
            })
        return results

    def create_product(
        self,
        canonical_name: str,
        category: str,
        variant: str = "",
        brand: str = "",
        default_unit: str = "pcs",
    ) -> Dict[str, Any]:
        clean_name = canonical_name.strip()
        if not clean_name:
            raise ValueError("Product name is required.")
        validated_cat = validate_category_strict(category, db_or_conn=self.db)
        crec = resolve_category_record(validated_cat, db_or_conn=self.db)
        cat_id = crec["category_id"] if crec else "cat_misc"
        clean_variant = (variant or "").strip()
        now_iso = datetime.now(timezone.utc).isoformat()

        existing = (
            self.db.query(Product)
            .filter(
                func.lower(Product.canonical_name) == clean_name.lower(),
                func.lower(Product.variant) == clean_variant.lower(),
            )
            .first()
        )
        if existing:
            raise ValueError(f"Product '{clean_name}' ({clean_variant or 'standard'}) already exists.")

        prod = Product(
            product_id=f"prod_{uuid.uuid4().hex[:12]}",
            canonical_name=clean_name,
            variant=clean_variant,
            brand=(brand or "").strip(),
            category=validated_cat,
            category_id=cat_id,
            default_unit=normalize_unit(default_unit),
            needs_review=1 if validated_cat == "Misc" else 0,
            created_at=now_iso,
            updated_at=now_iso,
        )
        self.db.add(prod)
        alias_key = clean_alias_key(f"{clean_name} {clean_variant}".strip())
        if alias_key:
            existing_alias = (
                self.db.query(ProductAlias).filter(ProductAlias.normalized_alias == alias_key).first()
            )
            if not existing_alias:
                self.db.add(
                    ProductAlias(
                        alias_text=clean_name,
                        normalized_alias=alias_key,
                        product_id=prod.product_id,
                        brand=prod.brand or None,
                        variant=prod.variant or None,
                        category=validated_cat,
                        category_id=cat_id,
                        source="user_correction",
                        confidence=1.0,
                        usage_count=1,
                        created_at=now_iso,
                        updated_at=now_iso,
                    )
                )
        self.db.commit()
        self.db.refresh(prod)
        return {
            "product_id": prod.product_id,
            "canonical_name": prod.canonical_name,
            "variant": prod.variant,
            "brand": prod.brand,
            "category": prod.category,
            "category_id": prod.category_id,
            "default_unit": prod.default_unit,
            "needs_review": bool(prod.needs_review),
        }

    def update_product(self, product_id: str, data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        prod = self.db.query(Product).filter(Product.product_id == product_id).first()
        if not prod:
            return None
        now_iso = datetime.now(timezone.utc).isoformat()

        if "canonical_name" in data and data["canonical_name"] is not None:
            cleaned = str(data["canonical_name"]).strip()
            if not cleaned:
                raise ValueError("Product name cannot be empty.")
            prod.canonical_name = cleaned
        if "variant" in data and data["variant"] is not None:
            prod.variant = str(data["variant"]).strip()
        if "brand" in data and data["brand"] is not None:
            prod.brand = str(data["brand"]).strip()
        if "category" in data and data["category"] is not None:
            cat_name = validate_category_strict(data["category"], db_or_conn=self.db)
            crec = resolve_category_record(cat_name, db_or_conn=self.db)
            prod.category = cat_name
            prod.category_id = crec["category_id"] if crec else "cat_misc"
            if prod.category != "Misc":
                prod.needs_review = 0
        if "default_unit" in data and data["default_unit"] is not None:
            prod.default_unit = normalize_unit(data["default_unit"])
        if "needs_review" in data and data["needs_review"] is not None:
            prod.needs_review = 1 if data["needs_review"] else 0

        prod.updated_at = now_iso

        # Propagate canonical name updates to linked unverified bill_items (preserve explicit item overrides)
        linked_items = self.db.query(BillItem).filter(BillItem.product_id == product_id).all()
        for itm in linked_items:
            itm.normalized_name = prod.canonical_name
            itm.item_name = prod.canonical_name
            if not itm.verified_by_user:
                itm.category = prod.category
                itm.category_id = prod.category_id
            if prod.variant:
                itm.variant = prod.variant
            itm.updated_at = now_iso

        # Update aliases to reflect user correction
        for alias in self.db.query(ProductAlias).filter(ProductAlias.product_id == product_id).all():
            alias.category = prod.category
            alias.category_id = prod.category_id
            alias.variant = prod.variant or None
            alias.source = "user_correction"
            alias.updated_at = now_iso

        self.db.commit()
        return {
            "product_id": prod.product_id,
            "canonical_name": prod.canonical_name,
            "variant": prod.variant,
            "brand": prod.brand,
            "category": prod.category,
            "category_id": prod.category_id,
            "default_unit": prod.default_unit,
            "needs_review": bool(prod.needs_review),
        }

    def merge_products(self, source_product_ids: List[str], target_product_id: str) -> Dict[str, Any]:
        target = self.db.query(Product).filter(Product.product_id == target_product_id).first()
        if not target:
            raise ValueError(f"Target product '{target_product_id}' not found.")

        source_ids = [pid for pid in source_product_ids if pid and pid != target_product_id]
        if not source_ids:
            raise ValueError("Select at least one source product different from the target product.")

        now_iso = datetime.now(timezone.utc).isoformat()
        moved_items = 0
        moved_aliases = 0

        for src_id in source_ids:
            src = self.db.query(Product).filter(Product.product_id == src_id).first()
            if not src:
                continue

            # Repoint bill items to target product
            items = self.db.query(BillItem).filter(BillItem.product_id == src_id).all()
            for itm in items:
                itm.product_id = target.product_id
                itm.normalized_name = target.canonical_name
                itm.item_name = target.canonical_name
                if not itm.verified_by_user:
                    itm.category = target.category
                    itm.category_id = target.category_id
                if target.variant:
                    itm.variant = target.variant
                itm.verified_by_user = 1
                itm.updated_at = now_iso
                moved_items += 1

            # Repoint aliases to target product (handle unique normalized_alias conflicts safely)
            aliases = self.db.query(ProductAlias).filter(ProductAlias.product_id == src_id).all()
            for al in aliases:
                al.product_id = target.product_id
                al.category = target.category
                al.category_id = target.category_id
                al.variant = target.variant or None
                al.source = "user_correction"
                al.updated_at = now_iso
                moved_aliases += 1

            # Record source's old canonical name as an alias for future receipts
            src_alias_key = clean_alias_key(f"{src.canonical_name} {src.variant}".strip())
            if src_alias_key:
                existing_al = (
                    self.db.query(ProductAlias).filter(ProductAlias.normalized_alias == src_alias_key).first()
                )
                if existing_al:
                    existing_al.product_id = target.product_id
                    existing_al.source = "user_correction"
                    existing_al.category = target.category
                    existing_al.category_id = target.category_id
                    existing_al.updated_at = now_iso
                else:
                    self.db.add(
                        ProductAlias(
                            alias_text=src.canonical_name,
                            normalized_alias=src_alias_key,
                            product_id=target.product_id,
                            variant=target.variant or None,
                            category=target.category,
                            category_id=target.category_id,
                            source="user_correction",
                            confidence=1.0,
                            usage_count=1,
                            created_at=now_iso,
                            updated_at=now_iso,
                        )
                    )
                    moved_aliases += 1

            self.db.flush()
            self.db.query(Product).filter(Product.product_id == src_id).delete(synchronize_session=False)

        self.db.commit()
        return {
            "ok": True,
            "target_product_id": target.product_id,
            "target_name": target.canonical_name,
            "merged_count": len(source_ids),
            "moved_items": moved_items,
            "moved_aliases": moved_aliases,
        }

    def update_receipt_item(self, item_id: str, data: Dict[str, Any], save_alias: bool = True) -> Optional[Dict[str, Any]]:
        itm = self.db.query(BillItem).filter(BillItem.item_id == item_id).first()
        if not itm:
            return None

        now_iso = datetime.now(timezone.utc).isoformat()
        orig_desc = itm.original_description or itm.item_name

        new_name = (
            str(data.get("normalized_name") or data.get("item_name") or itm.normalized_name or itm.item_name).strip()
        )
        new_cat = (
            validate_category_strict(data["category"], db_or_conn=self.db)
            if data.get("category") is not None
            else (itm.category or "Misc")
        )
        crec = resolve_category_record(new_cat, db_or_conn=self.db)
        new_cat_id = crec["category_id"] if crec else "cat_misc"
        new_variant = str(data["variant"]).strip() if data.get("variant") is not None else (itm.variant or "")
        new_brand = str(data["brand"]).strip() if data.get("brand") is not None else (itm.brand or "")
        new_qty = float(data["quantity"]) if data.get("quantity") is not None else float(itm.quantity or 1.0)
        new_unit = normalize_unit(data["unit"]) if data.get("unit") is not None else normalize_unit(itm.unit)
        new_price = float(data["line_price"]) if data.get("line_price") is not None else float(itm.line_price or 0.0)
        new_type = str(data.get("item_type") or itm.item_type or "PRODUCT").upper()

        norm_qty, norm_unit = to_base_quantity_and_unit(new_qty, new_unit)
        unit_price = round(new_price / new_qty, 2) if new_qty > 0 else round(new_price, 2)

        itm.original_description = orig_desc
        itm.normalized_name = new_name
        itm.item_name = new_name
        itm.category = new_cat
        itm.category_id = new_cat_id
        itm.variant = new_variant or None
        itm.brand = new_brand or None
        itm.quantity = new_qty
        itm.unit = new_unit
        itm.normalized_quantity = norm_qty
        itm.normalized_unit = norm_unit
        itm.unit_price = unit_price
        itm.line_price = round(new_price, 2)
        itm.item_type = new_type
        itm.verified_by_user = 1 if data.get("verified_by_user", True) else 0
        itm.updated_at = now_iso

        if new_type == "PRODUCT":
            prod = _find_or_create_product_sqlalchemy(
                self.db,
                canonical_name=new_name,
                variant=new_variant,
                brand=new_brand,
                category=new_cat,
                default_unit=norm_unit,
                now_iso=now_iso,
            )
            prod.category = new_cat
            prod.category_id = new_cat_id
            if new_cat != "Misc":
                prod.needs_review = 0
            prod.updated_at = now_iso
            itm.product_id = prod.product_id

            if save_alias and orig_desc:
                alias_key = clean_alias_key(orig_desc)
                if alias_key:
                    existing_al = (
                        self.db.query(ProductAlias).filter(ProductAlias.normalized_alias == alias_key).first()
                    )
                    if existing_al:
                        existing_al.product_id = prod.product_id
                        existing_al.brand = new_brand or None
                        existing_al.variant = new_variant or None
                        existing_al.category = new_cat
                        existing_al.category_id = new_cat_id
                        existing_al.source = "user_correction"
                        existing_al.confidence = 1.0
                        existing_al.updated_at = now_iso
                    else:
                        self.db.add(
                            ProductAlias(
                                alias_text=orig_desc,
                                normalized_alias=alias_key,
                                product_id=prod.product_id,
                                brand=new_brand or None,
                                variant=new_variant or None,
                                category=new_cat,
                                category_id=new_cat_id,
                                source="user_correction",
                                confidence=1.0,
                                usage_count=1,
                                created_at=now_iso,
                                updated_at=now_iso,
                            )
                        )

        self.db.flush()
        reconcile = self.recalculate_transaction_receipt(itm.txn_id)
        self.db.commit()
        return {
            "item_id": itm.item_id,
            "txn_id": itm.txn_id,
            "item_name": itm.item_name,
            "original_description": itm.original_description,
            "normalized_name": itm.normalized_name,
            "product_id": itm.product_id,
            "brand": itm.brand,
            "variant": itm.variant,
            "category": itm.category,
            "category_id": itm.category_id,
            "quantity": itm.quantity,
            "unit": itm.unit,
            "normalized_quantity": itm.normalized_quantity,
            "normalized_unit": itm.normalized_unit,
            "unit_price": itm.unit_price,
            "line_price": itm.line_price,
            "item_type": itm.item_type,
            "verified_by_user": bool(itm.verified_by_user),
            "reconciliation": reconcile,
        }

    def add_receipt_item(self, txn_id: str, data: Dict[str, Any]) -> Dict[str, Any]:
        txn = self.db.query(Transaction).filter(Transaction.txn_id == txn_id).first()
        if not txn:
            raise ValueError(f"Transaction '{txn_id}' not found.")
        res = self.save_transaction_items(
            txn_id=txn_id,
            raw_items=[{**data, "verified_by_user": True}],
            bill_link=txn.bill_link or "",
            replace_existing=False,
        )
        return res

    def delete_receipt_item(self, item_id: str) -> Optional[Dict[str, Any]]:
        itm = self.db.query(BillItem).filter(BillItem.item_id == item_id).first()
        if not itm:
            return None
        txn_id = itm.txn_id
        self.db.delete(itm)
        self.db.flush()
        reconcile = self.recalculate_transaction_receipt(txn_id)
        self.db.commit()
        return {"ok": True, "deleted_item_id": item_id, "txn_id": txn_id, "reconciliation": reconcile}

    def set_bill_adjustments(
        self,
        txn_id: str,
        gst: float = 0.0,
        fees: float = 0.0,
        discount: float = 0.0,
    ) -> Optional[Dict[str, Any]]:
        """
        Replace non-product adjustment lines (TAX/FEE/DISCOUNT) with up to 3 clean generic
        buckets (`GST / Taxes`, `Fees & Charges`, `Discounts / Offers`) and recalculate totals.
        """
        txn = self.db.query(Transaction).filter(Transaction.txn_id == txn_id).first()
        if not txn:
            return None

        self.db.query(BillItem).filter(
            BillItem.txn_id == txn_id,
            BillItem.item_type.in_(["TAX", "FEE", "DISCOUNT", "ADJUSTMENT"]),
        ).delete(synchronize_session=False)
        self.db.flush()

        now_iso = datetime.now(timezone.utc).isoformat()
        cat_name = txn.category or "Misc"
        crec = resolve_category_record(cat_name, db_or_conn=self.db)
        cat_id = crec["category_id"] if crec else (txn.category_id or "cat_misc")

        specs = [
            ("GST / Taxes", "TAX", round(max(0.0, float(gst or 0.0)), 2)),
            ("Fees & Charges", "FEE", round(max(0.0, float(fees or 0.0)), 2)),
            ("Discounts / Offers", "DISCOUNT", round(max(0.0, float(discount or 0.0)), 2)),
        ]
        created_rows: List[Dict[str, Any]] = []
        for label, itype, amt in specs:
            if amt <= 0.0:
                continue
            item_id = f"{txn_id}_adj_{itype.lower()}_{uuid.uuid4().hex[:4]}"
            b_item = BillItem(
                item_id=item_id,
                txn_id=txn_id,
                item_name=label,
                original_description=label,
                normalized_name=label,
                product_id=None,
                brand=None,
                variant=None,
                category=cat_name,
                category_id=cat_id,
                quantity=1.0,
                unit="pcs",
                normalized_quantity=1.0,
                normalized_unit="pcs",
                unit_price=amt,
                original_amount=amt,
                item_discount=0.0,
                item_tax=None,
                line_price=amt,
                item_type=itype,
                ai_confidence=1.0,
                extraction_source="user_adjusted",
                uncertain_flag=0,
                verified_by_user=1,
                receipt_id=txn.receipt_id,
                bill_link=txn.bill_link or "",
                created_at=now_iso,
                updated_at=now_iso,
            )
            self.db.add(b_item)
            created_rows.append({
                "item_id": item_id,
                "name": label,
                "original_description": label,
                "normalized_name": label,
                "category": cat_name,
                "quantity": 1.0,
                "unit": "pcs",
                "unit_price": amt,
                "line_price": amt,
                "price": amt,
                "item_type": itype,
                "extraction_source": "user_adjusted",
                "verified_by_user": True,
                "uncertain_flag": False,
            })

        self.db.flush()
        reconcile = self.recalculate_transaction_receipt(txn_id)
        # If the user's adjustments (e.g., off-bill card offer / checkout discount / reward redemption)
        # reconcile the net receipt total to the actual bank SMS debit within ₹1, clear the mismatch.
        sms_amt = float(txn.sms_amount or 0.0)
        if sms_amt > 0 and reconcile.get("mismatch_flag"):
            net_items_total = float(reconcile.get("items_total") or 0.0)
            if abs(net_items_total - sms_amt) <= 1.0:
                txn.bill_amount = round(net_items_total, 2)
                if txn.parse_check == "MISMATCH":
                    txn.parse_check = "OK"
                self.db.flush()
                reconcile = self.recalculate_transaction_receipt(txn_id, printed_bill_total=sms_amt)

        self.db.commit()
        return {
            "ok": True,
            "txn_id": txn_id,
            "bill_amount": txn.bill_amount,
            "parse_check": txn.parse_check,
            "adjustments": {
                "gst": round(max(0.0, float(gst or 0.0)), 2),
                "fees": round(max(0.0, float(fees or 0.0)), 2),
                "discount": round(max(0.0, float(discount or 0.0)), 2),
            },
            "adjustment_items": created_rows,
            "reconciliation": reconcile,
        }

    def get_product_history(
        self,
        product_id: str,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        prod = self.db.query(Product).filter(Product.product_id == product_id).first()
        if not prod:
            return None

        q = (
            self.db.query(BillItem, Transaction)
            .join(Transaction, BillItem.txn_id == Transaction.txn_id)
            .filter(
                BillItem.product_id == product_id,
                Transaction.status == "APPROVED",
                Transaction.is_spend == 1,
            )
        )
        if start_date:
            q = q.filter(
                func.coalesce(Transaction.transaction_date, func.substr(Transaction.sms_timestamp, 1, 10)) >= start_date
            )
        if end_date:
            q = q.filter(
                func.coalesce(Transaction.transaction_date, func.substr(Transaction.sms_timestamp, 1, 10)) <= end_date
            )

        rows = q.order_by(
            func.coalesce(Transaction.transaction_date, func.substr(Transaction.sms_timestamp, 1, 10)).desc(),
            BillItem.created_at.desc(),
        ).all()

        purchases = []
        unit_prices: List[float] = []
        line_prices: List[float] = []
        total_spent = 0.0
        unit_totals: Dict[str, float] = {}

        # Group for comparable merchant price comparison: (normalized_unit, variant) -> merchant -> stats
        merchant_buckets: Dict[Tuple[str, str, str], Dict[str, Any]] = {}

        for itm, txn in rows:
            dt = txn.transaction_date or (str(txn.sms_timestamp)[:10] if txn.sms_timestamp else "")
            merch = txn.merchant or "Unknown"
            qty = float(itm.quantity or 1.0)
            unit = normalize_unit(itm.unit)
            norm_qty = float(itm.normalized_quantity) if itm.normalized_quantity is not None else to_base_quantity_and_unit(qty, unit)[0]
            norm_unit = itm.normalized_unit or to_base_quantity_and_unit(qty, unit)[1]
            lp = float(itm.line_price or 0.0)
            up = round(lp / norm_qty, 2) if norm_qty > 0 else round(lp, 2)
            variant_val = (itm.variant or prod.variant or "").strip()

            total_spent += lp
            line_prices.append(lp)
            if norm_qty > 0:
                unit_prices.append(up)
            unit_totals[norm_unit] = round(unit_totals.get(norm_unit, 0.0) + norm_qty, 3)

            purchases.append({
                "item_id": itm.item_id,
                "txn_id": txn.txn_id,
                "date": dt,
                "merchant": merch,
                "original_description": itm.original_description or itm.item_name,
                "brand": itm.brand or prod.brand or "",
                "variant": variant_val,
                "quantity": qty,
                "unit": unit,
                "normalized_quantity": norm_qty,
                "normalized_unit": norm_unit,
                "unit_price": up,
                "line_price": round(lp, 2),
                "verified_by_user": bool(itm.verified_by_user),
                "bill_link": itm.bill_link or txn.bill_link or "",
            })

            b_key = (merch, norm_unit, variant_val.lower())
            if b_key not in merchant_buckets:
                merchant_buckets[b_key] = {
                    "merchant": merch,
                    "product_name": prod.canonical_name,
                    "variant": variant_val,
                    "unit": norm_unit,
                    "total_spent": 0.0,
                    "total_qty": 0.0,
                    "purchase_count": 0,
                    "latest_unit_price": up,
                    "latest_date": dt,
                }
            mb = merchant_buckets[b_key]
            mb["total_spent"] += lp
            mb["total_qty"] += norm_qty
            mb["purchase_count"] += 1

        merchant_comparison = []
        for mb in merchant_buckets.values():
            avg_up = round(mb["total_spent"] / mb["total_qty"], 2) if mb["total_qty"] > 0 else 0.0
            merchant_comparison.append({
                "merchant": mb["merchant"],
                "product_name": mb["product_name"],
                "variant": mb["variant"],
                "unit": mb["unit"],
                "comparable_unit_label": f"1 {mb['unit']}",
                "avg_unit_price": avg_up,
                "latest_unit_price": mb["latest_unit_price"],
                "latest_date": mb["latest_date"],
                "purchase_count": mb["purchase_count"],
                "total_qty": round(mb["total_qty"], 3),
                "total_spent": round(mb["total_spent"], 2),
            })
        merchant_comparison.sort(key=lambda x: x["avg_unit_price"])

        aliases = [
            {
                "id": a.id,
                "alias_text": a.alias_text,
                "source": a.source,
                "usage_count": a.usage_count,
            }
            for a in self.db.query(ProductAlias).filter(ProductAlias.product_id == product_id).all()
        ]

        return {
            "product": {
                "product_id": prod.product_id,
                "canonical_name": prod.canonical_name,
                "variant": prod.variant or "",
                "brand": prod.brand or "",
                "category": prod.category,
                "category_id": prod.category_id,
                "default_unit": prod.default_unit,
                "needs_review": bool(prod.needs_review),
            },
            "stats": {
                "total_spent": round(total_spent, 2),
                "purchase_count": len(purchases),
                "unit_totals": unit_totals,
                "avg_purchase_price": round(total_spent / len(purchases), 2) if purchases else 0.0,
                "avg_unit_price": round(sum(unit_prices) / len(unit_prices), 2) if unit_prices else 0.0,
                "latest_unit_price": purchases[0]["unit_price"] if purchases else 0.0,
                "latest_price": purchases[0]["line_price"] if purchases else 0.0,
                "min_unit_price": min(unit_prices) if unit_prices else 0.0,
                "max_unit_price": max(unit_prices) if unit_prices else 0.0,
            },
            "purchases": purchases,
            "price_history": [
                {
                    "date": p["date"],
                    "merchant": p["merchant"],
                    "unit_price": p["unit_price"],
                    "line_price": p["line_price"],
                    "quantity": p["normalized_quantity"],
                    "unit": p["normalized_unit"],
                }
                for p in reversed(purchases)
            ],
            "merchant_comparison": merchant_comparison,
            "aliases": aliases,
        }
