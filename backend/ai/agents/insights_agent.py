"""
Agent 3: Financial Insights Agent
Generates safe read-only SQL queries to answer analytical and comparative financial questions.
"""

from typing import Dict, Any, Optional
from backend.ai.base_agent import BaseAgent, AgentMetadata, AgentRegistry
from backend.ai.contracts import build_agent_response
from backend.core.config import settings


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
        from services.ai_query_service import AIQueryService

        question = payload.get("question", "")
        db_path = payload.get("db_path") or settings.DB_PATH

        # Use verified AIQueryService with AST authorizer
        svc = AIQueryService(db_path=db_path, model_adapter=self.model_adapter)
        try:
            result = svc.execute_natural_language_query(question)
        finally:
            if hasattr(svc, "conn") and svc.conn:
                svc.conn.close()

        rows = result.get("df").to_dict(orient="records") if result.get("df") is not None else []
        answer = result.get("feedback", {}).get("message") or f"Executed query ({result.get('result_count', 0)} matches)"
        ok = bool(result.get("ok", False))
        error = None if ok else (result.get("error") or answer)
        model_used = result.get("model_used") or (
            self.model_adapter.resolve_model("main_chat") if self.model_adapter else settings.OLLAMA_CHAT_MODEL
        )
        data = {
            "question": question,
            "answer": answer,
            "safe_sql": result.get("safe_sql"),
            "result_count": result.get("result_count", 0),
            "rows": rows,
            "chart_rec": result.get("chart_rec", {}),
            "execution_time_ms": result.get("execution_time_ms", 0),
            "model_role": result.get("model_role"),
            "fallback_used": bool(result.get("fallback_used", False)),
            "sql_source": result.get("sql_source"),
            "outcome": result.get("outcome"),
            "error_type": result.get("error_type"),
            "tool_used": "readonly_sql" if result.get("safe_sql") else None,
        }

        return build_agent_response(
            ok=ok,
            data=data,
            error=error,
            model_used=model_used,
            confidence=0.95 if ok else 0.0,
            question=question,
            answer=answer,
            safe_sql=result.get("safe_sql"),
            result_count=result.get("result_count", 0),
            rows=rows,
            chart_rec=result.get("chart_rec", {}),
            execution_time_ms=result.get("execution_time_ms", 0),
            model_role=result.get("model_role"),
            fallback_used=bool(result.get("fallback_used", False)),
            sql_source=result.get("sql_source"),
            outcome=result.get("outcome"),
            error_type=result.get("error_type"),
        )
