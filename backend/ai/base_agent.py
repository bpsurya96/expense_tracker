"""
Base Agent Interface & Registry
Defines the contract for all specialized agents and declarative registration.
"""

from abc import ABC, abstractmethod
from typing import Dict, Any, List, Optional, Type
from pydantic import BaseModel, Field

class AgentMetadata(BaseModel):
    agent_id: str
    name: str
    description: str
    version: str = "1.0.0"
    model_role: str = "reasoning"
    allowed_tools: List[str] = Field(default_factory=list)
    timeout_seconds: int = 20
    max_retries: int = 2
    enabled: bool = True

class BaseAgent(ABC):
    metadata: AgentMetadata

    def __init__(self, model_adapter=None, tools: Optional[Dict[str, Any]] = None):
        self.model_adapter = model_adapter
        self.tools = tools or {}

    @abstractmethod
    def execute(self, payload: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Execute the agent task and return structured output."""
        pass

    def is_tool_allowed(self, tool_name: str) -> bool:
        return tool_name in self.metadata.allowed_tools

class AgentRegistry:
    _registry: Dict[str, Type[BaseAgent]] = {}

    @classmethod
    def register(cls, agent_id: str):
        def decorator(subclass: Type[BaseAgent]):
            cls._registry[agent_id] = subclass
            return subclass
        return decorator

    @classmethod
    def get_agent_class(cls, agent_id: str) -> Optional[Type[BaseAgent]]:
        return cls._registry.get(agent_id)

    @classmethod
    def list_agents(cls) -> List[str]:
        return list(cls._registry.keys())
