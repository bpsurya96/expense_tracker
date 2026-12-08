"""
AI Agent Supervisor & Intent Router
Central coordinator for routing financial questions and ingestion tasks to specialized agents.
Enforces deterministic fast-paths, tool guardrails, and audit logging.
"""

from typing import Dict, Any, Optional

from backend.ai.registry import AgentRegistry
from backend.ai.model_adapter import ModelAdapter, shared_model_adapter
from backend.ai.contracts import build_agent_response

# Ensure all agents are registered
import backend.ai.agents.categorisation_agent
import backend.ai.agents.receipt_agent
import backend.ai.agents.insights_agent
import backend.ai.agents.budget_agent
import backend.ai.agents.conversational_agent
import backend.ai.agents.data_health_agent


class AgentSupervisor:
    def __init__(self, model_adapter: Optional[ModelAdapter] = None):
        self.model_adapter = model_adapter or shared_model_adapter

    def _execute_agent(
        self,
        agent_id: str,
        payload: Dict[str, Any],
        context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        agent_cls = AgentRegistry.get_agent_class(agent_id)
        if agent_cls is None:
            return build_agent_response(
                ok=False,
                data=None,
                error=f"Agent '{agent_id}' is not registered.",
                model_used="supervisor",
                confidence=0.0,
            )
        try:
            agent = agent_cls(model_adapter=self.model_adapter)
            res = agent.execute(payload, context)
            if not isinstance(res, dict):
                return build_agent_response(
                    ok=False,
                    data=None,
                    error="Agent returned invalid non-dict response.",
                    model_used=agent_id,
                    confidence=0.0,
                )
            # Guarantee canonical top-level keys on every response
            res.setdefault("ok", False)
            res.setdefault("data", None)
            res.setdefault("error", None)
            res.setdefault("model_used", agent_id)
            res.setdefault("confidence", 0.0)
            return res
        except Exception as exc:
            return build_agent_response(
                ok=False,
                data=None,
                error=str(exc),
                model_used=agent_id,
                confidence=0.0,
            )

    def route_and_execute(
        self,
        request_type: str,
        payload: Dict[str, Any],
        context: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Coordinates request execution:
        1. Checks deterministic fast-paths.
        2. Routes to specialized agent.
        3. Validates output and returns canonical response contract.
        """
        # Fast-Path 1: Ingestion Categorization
        if request_type == "categorize_sms":
            return self._execute_agent("agent_categorisation", payload, context)

        # Fast-Path 2: Receipt OCR
        if request_type == "process_receipt":
            return self._execute_agent("agent_receipt_vision", payload, context)

        # Fast-Path 3: Conversational Question / Natural Language Query
        question = (payload.get("question") or "").strip()
        q_lower = question.lower()

        # Deterministic Fast-Path: Backup & Data Health
        if any(w in q_lower for w in ["backup", "data safety", "drive backup", "restore status"]):
            return self._execute_agent("agent_data_health", payload, context)

        # Deterministic Fast-Path: Overall Monthly Budget Queries
        if any(
            w in q_lower
            for w in [
                "my budget",
                "monthly budget",
                "remaining budget",
                "remaining monthly budget",
                "budget limit",
                "over budget",
                "exceeding my monthly budget",
                "spend before month-end",
                "before month-end",
                "compare my spending against the last",
            ]
        ):
            return self._execute_agent("agent_budget_planner", payload, context)

        # Conversational / Financial Insights
        return self._execute_agent("agent_conversational_assistant", payload, context)

    def categorize_sms(
        self,
        sms_text: str,
        amount: float = 0.0,
        user_note: str = "",
    ) -> Dict[str, Any]:
        """Convenience fast-path for categorizing raw bank SMS using canonical contract fields."""
        return self.route_and_execute(
            "categorize_sms",
            {
                "raw_sms": sms_text,
                "sms_amount": float(amount or 0.0),
                "user_note": user_note or "",
            },
        )

    def process_receipt(
        self,
        image_path: Optional[str] = None,
        image_paths: Optional[list] = None,
        image_bytes: Optional[bytes] = None,
        raw_text_hint: Optional[str] = None,
        ocr_result: Optional[Dict[str, Any]] = None,
        user_note: str = "",
        sms_amount: float = 0.0,
        filename: str = "receipt.jpg",
    ) -> Dict[str, Any]:
        """Convenience fast-path for OCR and structured receipt extraction."""
        return self.route_and_execute(
            "process_receipt",
            {
                "image_path": image_path,
                "image_paths": image_paths,
                "image_bytes": image_bytes,
                "raw_text_hint": raw_text_hint,
                "ocr_result": ocr_result,
                "user_note": user_note or "",
                "sms_amount": float(sms_amount or 0.0),
                "filename": filename or "receipt.jpg",
            },
        )


agent_supervisor = AgentSupervisor()

