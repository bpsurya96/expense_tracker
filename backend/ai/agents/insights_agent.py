"""
Agent 3: Financial Insights Agent
Generates safe read-only SQL queries to answer analytical and comparative financial questions.
"""

from typing import Dict, Any, Optional
from backend.ai.base_agent import BaseAgent, AgentMetadata, AgentRegistry
from backend.ai.tools.readonly_sql_tool import ReadOnlySQLTool
from services.ai_query_service import AIQueryService

@AgentRegistry.register("agent_financial_insights")
class FinancialInsightsAgent(BaseAgent):
    metadata = AgentMetadata(
        agent_id="agent_financial_insights",
        name="Financial Insights Agent",
        description="Analyzes spending patterns, compares monthly periods, and runs AST-validated read-only SQL queries.",
        model_role="reasoning",
        allowed_tools=["readonly_sql"],
        timeout_seconds=20
    )

    def execute(self, payload: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        question = payload.get("question", "")
        db_path = payload.get("db_path")

        # Use verified AIQueryService with AST authorizer
        svc = AIQueryService(db_path=db_path) if db_path else AIQueryService()
        result = svc.execute_natural_language_query(question)

        return {
            "ok": result.get("ok", False),
            "question": question,
            "answer": result.get("feedback", {}).get("message") or f"Executed query ({result.get('result_count', 0)} matches)",
            "safe_sql": result.get("safe_sql"),
            "result_count": result.get("result_count", 0),
            "rows": result.get("df").to_dict(orient="records") if result.get("df") is not None else [],
            "chart_rec": result.get("chart_rec", {}),
            "execution_time_ms": result.get("execution_time_ms", 0)
        }
