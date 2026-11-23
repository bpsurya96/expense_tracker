"""
AI API Router
Exposes endpoints for natural language questions, AI assistant chat, and agent inspection.
"""

from typing import Dict, Any, Optional
from fastapi import APIRouter
from pydantic import BaseModel

from backend.ai.supervisor import AgentSupervisor
from backend.ai.registry import AgentRegistry

router = APIRouter(prefix="/ai", tags=["AI & Agents"])
supervisor = AgentSupervisor()

class AIQueryRequest(BaseModel):
    question: str

@router.post("/query")
def run_ai_query(payload: AIQueryRequest):
    return supervisor.route_and_execute(
        request_type="conversational_query",
        payload={"question": payload.question}
    )

@router.get("/agents")
def list_registered_agents():
    agents = []
    for agent_id in AgentRegistry.list_agents():
        cls = AgentRegistry.get_agent_class(agent_id)
        if cls and hasattr(cls, "metadata"):
            agents.append(cls.metadata.model_dump())
    return {"agents": agents}
