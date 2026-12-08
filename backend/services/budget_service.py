"""
Budget Service
Handles ONE overall monthly expense budget, authoritative spend exclusion rules,
remaining calculation, utilization %, over-budget alerts, and historical trends.
"""

from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import case, func
from sqlalchemy.orm import Session

from backend.core.categories import is_non_spend_category_marker
from backend.core.config import settings
from backend.models.models import Transaction
from backend.repositories.budget_repository import BudgetRepository

_EXCLUDED_SMS_TXN_TYPES = frozenset({
    "CREDIT",
    "REFUND",
    "REVERSAL",
    "TRANSFER",
    "SELF_TRANSFER",
    "CC_PAYMENT",
    "NON_SPEND",
})


class BudgetService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = BudgetRepository(db)

    @staticmethod
    def _effective_amount_expr():
        return func.coalesce(Transaction.final_amount, Transaction.bill_amount, Transaction.sms_amount, 0.0)

    def _is_spend_transaction(self, txn: Transaction) -> bool:
        if str(txn.status or "").upper() != "APPROVED":
            return False
        if int(txn.is_spend or 0) != 1:
            return False
        if is_non_spend_category_marker(txn.category):
            return False
        if str(txn.sms_txn_type or "").strip().upper() in _EXCLUDED_SMS_TXN_TYPES:
            return False
        amt = txn.final_amount if txn.final_amount is not None else (
            txn.bill_amount if txn.bill_amount is not None else txn.sms_amount
        )
        if amt is None or float(amt) <= 0.0:
            return False
        return True

    def _get_approved_transactions_for_month(self, month_key: str) -> List[Transaction]:
        rows = (
            self.db.query(Transaction)
            .filter(
                Transaction.status == "APPROVED",
                Transaction.is_spend == 1,
                (Transaction.month_key == month_key) | (Transaction.transaction_date.like(f"{month_key}%")),
            )
            .all()
        )
        seen_receipts = set()
        eligible: List[Transaction] = []
        for t in rows:
            if not self._is_spend_transaction(t):
                continue
            # Avoid double-counting if a receipt_id somehow appears on multiple approved txns
            if t.receipt_id:
                if t.receipt_id in seen_receipts:
                    continue
                seen_receipts.add(t.receipt_id)
            eligible.append(t)
        return eligible

    def get_monthly_spend_summary(self, month_key: str) -> Dict[str, Any]:
        eligible = self._get_approved_transactions_for_month(month_key)
        total_spent = 0.0
        cat_totals: Dict[str, Dict[str, Any]] = {}
        for t in eligible:
            amt = float(
                t.final_amount if t.final_amount is not None else (
                    t.bill_amount if t.bill_amount is not None else (t.sms_amount or 0.0)
                )
            )
            total_spent += amt
            cname = t.category or "Misc"
            bucket = cat_totals.setdefault(cname, {"category": cname, "spent": 0.0, "count": 0})
            bucket["spent"] += amt
            bucket["count"] += 1

        breakdown = sorted(
            [
                {
                    "category": v["category"],
                    "spent": round(v["spent"], 2),
                    "count": v["count"],
                    "share_pct": round((v["spent"] / total_spent * 100), 1) if total_spent > 0 else 0.0,
                }
                for v in cat_totals.values()
            ],
            key=lambda x: x["spent"],
            reverse=True,
        )
        return {
            "total_spent": round(total_spent, 2),
            "transaction_count": len(eligible),
            "category_breakdown": breakdown,
        }

    def get_budget_history(self, months: int = 12) -> List[Dict[str, Any]]:
        budgets = {b.month_key: b for b in self.repo.list_all(limit=max(months, 24))}

        all_txns = (
            self.db.query(Transaction)
            .filter(Transaction.status == "APPROVED", Transaction.is_spend == 1)
            .all()
        )
        spend_by_month: Dict[str, float] = {}
        count_by_month: Dict[str, int] = {}
        seen_receipts_by_month: Dict[str, set] = {}

        for t in all_txns:
            if not self._is_spend_transaction(t):
                continue
            mk = t.month_key or (t.transaction_date[:7] if t.transaction_date else None)
            if not mk:
                continue
            if t.receipt_id:
                s = seen_receipts_by_month.setdefault(mk, set())
                if t.receipt_id in s:
                    continue
                s.add(t.receipt_id)
            amt = float(
                t.final_amount if t.final_amount is not None else (
                    t.bill_amount if t.bill_amount is not None else (t.sms_amount or 0.0)
                )
            )
            spend_by_month[mk] = spend_by_month.get(mk, 0.0) + amt
            count_by_month[mk] = count_by_month.get(mk, 0) + 1

        all_months = sorted(set(budgets.keys()) | set(spend_by_month.keys()), reverse=True)[:months]
        all_months = sorted(all_months)  # Chronological for trend charts

        history: List[Dict[str, Any]] = []
        for mk in all_months:
            b = budgets.get(mk)
            b_amt = round(float(b.budget_amount), 2) if b else 0.0
            is_cfg = b is not None and b.budget_amount > 0
            spent = round(float(spend_by_month.get(mk, 0.0)), 2)
            remaining = round(b_amt - spent, 2) if is_cfg else 0.0
            util = round((spent / b_amt * 100), 1) if b_amt > 0 else 0.0
            history.append({
                "month_key": mk,
                "budget_amount": b_amt,
                "actual_spent": spent,
                "remaining_budget": remaining,
                "utilization_pct": util,
                "is_exceeded": bool(is_cfg and spent > b_amt),
                "is_configured": is_cfg,
                "transaction_count": count_by_month.get(mk, 0),
                "notes": b.notes if b else None,
            })
        return history

    def get_budget_overview(self, month_key: Optional[str] = None) -> Dict[str, Any]:
        target_month = month_key or datetime.now().strftime("%Y-%m")
        budget_rec = self.repo.get_by_month(target_month)
        spend_info = self.get_monthly_spend_summary(target_month)

        budget_amount = round(float(budget_rec.budget_amount), 2) if budget_rec else 0.0
        is_configured = budget_rec is not None and budget_amount > 0
        total_spent = spend_info["total_spent"]
        remaining = round(budget_amount - total_spent, 2) if is_configured else 0.0
        utilization = round((total_spent / budget_amount * 100), 1) if budget_amount > 0 else 0.0
        is_exceeded = bool(is_configured and total_spent > budget_amount)
        exceeded_by = round(max(0.0, total_spent - budget_amount), 2) if is_exceeded else 0.0

        if not is_configured:
            status = "UNCONFIGURED"
        elif is_exceeded:
            status = "EXCEEDED"
        elif utilization >= 85.0:
            status = "WARNING"
        else:
            status = "ON_TRACK"

        return {
            "month_key": target_month,
            "currency": settings.DEFAULT_CURRENCY,
            "budget_amount": budget_amount,
            "total_budget": budget_amount,
            "is_configured": is_configured,
            "total_spent": total_spent,
            "remaining_budget": remaining,
            "remaining": remaining,
            "utilization_pct": utilization,
            "is_exceeded": is_exceeded,
            "exceeded_by": exceeded_by,
            "status": status,
            "transaction_count": spend_info["transaction_count"],
            "notes": budget_rec.notes if budget_rec else None,
            "category_breakdown": spend_info["category_breakdown"],
            "history": self.get_budget_history(months=12),
        }

    def set_monthly_budget(
        self,
        month_key: str,
        budget_amount: float,
        notes: Optional[str] = None,
    ) -> Dict[str, Any]:
        if float(budget_amount) < 0:
            raise ValueError("Monthly budget amount cannot be negative.")
        self.repo.upsert_monthly_budget(
            month_key=month_key,
            budget_amount=budget_amount,
            notes=notes,
        )
        overview = self.get_budget_overview(month_key=month_key)
        overview["ok"] = True
        return overview
