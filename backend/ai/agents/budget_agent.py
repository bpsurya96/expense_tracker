"""
Agent 4: Budget Planning Agent
Monitors category utilization, detects pacing anomalies, and suggests budget adjustments.
"""

from typing import Dict, Any, Optional
from datetime import datetime
from backend.ai.base_agent import BaseAgent, AgentMetadata, AgentRegistry
from backend.ai.contracts import build_agent_response


@AgentRegistry.register("agent_budget_planner")
class BudgetPlanningAgent(BaseAgent):
    metadata = AgentMetadata(
        agent_id="agent_budget_planner",
        name="Budget Planning Agent",
        description="Assists with monthly budget limits, overspending alerts, and pacing forecasts.",
        model_role="reasoning",
        allowed_tools=["budget_query"],
        timeout_seconds=15
    )

    def execute(self, payload: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        from backend.core.database import SessionLocal
        from backend.services.budget_service import BudgetService

        month_key = payload.get("month_key") or datetime.now().strftime("%Y-%m")
        db = SessionLocal()
        try:
            svc = BudgetService(db)
            overview = svc.get_budget_overview(month_key)

            over_categories = [c for c in overview["categories"] if c["color"] == "crimson"]
            warning_categories = [c for c in overview["categories"] if c["color"] == "amber"]

            advice = []
            if over_categories:
                advice.append("⚠️ You have exceeded your budget in "
                              f"{len(over_categories)} categories: " +
                              ", ".join(c['category'] for c in over_categories) + ".")
            if warning_categories:
                advice.append("⚡ Near spending limit in: " +
                              ", ".join(c['category'] for c in warning_categories) + ".")
            if not over_categories and not warning_categories:
                advice.append("🎯 Your monthly spending is well within all budgeted category limits!")

            advice_text = " ".join(advice)
            formatted_answer = (
                f"**Budget Status for {month_key}**:\n"
                f"• Total Budget: ₹{overview['total_budget']:.2f}\n"
                f"• Total Spent: ₹{overview['total_spent']:.2f}\n"
                f"• Remaining: ₹{overview['remaining']:.2f}\n"
                f"• Health: **{overview['pace_status']}**\n\n"
                f"{advice_text}"
            )

            budget_data = {
                "month_key": month_key,
                "pace_status": overview["pace_status"],
                "total_budget": overview["total_budget"],
                "total_spent": overview["total_spent"],
                "remaining": overview["remaining"],
                "advice": advice_text,
                "categories": overview["categories"],
            }

            return build_agent_response(
                ok=True,
                data=budget_data,
                error=None,
                model_used="deterministic_budget_engine",
                confidence=1.0,
                answer=formatted_answer,
                **budget_data,
            )
        finally:
            db.close()
