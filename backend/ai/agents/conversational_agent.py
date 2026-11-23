"""
Agent 5: Conversational Finance Agent
Multi-turn conversational assistant with grounded answers and tool delegation.
"""

from typing import Dict, Any, Optional, List
from backend.ai.base_agent import BaseAgent, AgentMetadata, AgentRegistry
from backend.ai.agents.insights_agent import FinancialInsightsAgent
from backend.ai.agents.budget_agent import BudgetPlanningAgent

@AgentRegistry.register("agent_conversational_assistant")
class ConversationalFinanceAgent(BaseAgent):
    metadata = AgentMetadata(
        agent_id="agent_conversational_assistant",
        name="Conversational Finance Agent",
        description="Understands natural-language questions, delegates to specialized agents, and returns grounded answers.",
        model_role="dialogue",
        timeout_seconds=25
    )

    def execute(self, payload: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        question = payload.get("question", "")
        q_lower = question.lower()

        # Check if question is budget related
        if any(w in q_lower for w in ["budget", "limit", "pacing", "overspend", "remaining"]):
            b_agent = BudgetPlanningAgent()
            b_res = b_agent.execute(payload, context)
            return {
                "ok": True,
                "answer": (
                    f"**Budget Status for {b_res['month_key']}**:\n"
                    f"• Total Budget: ₹{b_res['total_budget']:.2f}\n"
                    f"• Total Spent: ₹{b_res['total_spent']:.2f}\n"
                    f"• Remaining: ₹{b_res['remaining']:.2f}\n"
                    f"• Health: **{b_res['pace_status']}**\n\n"
                    f"{b_res['advice']}"
                ),
                "data": b_res
            }

        # Route analytical queries to Financial Insights Agent
        insights_agent = FinancialInsightsAgent()
        ins_res = insights_agent.execute({"question": question}, context)
        return ins_res
