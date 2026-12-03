"""
AI API Router
Exposes endpoints for natural language questions, AI assistant chat, and agent inspection.
"""

from fastapi import APIRouter
from pydantic import BaseModel

from backend.ai.supervisor import AgentSupervisor
from backend.ai.registry import AgentRegistry
from backend.ai.model_adapter import shared_model_adapter
from backend.ai.usage_logger import shared_usage_tracker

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


@router.get("/usage")
def get_ai_model_usage():
    summary = shared_usage_tracker.get_summary()
    summary["queue"] = shared_model_adapter.get_queue_status()
    summary["roles"] = shared_model_adapter.registry.get_all_role_summaries()
    return summary
