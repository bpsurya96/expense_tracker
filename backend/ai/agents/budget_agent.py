"""
Agent 4: Budget Planning Agent
Runs deterministic budget pacing calculations first, and invokes the reasoning model
only when complex multi-category budget recommendations or rebalancing advice are requested.
"""

import json
from typing import Dict, Any, Optional
from datetime import datetime
from backend.ai.base_agent import BaseAgent, AgentMetadata, AgentRegistry
from backend.ai.contracts import build_agent_response

_BUDGET_RECOMMENDATION_MARKERS = (
    "recommend",
    "recommendation",
    "suggest",
    "rebalance",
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
        description="Assists with monthly budget limits, overspending alerts, and pacing forecasts.",
        model_role="reasoning",
        allowed_tools=["budget_query"],
        timeout_seconds=15
    )

    def execute(self, payload: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        from backend.core.database import SessionLocal
        from backend.services.budget_service import BudgetService

        question = str(payload.get("question") or "").strip()
        q_low = question.lower()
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
                f"**Budget Status for {month_key}** (Verified Database Totals):\n"
                f"• Total Budget: ₹{overview['total_budget']:.2f}\n"
                f"• Total Spent: ₹{overview['total_spent']:.2f}\n"
                f"• Remaining: ₹{overview['remaining']:.2f}\n"
                f"• Health: **{overview['pace_status']}**\n\n"
                f"{advice_text}"
            )

            model_used = "deterministic_budget_engine"
            ai_recommendation: Optional[str] = None

            needs_reasoning = any(m in q_low for m in _BUDGET_RECOMMENDATION_MARKERS)
            if needs_reasoning and self.model_adapter is not None:
                prompt = (
                    "Provide practical budget rebalancing recommendations based strictly on these verified monthly figures.\n"
                    "STRICT RULES:\n"
                    "- Never alter or invent budget numbers or transaction amounts.\n"
                    "- Clearly label your suggestions as AI-generated recommendations/estimates separate from actual recorded totals.\n"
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
                "pace_status": overview["pace_status"],
                "total_budget": overview["total_budget"],
                "total_spent": overview["total_spent"],
                "remaining": overview["remaining"],
                "advice": advice_text,
                "ai_recommendation": ai_recommendation,
                "categories": overview["categories"],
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
