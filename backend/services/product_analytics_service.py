"""
Product-Level Spending Analytics Service
Computes:
- Product spending summaries (total spent, quantity, purchase count, average price)
- Monthly product spending comparisons and trend series
- Category -> Micro-category -> Product drilldown hierarchy
- Merchant-level price comparisons (strictly on comparable units & variants)
- Multi-faceted filtering (date range, month, category, micro-category, product, merchant, brand, source)
"""

from typing import Dict, Any, List, Optional, Tuple
import json
from sqlalchemy.orm import Session
from sqlalchemy import func

from backend.core.categories import TRANSACTION_CATEGORIES, MICRO_CATEGORIES
from backend.models.models import Transaction, BillItem, Product, ReceiptRecord
from backend.services.product_normalizer import normalize_unit, to_base_quantity_and_unit


def _classify_source(txn: Transaction) -> str:
    src = (txn.source or "").lower()
    if src == "manual_ui":
        return "Manual"
    if src == "receipt_upload" or txn.bill_file_id or txn.bill_link:
        return "Receipt"
    return "SMS"


class ProductAnalyticsService:
    def __init__(self, db: Session):
        self.db = db

    def get_analytics(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        month: Optional[str] = None,
        category: Optional[str] = None,
        micro_category: Optional[str] = None,
        product: Optional[str] = None,
        merchant: Optional[str] = None,
        brand: Optional[str] = None,
        source: Optional[str] = None,
        include_fees: bool = False,
    ) -> Dict[str, Any]:
        """
        Return comprehensive product-level analytics without double-counting
        transaction amounts and individual item totals.
        """
        q = (
            self.db.query(BillItem, Transaction, Product)
            .join(Transaction, BillItem.txn_id == Transaction.txn_id)
            .outerjoin(Product, BillItem.product_id == Product.product_id)
            .filter(
                Transaction.status == "APPROVED",
                Transaction.is_spend == 1,
            )
        )

        if not include_fees:
            q = q.filter(func.coalesce(BillItem.item_type, "PRODUCT") == "PRODUCT")

        if month and month != "All Months":
            q = q.filter(Transaction.month_key == month)
        if start_date:
            q = q.filter(
                func.coalesce(Transaction.transaction_date, func.substr(Transaction.sms_timestamp, 1, 10)) >= start_date
            )
        if end_date:
            q = q.filter(
                func.coalesce(Transaction.transaction_date, func.substr(Transaction.sms_timestamp, 1, 10)) <= end_date
            )
        if category and category != "All Categories":
            q = q.filter(Transaction.category == category)
        if micro_category and micro_category != "All":
            q = q.filter(BillItem.micro_category == micro_category)
        if merchant and merchant != "All Merchants":
            q = q.filter(Transaction.merchant.ilike(f"%{merchant}%"))
        if brand and brand != "All Brands":
            q = q.filter(func.coalesce(BillItem.brand, Product.brand, "").ilike(f"%{brand}%"))
        if product and product.strip():
            term = f"%{product.strip()}%"
            q = q.filter(
                (BillItem.product_id == product.strip())
                | BillItem.normalized_name.ilike(term)
                | BillItem.item_name.ilike(term)
                | BillItem.original_description.ilike(term)
            )

        rows = q.all()

        # Filter by logical source (SMS / Receipt / Manual)
        filtered_rows = []
        for itm, txn, prod in rows:
            src_label = _classify_source(txn)
            if source and source != "All Sources" and src_label.lower() != source.strip().lower():
                continue
            filtered_rows.append((itm, txn, prod, src_label))

        # Aggregation structures
        product_agg: Dict[str, Dict[str, Any]] = {}
        micro_agg: Dict[str, Dict[str, Any]] = {}
        monthly_prod_agg: Dict[str, Dict[str, Dict[str, float]]] = {}
        monthly_keys_set = set()
        drilldown: Dict[str, Dict[str, Dict[str, Dict[str, Any]]]] = {}
        merchant_cmp_buckets: Dict[Tuple[str, str, str, str], Dict[str, Any]] = {}

        total_product_spend = 0.0
        total_item_discounts = 0.0
        unverified_count = 0
        matched_txn_ids = set()

        for itm, txn, prod, _ in filtered_rows:
            matched_txn_ids.add(txn.txn_id)
            prod_id = itm.product_id or f"raw:{(itm.normalized_name or itm.item_name).lower()}"
            prod_name = (prod.canonical_name if prod else None) or itm.normalized_name or itm.item_name
            variant_val = (itm.variant or (prod.variant if prod else "") or "").strip()
            display_name = f"{prod_name}" if not variant_val or variant_val.lower() in prod_name.lower() else f"{prod_name} ({variant_val})"
            micro_cat = (prod.micro_category if prod else None) or itm.micro_category or "Misc"
            txn_cat = txn.category or "Misc"
            merch = txn.merchant or "Unknown"
            dt = txn.transaction_date or (str(txn.sms_timestamp)[:10] if txn.sms_timestamp else "")
            m_key = txn.month_key or (dt[:7] if dt else "")
            qty = float(itm.quantity or 1.0)
            unit = normalize_unit(itm.unit)
            norm_qty = float(itm.normalized_quantity) if itm.normalized_quantity is not None else to_base_quantity_and_unit(qty, unit)[0]
            norm_unit = itm.normalized_unit or to_base_quantity_and_unit(qty, unit)[1]
            lp = float(itm.line_price or 0.0)
            item_disc = float(itm.item_discount or 0.0)
            up = round(lp / norm_qty, 2) if norm_qty > 0 else round(lp, 2)

            total_product_spend += lp
            total_item_discounts += item_disc
            if not itm.verified_by_user:
                unverified_count += 1

            # 1. Product summary
            if prod_id not in product_agg:
                product_agg[prod_id] = {
                    "product_id": prod_id,
                    "product_name": prod_name,
                    "display_name": display_name,
                    "variant": variant_val,
                    "micro_category": micro_cat,
                    "total_spent": 0.0,
                    "total_item_discount": 0.0,
                    "purchase_count": 0,
                    "unit_totals": {},
                    "unit_prices": [],
                    "merchants": {},
                    "last_purchased_at": dt,
                    "txn_ids": set(),
                }
            pa = product_agg[prod_id]
            pa["total_spent"] += lp
            pa["total_item_discount"] += item_disc
            pa["purchase_count"] += 1
            pa["unit_totals"][norm_unit] = round(pa["unit_totals"].get(norm_unit, 0.0) + norm_qty, 3)
            if norm_qty > 0:
                pa["unit_prices"].append(up)
            pa["merchants"][merch] = pa["merchants"].get(merch, 0.0) + lp
            pa["txn_ids"].add(txn.txn_id)
            if dt and (not pa["last_purchased_at"] or dt > pa["last_purchased_at"]):
                pa["last_purchased_at"] = dt

            # 2. Micro-category breakdown
            if micro_cat not in micro_agg:
                micro_agg[micro_cat] = {
                    "micro_category": micro_cat,
                    "spent": 0.0,
                    "item_count": 0,
                    "product_ids": set(),
                }
            ma = micro_agg[micro_cat]
            ma["spent"] += lp
            ma["item_count"] += 1
            ma["product_ids"].add(prod_id)

            # 3. Monthly comparison
            if m_key:
                monthly_keys_set.add(m_key)
                if prod_id not in monthly_prod_agg:
                    monthly_prod_agg[prod_id] = {"_meta": {"product_name": display_name, "micro_category": micro_cat}, "months": {}, "qty": {}}
                monthly_prod_agg[prod_id]["months"][m_key] = round(
                    monthly_prod_agg[prod_id]["months"].get(m_key, 0.0) + lp, 2
                )
                monthly_prod_agg[prod_id]["qty"][m_key] = round(
                    monthly_prod_agg[prod_id]["qty"].get(m_key, 0.0) + norm_qty, 3
                )

            # 4. Drilldown Tree: Transaction Category -> Micro-category -> Product
            cat_node = drilldown.setdefault(txn_cat, {})
            micro_node = cat_node.setdefault(micro_cat, {})
            prod_node = micro_node.setdefault(
                prod_id,
                {
                    "product_id": prod_id,
                    "product_name": display_name,
                    "spent": 0.0,
                    "purchases": 0,
                    "unit_totals": {},
                },
            )
            prod_node["spent"] += lp
            prod_node["purchases"] += 1
            prod_node["unit_totals"][norm_unit] = round(prod_node["unit_totals"].get(norm_unit, 0.0) + norm_qty, 3)

            # 5. Merchant comparison (strictly comparable product + variant + normalized_unit)
            mc_key = (prod_id, variant_val.lower(), norm_unit, merch)
            if mc_key not in merchant_cmp_buckets:
                merchant_cmp_buckets[mc_key] = {
                    "product_id": prod_id,
                    "product_name": display_name,
                    "variant": variant_val,
                    "unit": norm_unit,
                    "merchant": merch,
                    "total_spent": 0.0,
                    "total_qty": 0.0,
                    "purchases": 0,
                    "latest_date": dt,
                    "latest_unit_price": round(lp / norm_qty, 2) if norm_qty > 0 else round(lp, 2),
                }
            mcb = merchant_cmp_buckets[mc_key]
            mcb["total_spent"] += lp
            mcb["total_qty"] += norm_qty
            mcb["purchases"] += 1
            if dt and (not mcb["latest_date"] or dt >= mcb["latest_date"]):
                mcb["latest_date"] = dt
                mcb["latest_unit_price"] = round(lp / norm_qty, 2) if norm_qty > 0 else round(lp, 2)

        # Format Product Summary
        product_summary = []
        for pa in product_agg.values():
            unit_totals = pa["unit_totals"]
            primary_unit = max(unit_totals.items(), key=lambda kv: kv[1])[0] if unit_totals else "pcs"
            total_qty = unit_totals.get(primary_unit, 0.0)
            formatted_qty = " + ".join(f"{q:g} {u}" for u, q in unit_totals.items())
            top_merch = max(pa["merchants"].items(), key=lambda kv: kv[1])[0] if pa["merchants"] else "Unknown"
            product_summary.append({
                "product_id": pa["product_id"],
                "product_name": pa["product_name"],
                "display_name": pa["display_name"],
                "variant": pa["variant"],
                "micro_category": pa["micro_category"],
                "total_spent": round(pa["total_spent"], 2),
                "item_discount_saved": round(pa["total_item_discount"], 2),
                "purchase_count": pa["purchase_count"],
                "total_quantity": round(total_qty, 3),
                "unit": primary_unit,
                "formatted_quantity": formatted_qty,
                "avg_purchase_price": round(pa["total_spent"] / pa["purchase_count"], 2) if pa["purchase_count"] > 0 else 0.0,
                "avg_unit_price": round(pa["total_spent"] / total_qty, 2) if total_qty > 0 and len(unit_totals) == 1 else None,
                "min_unit_price": min(pa["unit_prices"]) if pa["unit_prices"] else None,
                "max_unit_price": max(pa["unit_prices"]) if pa["unit_prices"] else None,
                "top_merchant": top_merch,
                "last_purchased_at": pa["last_purchased_at"],
            })

        highest_spending = sorted(product_summary, key=lambda x: (-x["total_spent"], -x["purchase_count"]))
        most_frequent = sorted(product_summary, key=lambda x: (-x["purchase_count"], -x["total_spent"]))

        # Format Micro-category breakdown
        micro_breakdown = []
        for ma in micro_agg.values():
            pct = round((ma["spent"] / total_product_spend * 100), 1) if total_product_spend > 0 else 0.0
            micro_breakdown.append({
                "micro_category": ma["micro_category"],
                "spent": round(ma["spent"], 2),
                "percentage": pct,
                "item_count": ma["item_count"],
                "product_count": len(ma["product_ids"]),
            })
        micro_breakdown.sort(key=lambda x: -x["spent"])

        # Format Monthly Comparison
        month_keys = sorted(monthly_keys_set)
        monthly_products = []
        for pa in highest_spending[:12]:
            pid = pa["product_id"]
            mp = monthly_prod_agg.get(pid, {})
            monthly_products.append({
                "product_id": pid,
                "product_name": pa["display_name"],
                "micro_category": pa["micro_category"],
                "total_spent": pa["total_spent"],
                "monthly_spend": {mk: mp.get("months", {}).get(mk, 0.0) for mk in month_keys},
                "monthly_qty": {mk: mp.get("qty", {}).get(mk, 0.0) for mk in month_keys},
            })

        # Format Drilldown Tree
        drilldown_tree = []
        for txn_cat, micro_map in drilldown.items():
            micro_list = []
            cat_spent = 0.0
            for m_cat, prod_map in micro_map.items():
                prods_list = []
                m_spent = 0.0
                for p_val in prod_map.values():
                    m_spent += p_val["spent"]
                    fmt_qty = " + ".join(f"{q:g} {u}" for u, q in p_val["unit_totals"].items())
                    prods_list.append({
                        "product_id": p_val["product_id"],
                        "product_name": p_val["product_name"],
                        "spent": round(p_val["spent"], 2),
                        "purchases": p_val["purchases"],
                        "formatted_quantity": fmt_qty,
                    })
                prods_list.sort(key=lambda x: -x["spent"])
                cat_spent += m_spent
                micro_list.append({
                    "micro_category": m_cat,
                    "spent": round(m_spent, 2),
                    "products": prods_list,
                })
            micro_list.sort(key=lambda x: -x["spent"])
            drilldown_tree.append({
                "category": txn_cat,
                "spent": round(cat_spent, 2),
                "micro_categories": micro_list,
            })
        drilldown_tree.sort(key=lambda x: -x["spent"])

        # Format Comparable Merchant Comparison
        # Group by (product_id, variant, unit) to compute lowest-price merchant per comparable group
        cmp_groups: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = {}
        for mcb in merchant_cmp_buckets.values():
            avg_up = round(mcb["total_spent"] / mcb["total_qty"], 2) if mcb["total_qty"] > 0 else 0.0
            row = {
                "product_id": mcb["product_id"],
                "product_name": mcb["product_name"],
                "variant": mcb["variant"],
                "unit": mcb["unit"],
                "comparable_unit": f"1 {mcb['unit']}",
                "merchant": mcb["merchant"],
                "avg_unit_price": avg_up,
                "latest_unit_price": mcb["latest_unit_price"],
                "purchases": mcb["purchases"],
                "total_qty": round(mcb["total_qty"], 3),
                "total_spent": round(mcb["total_spent"], 2),
            }
            cmp_groups.setdefault((mcb["product_id"], mcb["variant"], mcb["unit"]), []).append(row)

        merchant_comparison = []
        for group_rows in cmp_groups.values():
            group_rows.sort(key=lambda r: r["avg_unit_price"])
            min_price = group_rows[0]["avg_unit_price"] if group_rows else 0.0
            for idx, r in enumerate(group_rows):
                r["is_best_price"] = len(group_rows) > 1 and r["avg_unit_price"] == min_price
                merchant_comparison.append(r)

        # Count legacy / unitemised approved transactions so users understand coverage
        unitemised_txns_count = (
            self.db.query(Transaction)
            .filter(
                Transaction.status == "APPROVED",
                Transaction.is_spend == 1,
                ~Transaction.bill_items.any(),
            )
            .count()
        )

        # Available filter options
        distinct_merchants = sorted(
            {
                r[0]
                for r in self.db.query(Transaction.merchant)
                .filter(Transaction.status == "APPROVED", Transaction.merchant.isnot(None), Transaction.merchant != "")
                .distinct()
                .all()
            }
        )
        distinct_brands = sorted(
            {
                r[0]
                for r in self.db.query(BillItem.brand)
                .filter(BillItem.brand.isnot(None), BillItem.brand != "")
                .distinct()
                .all()
            }
        )

        # Compute receipt-level discounts separately (never arbitrarily allocated to products)
        receipt_discounts_total = 0.0
        discount_by_type: Dict[str, float] = {}
        if total_item_discounts > 0:
            discount_by_type["item"] = round(total_item_discounts, 2)

        if matched_txn_ids:
            rcpts = (
                self.db.query(ReceiptRecord)
                .filter(
                    ReceiptRecord.txn_id.in_(list(matched_txn_ids)),
                    ReceiptRecord.status == "CONFIRMED",
                )
                .all()
            )
            for rr in rcpts:
                receipt_discounts_total += float(rr.receipt_discounts_total or 0.0)
                if rr.discount_breakdown_json:
                    try:
                        for d in json.loads(rr.discount_breakdown_json):
                            if not d.get("allocated_to_items"):
                                dtype = str(d.get("type") or "invoice")
                                discount_by_type[dtype] = round(
                                    discount_by_type.get(dtype, 0.0) + float(d.get("amount") or 0.0), 2
                                )
                    except Exception:
                        pass

        total_savings = round(total_item_discounts + receipt_discounts_total, 2)

        return {
            "summary": {
                "total_product_spend": round(total_product_spend, 2),
                "total_item_discounts": round(total_item_discounts, 2),
                "total_receipt_discounts": round(receipt_discounts_total, 2),
                "total_savings": total_savings,
                "discount_by_type": discount_by_type,
                "distinct_products": len(product_summary),
                "total_items": len(filtered_rows),
                "unverified_items": unverified_count,
                "unitemised_transactions": unitemised_txns_count,
                "top_product": highest_spending[0] if highest_spending else None,
                "most_frequent_product": most_frequent[0] if most_frequent else None,
            },
            "products": highest_spending,
            "most_frequent": most_frequent[:10],
            "micro_categories": micro_breakdown,
            "monthly_comparison": {
                "months": month_keys,
                "products": monthly_products,
            },
            "drilldown": drilldown_tree,
            "merchant_comparison": merchant_comparison,
            "filter_options": {
                "categories": list(TRANSACTION_CATEGORIES),
                "micro_categories": list(MICRO_CATEGORIES),
                "merchants": distinct_merchants,
                "brands": distinct_brands,
                "sources": ["SMS", "Receipt", "Manual"],
            },
        }
