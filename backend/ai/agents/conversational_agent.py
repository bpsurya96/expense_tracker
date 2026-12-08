"""
Agent 5: Conversational Finance Agent
Orchestrator that delegates domain tasks to specialized agents (Data Health, Budget,
Financial Insights) without duplicating their logic, and uses `main_chat` (or `reasoning`
for complex non-SQL explanations) only for general conversational finance questions.
"""

from typing import Dict, Any, Optional
from backend.ai.base_agent import BaseAgent, AgentMetadata, AgentRegistry
from backend.ai.contracts import build_agent_response
from backend.ai.agents.insights_agent import FinancialInsightsAgent
from backend.ai.agents.budget_agent import BudgetPlanningAgent
from backend.ai.agents.data_health_agent import BackupDataHealthAgent
from backend.ai.model_registry import classify_query_model_role

_GENERAL_CHAT_MARKERS = (
    "hello",
    "hi ",
    "hey",
    "help",
    "what can you do",
    "how does",
    "how do i",
    "explain what",
    "what is ",
)

_DATA_INTENT_MARKERS = (
    "spend",
    "spent",
    "expense",
    "expenses",
    "transaction",
    "transactions",
    "merchant",
    "category",
    "categories",
    "receipt",
    "receipts",
    "item",
    "items",
    "iterm",
    "iterms",
    "product",
    "products",
    "grocery",
    "groceries",
    "food",
    "travel",
    "month",
    "today",
    "yesterday",
    "week",
    "year",
    "total",
    "top ",
    "average",
    "compare",
    "highest",
    "lowest",
    "show ",
    "list ",
    "find ",
    "how much",
    "above",
    "below",
    "over ",
    "under ",
    "unusual",
    "anomal",
    "inconsisten",
)


@AgentRegistry.register("agent_conversational_assistant")
class ConversationalFinanceAgent(BaseAgent):
    metadata = AgentMetadata(
        agent_id="agent_conversational_assistant",
        name="Conversational Finance Agent",
        description="Orchestrates conversational queries, delegates to specialized agents, and handles general Q&A via main_chat.",
        model_role="main_chat",
        timeout_seconds=25
    )

    def execute(self, payload: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        question = str(payload.get("question") or "").strip()
        q_lower = f" {question.lower()} "

        # 1. Delegate Backup & Data Health queries
        if any(w in q_lower for w in ("backup", "data safety", "drive backup", "restore status")):
            health_agent = BackupDataHealthAgent(model_adapter=self.model_adapter)
            return health_agent.execute(payload, context)

        # 2. Delegate Overall Monthly Budget queries
        if any(
            w in q_lower
            for w in (
                "budget",
                "limit",
                "pacing",
                "overspend",
                "remaining",
                "exceed",
                "exceeding",
                "month-end",
                "month end",
            )
        ):
            b_agent = BudgetPlanningAgent(model_adapter=self.model_adapter)
            return b_agent.execute(payload, context)

        # 3. General non-data conversational finance questions -> main_chat (or reasoning if complex)
        has_data_intent = any(m in q_lower for m in _DATA_INTENT_MARKERS)
        is_general_chat = (
            not has_data_intent
            and self.model_adapter is not None
            and (any(m in q_lower for m in _GENERAL_CHAT_MARKERS) or len(question.split()) <= 5)
        )
        if is_general_chat:
            role = classify_query_model_role(question)
            prompt = (
                "You are the local read-only Personal Finance Assistant for Expense Tracker.\n"
                "Answer concisely and clearly. Never fabricate personal transaction amounts or balances "
                "you have not queried from the database.\n"
                f"User Question: {question}"
            )
            res = self.model_adapter.chat_completion(
                messages=[{"role": "user", "content": prompt}],
                role=role,
                temperature=0.3,
                agent_name=self.metadata.agent_id,
                task_type="general_chat",
            )
            ok = bool(res.get("ok"))
            answer = str(res.get("content") or "")
            return build_agent_response(
                ok=ok,
                data={"question": question, "answer": answer, "model_role": role},
                error=None if ok else res.get("error"),
                model_used=str(res.get("model") or role),
                confidence=0.85 if ok else 0.0,
                question=question,
                answer=answer,
            )

        # 4. Delegate analytical & SQL queries to Financial Insights Agent
        insights_agent = FinancialInsightsAgent(model_adapter=self.model_adapter)
        return insights_agent.execute({"question": question, "db_path": payload.get("db_path")}, context)
