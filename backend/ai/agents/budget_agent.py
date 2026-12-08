"""
Agent 4: Budget Planning Agent
Runs deterministic overall monthly budget calculations directly from SQLite/SQLAlchemy,
comparing budget vs. actual spending, remaining headroom, and multi-month trends.
"""

import json
from datetime import datetime
from typing import Any, Dict, Optional

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.ai.base_agent import AgentMetadata, AgentRegistry, BaseAgent
from backend.ai.contracts import build_agent_response
from backend.core.config import settings

_BUDGET_RECOMMENDATION_MARKERS = (
    "recommend",
    "recommendation",
    "suggest",
    "optimize",
    "how can i save",
    "reduce",
    "adjust",
    "forecast",
    "why am i over",
    "advice",
    "plan",
)


@AgentRegistry.register("agent_budget_planner")
class BudgetPlanningAgent(BaseAgent):
    metadata = AgentMetadata(
        agent_id="agent_budget_planner",
        name="Budget Planning Agent",
        description="Computes overall monthly budget balance, utilization %, overspending alerts, and 3-month spending comparisons.",
        model_role="reasoning",
        allowed_tools=["budget_query"],
        timeout_seconds=15,
    )

    def execute(self, payload: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        from backend.core.database import SessionLocal
        from backend.services.budget_service import BudgetService

        question = str(payload.get("question") or "").strip()
        q_low = question.lower()
        month_key = payload.get("month_key") or datetime.now().strftime("%Y-%m")
        db_path = payload.get("db_path")

        custom_engine = None
        if db_path and str(db_path) != str(settings.DB_PATH):
            custom_engine = create_engine(
                f"sqlite:///{db_path}",
                connect_args={"check_same_thread": False},
            )
            db = sessionmaker(bind=custom_engine)()
        else:
            db = SessionLocal()

        try:
            svc = BudgetService(db)
            overview = svc.get_budget_overview(month_key)
            currency = overview.get("currency", "₹")
            total_budget = float(overview["budget_amount"])
            total_spent = float(overview["total_spent"])
            remaining = float(overview["remaining_budget"])
            util_pct = float(overview["utilization_pct"])
            is_configured = bool(overview["is_configured"])
            is_exceeded = bool(overview["is_exceeded"])
            history = overview.get("history", [])

            if not is_configured:
                advice_text = (
                    f"No overall monthly budget is set for {month_key}. "
                    f"Approved spending so far is {currency}{total_spent:,.2f}."
                )
            elif is_exceeded:
                advice_text = (
                    f"⚠️ You have exceeded your {month_key} monthly budget by "
                    f"{currency}{overview['exceeded_by']:,.2f} ({util_pct:.1f}% used)."
                )
            elif overview["status"] == "WARNING":
                advice_text = (
                    f"⚡ You are approaching your {month_key} monthly budget ({util_pct:.1f}% used). "
                    f"{currency}{remaining:,.2f} remains before month-end."
                )
            else:
                advice_text = (
                    f"🎯 You are on track for {month_key}: {currency}{remaining:,.2f} remaining "
                    f"({util_pct:.1f}% of {currency}{total_budget:,.2f} used)."
                )

            # Include up to last 3 historical months for trend questions
            recent_history = history[-4:]
            history_lines = []
            for h in recent_history:
                b_str = f"{currency}{h['budget_amount']:,.2f}" if h["is_configured"] else "Unset"
                history_lines.append(
                    f"  - {h['month_key']}: Spent {currency}{h['actual_spent']:,.2f} / Budget {b_str}"
                )
            history_block = "\n".join(history_lines)

            formatted_answer = (
                f"**Overall Monthly Budget Status for {month_key}** (Verified Database Totals):\n"
                f"• Monthly Budget: {currency}{total_budget:,.2f}"
                + ("" if is_configured else " (Not configured)")
                + "\n"
                f"• Total Spent: {currency}{total_spent:,.2f}\n"
                f"• Remaining Budget: {currency}{remaining:,.2f}\n"
                f"• Budget Utilization: {util_pct:.1f}% (**{overview['status']}**)\n\n"
                f"{advice_text}"
            )
            if history_block:
                formatted_answer += f"\n\n**Recent Monthly Trend**:\n{history_block}"

            model_used = "deterministic_budget_engine"
            ai_recommendation: Optional[str] = None

            needs_reasoning = any(m in q_low for m in _BUDGET_RECOMMENDATION_MARKERS)
            if needs_reasoning and self.model_adapter is not None:
                prompt = (
                    "Provide practical spending recommendations based strictly on these verified monthly figures.\n"
                    "STRICT RULES:\n"
                    "- Never alter or invent budget numbers, remaining balances, or transaction amounts.\n"
                    "- Clearly label your suggestions as AI-generated advice separate from recorded totals.\n"
                    "- Keep recommendations concise (3-4 bullet points).\n"
                    f"User Question: {question}\n"
                    f"Verified Budget Overview: {json.dumps(overview, default=str)}\n"
                )
                res = self.model_adapter.chat_completion(
                    messages=[{"role": "user", "content": prompt}],
                    role="reasoning",
                    temperature=0.2,
                    agent_name=self.metadata.agent_id,
                    task_type="budget_recommendation",
                )
                if res.get("ok") and res.get("content"):
                    ai_recommendation = str(res["content"]).strip()
                    model_used = str(res.get("model") or model_used)
                    formatted_answer = (
                        f"{formatted_answer}\n\n"
                        f"**AI Budget Recommendations (Estimate)**:\n{ai_recommendation}"
                    )

            budget_data = {
                "month_key": month_key,
                "status": overview["status"],
                "pace_status": overview["status"],
                "budget_amount": total_budget,
                "total_budget": total_budget,
                "is_configured": is_configured,
                "total_spent": total_spent,
                "remaining_budget": remaining,
                "remaining": remaining,
                "utilization_pct": util_pct,
                "is_exceeded": is_exceeded,
                "exceeded_by": overview["exceeded_by"],
                "advice": advice_text,
                "ai_recommendation": ai_recommendation,
                "category_breakdown": overview["category_breakdown"],
                "history": history,
            }

            return build_agent_response(
                ok=True,
                data=budget_data,
                error=None,
                model_used=model_used,
                confidence=1.0 if ai_recommendation is None else 0.9,
                answer=formatted_answer,
                **budget_data,
            )
        finally:
            db.close()
            if custom_engine is not None:
                custom_engine.dispose()
