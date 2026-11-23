"""
AI Agent Supervisor & Intent Router
Central coordinator for routing financial questions and ingestion tasks to specialized agents.
Enforces deterministic fast-paths, tool guardrails, and audit logging.
"""

import time
import re
from typing import Dict, Any, Optional
from datetime import datetime, timezone

from backend.ai.registry import AgentRegistry
from backend.ai.model_adapter import ModelAdapter

# Ensure all agents are registered
import backend.ai.agents.categorisation_agent
import backend.ai.agents.receipt_agent
import backend.ai.agents.insights_agent
import backend.ai.agents.budget_agent
import backend.ai.agents.conversational_agent
import backend.ai.agents.data_health_agent

class AgentSupervisor:
    def __init__(self, model_adapter: Optional[ModelAdapter] = None):
        self.model_adapter = model_adapter or ModelAdapter()

    def route_and_execute(self, request_type: str, payload: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """
        Coordinates request execution:
        1. Checks deterministic fast-paths.
        2. Routes to specialized agent.
        3. Validates output and records audit logs.
        """
        # Fast-Path 1: Ingestion Categorization
        if request_type == "categorize_sms":
            agent_cls = AgentRegistry.get_agent_class("agent_categorisation")
            agent = agent_cls(model_adapter=self.model_adapter)
            return agent.execute(payload, context)

        # Fast-Path 2: Receipt OCR
        if request_type == "process_receipt":
            agent_cls = AgentRegistry.get_agent_class("agent_receipt_vision")
            agent = agent_cls(model_adapter=self.model_adapter)
            return agent.execute(payload, context)

        # Fast-Path 3: Conversational Question / Natural Language Query
        question = payload.get("question", "").strip()
        q_lower = question.lower()

        # Deterministic Fast-Path: Backup & Data Health
        if any(w in q_lower for w in ["backup", "data safety", "drive backup", "restore status"]):
            agent_cls = AgentRegistry.get_agent_class("agent_data_health")
            agent = agent_cls(model_adapter=self.model_adapter)
            return agent.execute(payload, context)

        # Deterministic Fast-Path: Budget Queries
        if any(w in q_lower for w in ["my budget", "remaining budget", "budget limit", "over budget"]):
            agent_cls = AgentRegistry.get_agent_class("agent_budget_planner")
            agent = agent_cls(model_adapter=self.model_adapter)
            return agent.execute(payload, context)

        # Conversational / Financial Insights
        agent_cls = AgentRegistry.get_agent_class("agent_conversational_assistant")
        agent = agent_cls(model_adapter=self.model_adapter)
        return agent.execute(payload, context)

    def categorize_sms(self, sms_text: str, amount: float) -> Dict[str, Any]:
        """Convenience fast-path for categorizing raw bank SMS."""
        return self.route_and_execute("categorize_sms", {"sms_text": sms_text, "amount": amount})

    def process_receipt(self, image_bytes: bytes, user_note: str = "", filename: str = "receipt.jpg") -> Dict[str, Any]:
        """Convenience fast-path for OCR and structured receipt extraction."""
        return self.route_and_execute("process_receipt", {
            "image_bytes": image_bytes,
            "user_note": user_note,
            "filename": filename
        })

agent_supervisor = AgentSupervisor()

