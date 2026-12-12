"""
Payment Method, Card/UPI Account, and Savings Analytics Service
Computes:
- Card vs UPI vs NetBanking/Cash spend breakdown
- Per-card & per-UPI-account spend, GST, fees, and discount savings
- Accurate discount deduplication between bill-level DISCOUNT rows and MRP item_discount
- Monthly & daily series plus category mix under selected payment/card/date filters
"""

from collections import defaultdict
from typing import Dict, Any, List, Optional
from sqlalchemy.orm import Session
from sqlalchemy import desc, func

from backend.core.categories import get_all_categories
from backend.models.models import Transaction, BillItem
from backend.services.sms_parser import normalize_masked_account, resolve_payment_account


def _txn_date_str(txn: Transaction) -> str:
    if txn.transaction_date:
        return str(txn.transaction_date)[:10]
    if txn.sms_timestamp:
        return str(txn.sms_timestamp)[:10]
    return ""


def compute_txn_adjustments_and_savings(
    txn: Transaction,
    items: List[BillItem],
) -> Dict[str, float]:
    """
    Compute per-transaction GST, fees, bill-level discounts (coupons/card offers/rewards),
    and non-overlapping MRP item-level savings without double-counting.
    """
    gst_amt = 0.0
    fee_amt = 0.0
    adj_disc = 0.0
    has_tax_row = False
    has_fee_row = False
    has_disc_row = False
    raw_item_disc = 0.0

    for itm in items:
        itype = (itm.item_type or "PRODUCT").upper()
        lp = float(itm.line_price or 0.0)
        if itype == "TAX":
            has_tax_row = True
            gst_amt += max(0.0, lp)
        elif itype in ("FEE", "ADJUSTMENT"):
            has_fee_row = True
            fee_amt += lp
        elif itype == "DISCOUNT":
            has_disc_row = True
            adj_disc += abs(lp)
        else:
            idisc = float(itm.item_discount or 0.0)
            if idisc > 0:
                raw_item_disc += idisc

    if not has_tax_row and not has_fee_row and float(txn.receipt_fees_total or 0.0) > 0:
        fee_amt = float(txn.receipt_fees_total or 0.0)

    bill_disc = adj_disc if has_disc_row else float(txn.receipt_discount_total or 0.0)
    bill_disc = round(max(0.0, bill_disc), 2)

    # Avoid double-counting coupons that were copied onto item.item_discount alongside a bill-level DISCOUNT line
    if bill_disc <= 0.0:
        item_disc = round(max(0.0, raw_item_disc), 2)
    elif raw_item_disc > bill_disc + 0.05:
        item_disc = round(raw_item_disc - bill_disc, 2)
    else:
        item_disc = 0.0

    gst_amt = round(max(0.0, gst_amt), 2)
    fee_amt = round(max(0.0, fee_amt), 2)
    total_saved = round(bill_disc + item_disc, 2)
    return {
        "gst_total": gst_amt,
        "fees_total": fee_amt,
        "bill_discounts": bill_disc,
        "item_discounts": item_disc,
        "total_saved": total_saved,
        "has_adjustments": bool(has_tax_row or has_fee_row or has_disc_row or gst_amt > 0 or fee_amt > 0 or total_saved > 0),
    }


class PaymentAnalyticsService:
    def __init__(self, db: Session):
        self.db = db

    def get_analytics(
        self,
        month: Optional[str] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        payment_mode: Optional[str] = None,
        account_key: Optional[str] = None,
        category: Optional[str] = None,
        status: str = "APPROVED",
    ) -> Dict[str, Any]:
        eff_status = (status or "APPROVED").strip().upper()
        base_q = self.db.query(Transaction).filter(Transaction.is_spend == 1)
        if eff_status == "PENDING":
            base_q = base_q.filter(
                Transaction.status.in_(["WAITING_INPUT", "READY_FOR_AI", "PROCESSING", "PENDING_APPROVAL"])
            )
        elif eff_status != "ALL":
            base_q = base_q.filter(Transaction.status == eff_status)

        all_txns = base_q.order_by(
            desc(func.coalesce(Transaction.transaction_date, func.substr(Transaction.sms_timestamp, 1, 10))),
            desc(Transaction.created_at),
        ).all()

        # Build filter options across all spend transactions in this status scope
        month_set = set()
        mode_set = set()
        account_meta_map: Dict[str, Dict[str, Any]] = {}
        for t in all_txns:
            mk = t.month_key or (_txn_date_str(t)[:7] if _txn_date_str(t) else "")
            if mk:
                month_set.add(mk)
            acc_key, acc_label, norm_mode = resolve_payment_account(
                t.payment_mode, t.bank_name, t.masked_account
            )
            mode_set.add(norm_mode)
            amt = float(t.final_amount if t.final_amount is not None else (t.sms_amount or 0.0))
            if acc_key not in account_meta_map:
                account_meta_map[acc_key] = {
                    "account_key": acc_key,
                    "label": acc_label,
                    "payment_mode": norm_mode,
                    "bank_name": t.bank_name,
                    "masked_account": normalize_masked_account(t.masked_account),
                    "total_spent": 0.0,
                    "txn_count": 0,
                }
            account_meta_map[acc_key]["total_spent"] += amt
            account_meta_map[acc_key]["txn_count"] += 1

        # Apply active filters
        norm_filter_mode = (
            None
            if not payment_mode or payment_mode in ("All", "All Modes", "All Payment Modes")
            else payment_mode.strip().lower()
        )
        norm_filter_acc = (
            None
            if not account_key or account_key in ("All", "All Accounts", "All Cards & Accounts")
            else account_key.strip()
        )
        norm_filter_cat = (
            None
            if not category or category in ("All", "All Categories")
            else category.strip()
        )

        filtered_txns: List[Transaction] = []
        for t in all_txns:
            dt = _txn_date_str(t)
            mk = t.month_key or (dt[:7] if dt else "")
            if month and month != "All Months" and mk != month:
                continue
            if start_date and dt and dt < start_date:
                continue
            if end_date and dt and dt > end_date:
                continue
            if norm_filter_cat and (t.category or "Misc") != norm_filter_cat:
                continue
            acc_key, _, norm_mode = resolve_payment_account(t.payment_mode, t.bank_name, t.masked_account)
            if norm_filter_mode and norm_mode.lower() != norm_filter_mode:
                continue
            if norm_filter_acc and acc_key != norm_filter_acc:
                continue
            filtered_txns.append(t)

        # Fetch all BillItems for filtered transactions in one query
        items_by_txn: Dict[str, List[BillItem]] = defaultdict(list)
        if filtered_txns:
            txn_ids = [t.txn_id for t in filtered_txns]
            for itm in self.db.query(BillItem).filter(BillItem.txn_id.in_(txn_ids)).all():
                items_by_txn[itm.txn_id].append(itm)

        total_spent = 0.0
        total_bill_disc = 0.0
        total_item_disc = 0.0
        total_gst = 0.0
        total_fees = 0.0

        mode_agg: Dict[str, Dict[str, Any]] = {}
        acc_agg: Dict[str, Dict[str, Any]] = {}
        monthly_agg: Dict[str, Dict[str, Any]] = {}
        daily_agg: Dict[str, Dict[str, Any]] = {}
        cat_agg: Dict[str, Dict[str, Any]] = {}
        bills_out: List[Dict[str, Any]] = []

        for t in filtered_txns:
            dt = _txn_date_str(t)
            mk = t.month_key or (dt[:7] if dt else "Unknown")
            amt = round(float(t.final_amount if t.final_amount is not None else (t.sms_amount or 0.0)), 2)
            cat_name = t.category or "Misc"
            merch_name = t.merchant or "Unknown"
            acc_key, acc_label, norm_mode = resolve_payment_account(t.payment_mode, t.bank_name, t.masked_account)

            adj = compute_txn_adjustments_and_savings(t, items_by_txn.get(t.txn_id, []))

            total_spent += amt
            total_bill_disc += adj["bill_discounts"]
            total_item_disc += adj["item_discounts"]
            total_gst += adj["gst_total"]
            total_fees += adj["fees_total"]

            # Mode aggregation
            if norm_mode not in mode_agg:
                mode_agg[norm_mode] = {
                    "mode": norm_mode,
                    "txn_count": 0,
                    "total_spent": 0.0,
                    "bill_discounts": 0.0,
                    "item_discounts": 0.0,
                    "total_saved": 0.0,
                    "gst_total": 0.0,
                    "fees_total": 0.0,
                }
            m_rec = mode_agg[norm_mode]
            m_rec["txn_count"] += 1
            m_rec["total_spent"] += amt
            m_rec["bill_discounts"] += adj["bill_discounts"]
            m_rec["item_discounts"] += adj["item_discounts"]
            m_rec["total_saved"] += adj["total_saved"]
            m_rec["gst_total"] += adj["gst_total"]
            m_rec["fees_total"] += adj["fees_total"]

            # Account aggregation
            if acc_key not in acc_agg:
                acc_agg[acc_key] = {
                    "account_key": acc_key,
                    "label": acc_label,
                    "payment_mode": norm_mode,
                    "bank_name": t.bank_name,
                    "masked_account": normalize_masked_account(t.masked_account),
                    "txn_count": 0,
                    "total_spent": 0.0,
                    "bill_discounts": 0.0,
                    "item_discounts": 0.0,
                    "total_saved": 0.0,
                    "gst_total": 0.0,
                    "fees_total": 0.0,
                    "_cats": defaultdict(float),
                    "_merchants": defaultdict(float),
                }
            a_rec = acc_agg[acc_key]
            a_rec["txn_count"] += 1
            a_rec["total_spent"] += amt
            a_rec["bill_discounts"] += adj["bill_discounts"]
            a_rec["item_discounts"] += adj["item_discounts"]
            a_rec["total_saved"] += adj["total_saved"]
            a_rec["gst_total"] += adj["gst_total"]
            a_rec["fees_total"] += adj["fees_total"]
            a_rec["_cats"][cat_name] += amt
            a_rec["_merchants"][merch_name] += amt

            # Monthly series
            if mk not in monthly_agg:
                monthly_agg[mk] = {
                    "month_key": mk,
                    "Card": 0.0,
                    "UPI": 0.0,
                    "Other": 0.0,
                    "total_spent": 0.0,
                    "total_saved": 0.0,
                    "gst_total": 0.0,
                    "fees_total": 0.0,
                    "txn_count": 0,
                }
            mo_rec = monthly_agg[mk]
            bucket = "Card" if norm_mode == "Card" else ("UPI" if norm_mode == "UPI" else "Other")
            mo_rec[bucket] += amt
            mo_rec["total_spent"] += amt
            mo_rec["total_saved"] += adj["total_saved"]
            mo_rec["gst_total"] += adj["gst_total"]
            mo_rec["fees_total"] += adj["fees_total"]
            mo_rec["txn_count"] += 1

            # Daily series
            if dt:
                if dt not in daily_agg:
                    daily_agg[dt] = {
                        "date": dt,
                        "Card": 0.0,
                        "UPI": 0.0,
                        "Other": 0.0,
                        "total_spent": 0.0,
                        "total_saved": 0.0,
                    }
                d_rec = daily_agg[dt]
                d_rec[bucket] += amt
                d_rec["total_spent"] += amt
                d_rec["total_saved"] += adj["total_saved"]

            # Category breakdown
            if cat_name not in cat_agg:
                cat_agg[cat_name] = {"category": cat_name, "spent": 0.0, "count": 0, "total_saved": 0.0}
            cat_agg[cat_name]["spent"] += amt
            cat_agg[cat_name]["count"] += 1
            cat_agg[cat_name]["total_saved"] += adj["total_saved"]

            bills_out.append({
                "txn_id": t.txn_id,
                "date": dt or None,
                "merchant": merch_name,
                "category": cat_name,
                "payment_mode": norm_mode,
                "bank_name": t.bank_name,
                "masked_account": normalize_masked_account(t.masked_account),
                "account_key": acc_key,
                "account_label": acc_label,
                "amount": amt,
                "bill_amount": float(t.bill_amount) if t.bill_amount is not None else None,
                "gst_total": adj["gst_total"],
                "fees_total": adj["fees_total"],
                "bill_discounts": adj["bill_discounts"],
                "item_discounts": adj["item_discounts"],
                "total_saved": adj["total_saved"],
                "has_receipt": bool(t.bill_file_id or t.bill_link),
                "has_adjustments": adj["has_adjustments"],
                "status": t.status,
            })

        total_saved = round(total_bill_disc + total_item_disc, 2)
        total_spent_r = round(total_spent, 2)
        taxes_and_fees_r = round(total_gst + total_fees, 2)
        savings_rate_pct = (
            round((total_saved / (total_spent_r + total_saved)) * 100, 1)
            if (total_spent_r + total_saved) > 0
            else 0.0
        )

        mode_breakdown = []
        for m in mode_agg.values():
            m_spent = round(m["total_spent"], 2)
            m_saved = round(m["total_saved"], 2)
            mode_breakdown.append({
                "mode": m["mode"],
                "txn_count": m["txn_count"],
                "total_spent": m_spent,
                "share_pct": round((m_spent / total_spent_r) * 100, 1) if total_spent_r > 0 else 0.0,
                "avg_txn": round(m_spent / m["txn_count"], 2) if m["txn_count"] > 0 else 0.0,
                "bill_discounts": round(m["bill_discounts"], 2),
                "item_discounts": round(m["item_discounts"], 2),
                "total_saved": m_saved,
                "savings_rate_pct": round((m_saved / (m_spent + m_saved)) * 100, 1) if (m_spent + m_saved) > 0 else 0.0,
                "gst_total": round(m["gst_total"], 2),
                "fees_total": round(m["fees_total"], 2),
            })
        mode_breakdown.sort(key=lambda x: x["total_spent"], reverse=True)

        account_breakdown = []
        for a in acc_agg.values():
            a_spent = round(a["total_spent"], 2)
            a_saved = round(a["total_saved"], 2)
            top_cats = [
                {"category": k, "spent": round(v, 2)}
                for k, v in sorted(a["_cats"].items(), key=lambda kv: kv[1], reverse=True)[:3]
            ]
            top_merchs = [
                {"merchant": k, "spent": round(v, 2)}
                for k, v in sorted(a["_merchants"].items(), key=lambda kv: kv[1], reverse=True)[:3]
            ]
            account_breakdown.append({
                "account_key": a["account_key"],
                "label": a["label"],
                "payment_mode": a["payment_mode"],
                "bank_name": a["bank_name"],
                "masked_account": a["masked_account"],
                "txn_count": a["txn_count"],
                "total_spent": a_spent,
                "share_pct": round((a_spent / total_spent_r) * 100, 1) if total_spent_r > 0 else 0.0,
                "avg_txn": round(a_spent / a["txn_count"], 2) if a["txn_count"] > 0 else 0.0,
                "bill_discounts": round(a["bill_discounts"], 2),
                "item_discounts": round(a["item_discounts"], 2),
                "total_saved": a_saved,
                "savings_rate_pct": round((a_saved / (a_spent + a_saved)) * 100, 1) if (a_spent + a_saved) > 0 else 0.0,
                "gst_total": round(a["gst_total"], 2),
                "fees_total": round(a["fees_total"], 2),
                "top_categories": top_cats,
                "top_merchants": top_merchs,
            })
        account_breakdown.sort(key=lambda x: x["total_spent"], reverse=True)

        monthly_series = [
            {
                "month_key": mk,
                "Card": round(v["Card"], 2),
                "UPI": round(v["UPI"], 2),
                "Other": round(v["Other"], 2),
                "total_spent": round(v["total_spent"], 2),
                "total_saved": round(v["total_saved"], 2),
                "gst_total": round(v["gst_total"], 2),
                "fees_total": round(v["fees_total"], 2),
                "txn_count": v["txn_count"],
            }
            for mk, v in sorted(monthly_agg.items(), key=lambda kv: kv[0])
        ]

        daily_series = [
            {
                "date": dt,
                "Card": round(v["Card"], 2),
                "UPI": round(v["UPI"], 2),
                "Other": round(v["Other"], 2),
                "total_spent": round(v["total_spent"], 2),
                "total_saved": round(v["total_saved"], 2),
            }
            for dt, v in sorted(daily_agg.items(), key=lambda kv: kv[0])
        ]

        category_breakdown = []
        for c in cat_agg.values():
            sp = round(c["spent"], 2)
            category_breakdown.append({
                "category": c["category"],
                "spent": sp,
                "percentage": round((sp / total_spent_r) * 100, 1) if total_spent_r > 0 else 0.0,
                "count": c["count"],
                "total_saved": round(c["total_saved"], 2),
            })
        category_breakdown.sort(key=lambda x: x["spent"], reverse=True)

        card_spent = round(mode_agg.get("Card", {}).get("total_spent", 0.0), 2)
        upi_spent = round(mode_agg.get("UPI", {}).get("total_spent", 0.0), 2)
        other_spent = round(max(0.0, total_spent_r - card_spent - upi_spent), 2)

        top_account = account_breakdown[0] if account_breakdown else None
        top_saving_candidates = [a for a in account_breakdown if a["total_saved"] > 0]
        top_saving_account = (
            max(top_saving_candidates, key=lambda x: x["total_saved"])
            if top_saving_candidates
            else None
        )

        account_options = sorted(
            [
                {**v, "total_spent": round(v["total_spent"], 2)}
                for v in account_meta_map.values()
            ],
            key=lambda x: x["total_spent"],
            reverse=True,
        )

        return {
            "summary": {
                "total_spent": total_spent_r,
                "txn_count": len(filtered_txns),
                "avg_txn": round(total_spent_r / len(filtered_txns), 2) if filtered_txns else 0.0,
                "bill_discounts": round(total_bill_disc, 2),
                "item_discounts": round(total_item_disc, 2),
                "total_saved": total_saved,
                "savings_rate_pct": savings_rate_pct,
                "gst_total": round(total_gst, 2),
                "fees_total": round(total_fees, 2),
                "taxes_and_fees_total": taxes_and_fees_r,
                "card_spent": card_spent,
                "upi_spent": upi_spent,
                "other_spent": other_spent,
                "card_share_pct": round((card_spent / total_spent_r) * 100, 1) if total_spent_r > 0 else 0.0,
                "upi_share_pct": round((upi_spent / total_spent_r) * 100, 1) if total_spent_r > 0 else 0.0,
                "top_account": top_account,
                "top_saving_account": top_saving_account,
            },
            "mode_breakdown": mode_breakdown,
            "account_breakdown": account_breakdown,
            "monthly_series": monthly_series,
            "daily_series": daily_series,
            "category_breakdown": category_breakdown,
            "bills": bills_out[:200],
            "filter_options": {
                "months": sorted(list(month_set), reverse=True),
                "payment_modes": sorted(list(mode_set)),
                "accounts": account_options,
                "categories": get_all_categories(self.db),
            },
        }
