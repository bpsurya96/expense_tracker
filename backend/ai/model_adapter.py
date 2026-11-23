"""
Model Abstraction Layer
Communicates with local Ollama service, handles structured schemas and fallbacks.
"""

import time
from typing import Dict, Any, Optional, List, Type
import ollama
from pydantic import BaseModel

from backend.core.config import settings

class ModelAdapter:
    def __init__(self, host: Optional[str] = None, default_model: Optional[str] = None):
        self.host = host or settings.OLLAMA_HOST
        self.default_model = default_model or settings.OLLAMA_MODEL

    def chat_structured(
        self,
        messages: List[Dict[str, Any]],
        schema: Type[BaseModel],
        model: Optional[str] = None,
        images: Optional[List[str]] = None,
        temperature: float = 0.0
    ) -> Dict[str, Any]:
        """
        Invokes local Ollama with structured output enforcement.
        Returns: { 'structured': schema_instance, 'raw_response': str, 'elapsed_ms': int }
        """
        target_model = model or self.default_model
        t0 = time.time()

        formatted_msgs = list(messages)
        if images and formatted_msgs:
            formatted_msgs[-1]["images"] = images

        try:
            client = ollama.Client(host=self.host)
            response = client.chat(
                model=target_model,
                messages=formatted_msgs,
                format=schema.model_json_schema(),
                options={"temperature": temperature}
            )
            elapsed_ms = int((time.time() - t0) * 1000)
            raw_text = response.message.content
            parsed = schema.model_validate_json(raw_text)
            return {
                "ok": True,
                "structured": parsed,
                "raw_response": raw_text,
                "elapsed_ms": elapsed_ms,
                "model": target_model
            }
        except Exception as exc:
            elapsed_ms = int((time.time() - t0) * 1000)
            return {
                "ok": False,
                "error": str(exc),
                "raw_response": None,
                "elapsed_ms": elapsed_ms,
                "model": target_model
            }

    def chat_completion(
        self,
        messages: List[Dict[str, Any]],
        model: Optional[str] = None,
        temperature: float = 0.3
    ) -> Dict[str, Any]:
        """Standard conversational response from local Ollama."""
        target_model = model or self.default_model
        t0 = time.time()

        try:
            client = ollama.Client(host=self.host)
            response = client.chat(
                model=target_model,
                messages=messages,
                options={"temperature": temperature}
            )
            elapsed_ms = int((time.time() - t0) * 1000)
            return {
                "ok": True,
                "content": response.message.content,
                "elapsed_ms": elapsed_ms,
                "model": target_model
            }
        except Exception as exc:
            elapsed_ms = int((time.time() - t0) * 1000)
            return {
                "ok": False,
                "error": str(exc),
                "content": f"Ollama local model note: {exc}",
                "elapsed_ms": elapsed_ms,
                "model": target_model
            }
