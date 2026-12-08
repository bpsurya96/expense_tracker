"""
Analytics & Reporting Domain Service
Computes KPIs, daily spending trend waves, category ranking, and period comparisons.
"""

from datetime import datetime
from typing import Dict, Any, Optional
from sqlalchemy.orm import Session
from sqlalchemy import func, desc

from backend.models.models import Transaction, MonthlyBudget
from backend.services.budget_service import BudgetService
from backend.services.backup_service import BackupDomainService
from backend.services.product_analytics_service import ProductAnalyticsService


class AnalyticsService:
    def __init__(self, db: Session):
        self.db = db

    def get_dashboard_summary(self, month_key: Optional[str] = None) -> Dict[str, Any]:
        """Provides the consolidated payload for Screen A: Home Dashboard."""
        if not month_key:
            month_key = datetime.now().strftime("%Y-%m")

        # 1. This Month Approved Spend
        this_month_spent = self.db.query(
            func.coalesce(func.sum(Transaction.final_amount), 0.0)
        ).filter(
            Transaction.status == "APPROVED",
            Transaction.is_spend == 1,
            Transaction.month_key == month_key
        ).scalar() or 0.0

        # 2. Last Month Approved Spend for Comparison
        year_int, month_int = map(int, month_key.split("-"))
        if month_int == 1:
            last_month_key = f"{year_int - 1}-12"
        else:
            last_month_key = f"{year_int}-{month_int - 1:02d}"

        last_month_spent = self.db.query(
            func.coalesce(func.sum(Transaction.final_amount), 0.0)
        ).filter(
            Transaction.status == "APPROVED",
            Transaction.is_spend == 1,
            Transaction.month_key == last_month_key
        ).scalar() or 0.0

        delta_amt = round(float(this_month_spent) - float(last_month_spent), 2)
        delta_pct = round((delta_amt / float(last_month_spent) * 100), 1) if float(last_month_spent) > 0 else 0.0

        # 3. Overall Monthly Budget & Remaining (single monthly budget with authoritative spend rules)
        budget_overview = BudgetService(self.db).get_budget_overview(month_key=month_key)
        total_budget = float(budget_overview["budget_amount"])
        remaining_budget = float(budget_overview["remaining_budget"])
        budget_utilization = float(budget_overview["utilization_pct"])

        # 4. Pending Approval Count in Inbox
        pending_count = self.db.query(Transaction).filter(
            Transaction.status.in_(["WAITING_INPUT", "READY_FOR_AI", "PROCESSING", "PENDING_APPROVAL"])
        ).count()

        # 5. Category Breakdown (Top categories)
        cat_records = self.db.query(
            Transaction.category,
            func.coalesce(func.sum(Transaction.final_amount), 0.0).label("cat_spent"),
            func.count(Transaction.txn_id).label("txn_count")
        ).filter(
            Transaction.status == "APPROVED",
            Transaction.is_spend == 1,
            Transaction.month_key == month_key
        ).group_by(Transaction.category).order_by(desc("cat_spent")).all()

        category_breakdown = []
        for cat, spent, count in cat_records:
            pct = round((float(spent) / float(this_month_spent) * 100), 1) if float(this_month_spent) > 0 else 0.0
            category_breakdown.append({
                "category": cat or "Misc",
                "spent": float(spent),
                "percentage": pct,
                "count": count
            })

        # 6. Spending Trend by Day (Cumulative)
        daily_records = self.db.query(
            func.coalesce(Transaction.transaction_date, func.substr(Transaction.sms_timestamp, 1, 10)).label("day"),
            func.coalesce(func.sum(Transaction.final_amount), 0.0).label("day_spent")
        ).filter(
            Transaction.status == "APPROVED",
            Transaction.is_spend == 1,
            Transaction.month_key == month_key
        ).group_by("day").order_by("day").all()

        cumulative = 0.0
        daily_trend = []
        for day_str, day_amt in daily_records:
            cumulative += float(day_amt)
            daily_trend.append({
                "date": day_str,
                "daily_amount": float(day_amt),
                "cumulative_amount": round(cumulative, 2)
            })

        # 7. Recent Transactions (Top 5)
        recent_txns = self.db.query(Transaction).filter(
            Transaction.status == "APPROVED",
            Transaction.is_spend == 1
        ).order_by(
            desc(func.coalesce(Transaction.transaction_date, func.substr(Transaction.sms_timestamp, 1, 10))),
            desc(Transaction.created_at)
        ).limit(5).all()

        recent_items = [
            {
                "txn_id": t.txn_id,
                "date": t.transaction_date or (str(t.sms_timestamp)[:10] if t.sms_timestamp else None),
                "merchant": t.merchant or "Unknown",
                "amount": float(t.final_amount or t.sms_amount or 0.0),
                "category": t.category or "Misc",
                "payment_mode": t.payment_mode or "UPI",
                "has_receipt": bool(t.bill_file_id or t.bill_link)
            }
            for t in recent_txns
        ]

        # 8. Available Months for selector
        months = self.db.query(Transaction.month_key).filter(
            Transaction.month_key.isnot(None)
        ).distinct().order_by(desc(Transaction.month_key)).all()
        available_months = [m[0] for m in months if m[0]]

        # 9. Honest Backup / Data Health Summary
        try:
            backup_health = BackupDomainService().get_backup_status()
        except Exception:
            backup_health = None

        # 10. Product & Item Category Summary Preview (no double counting)
        try:
            prod_analytics = ProductAnalyticsService(self.db).get_analytics(month=month_key)
            product_summary_preview = {
                "total_product_spend": prod_analytics["summary"]["total_product_spend"],
                "distinct_products": prod_analytics["summary"]["distinct_products"],
                "categories": prod_analytics["categories"][:6],
                "top_products": prod_analytics["products"][:5],
            }
        except Exception:
            product_summary_preview = None

        return {
            "month_key": month_key,
            "total_spent": float(this_month_spent),
            "last_month_spent": float(last_month_spent),
            "delta_amount": delta_amt,
            "delta_percentage": delta_pct,
            "total_budget": float(total_budget),
            "is_budget_configured": bool(budget_overview["is_configured"]),
            "is_over_budget": bool(budget_overview["is_exceeded"]),
            "budget_status": budget_overview["status"],
            "remaining_budget": remaining_budget,
            "budget_utilization_pct": budget_utilization,
            "pending_count": pending_count,
            "category_breakdown": category_breakdown,
            "daily_trend": daily_trend,
            "recent_transactions": recent_items,
            "available_months": available_months,
            "data_health": backup_health,
            "product_overview": product_summary_preview,
        }
