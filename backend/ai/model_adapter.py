"""
Model Abstraction Layer
Communicates with local Ollama service, handles role-based model selection,
structured schemas, dedicated embeddings API, sequential execution queue, and fallbacks.
"""

from __future__ import annotations

import threading
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Type, Union

import ollama
from pydantic import BaseModel

from backend.core.config import settings

# Canonical role mapping from agent metadata or caller role -> config role
_CHAT_ROLES = {"chat", "fast_classifier", "reasoning", "dialogue", "auditor", "default"}
_VISION_ROLES = {"vision", "receipt_vision", "ocr_vision"}
_EMBED_ROLES = {"embed", "embedding", "embeddings"}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _classify_ollama_error(exc: Exception, model_name: str, host: str) -> Dict[str, Any]:
    """Classify Ollama failures into actionable statuses and install instructions."""
    msg = str(exc) or type(exc).__name__
    low = msg.lower()

    if "not found" in low or ("model" in low and ("pull" in low or "404" in low or "does not exist" in low)):
        return {
            "error_type": "model_not_installed",
            "message": f"Model '{model_name}' is not installed in Ollama. Run: ollama pull {model_name}",
            "install_command": f"ollama pull {model_name}",
        }
    if "timed out" in low or "timeout" in low:
        return {
            "error_type": "timeout",
            "message": f"Ollama request timed out while using '{model_name}' at {host}.",
            "install_command": None,
        }
    if (
        "connection" in low
        or "refused" in low
        or "connect" in low
        or "unreachable" in low
        or "name or service not known" in low
        or "failed to establish" in low
    ):
        return {
            "error_type": "ollama_unavailable",
            "message": f"Ollama is unreachable at {host}. Verify Ollama is running on Windows and reachable from WSL2.",
            "install_command": None,
        }
    if "loading" in low:
        return {
            "error_type": "model_loading",
            "message": f"Model '{model_name}' is currently loading or failed to load: {msg}",
            "install_command": None,
        }
    return {
        "error_type": "error",
        "message": msg,
        "install_command": None,
    }


class AIExecutionMonitor:
    """Thread-safe queue & execution telemetry tracker for memory-safe sequential Ollama inference."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._exec_lock = threading.Lock()
        self.queued_count: int = 0
        self.active_task: Optional[str] = None
        self.active_model: Optional[str] = None
        self.last_success_at: Optional[str] = None
        self.last_error: Optional[str] = None
        self.last_error_at: Optional[str] = None
        self.total_requests: int = 0

    def acquire(self, task_name: str, model_name: str) -> None:
        with self._lock:
            self.queued_count += 1
        self._exec_lock.acquire()
        with self._lock:
            self.queued_count = max(0, self.queued_count - 1)
            self.active_task = task_name
            self.active_model = model_name
            self.total_requests += 1

    def release(self, ok: bool, error: Optional[str] = None) -> None:
        with self._lock:
            if ok:
                self.last_success_at = _now_iso()
            elif error:
                self.last_error = error
                self.last_error_at = _now_iso()
            self.active_task = None
            self.active_model = None
        self._exec_lock.release()

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "queued_count": self.queued_count,
                "busy": self.active_task is not None,
                "active_task": self.active_task,
                "active_model": self.active_model,
                "last_success_at": self.last_success_at,
                "last_error": self.last_error,
                "last_error_at": self.last_error_at,
                "total_requests": self.total_requests,
            }


_GLOBAL_AI_MONITOR = AIExecutionMonitor()


class ModelAdapter:
    """
    Central Ollama client wrapper supporting role-based model routing,
    single-client reuse per host/timeout, sequential inference queue,
    retry/timeout/context-window controls, and dedicated embedding API calls.
    """

    def __init__(
        self,
        host: Optional[str] = None,
        default_model: Optional[str] = None,
        chat_model: Optional[str] = None,
        vision_model: Optional[str] = None,
        embed_model: Optional[str] = None,
        timeout_seconds: Optional[float] = None,
        keep_alive: Optional[str] = None,
        context_window: Optional[int] = None,
        max_retries: Optional[int] = None,
    ):
        self._explicit_host = host
        self._explicit_default_model = default_model
        self._explicit_chat_model = chat_model
        self._explicit_vision_model = vision_model
        self._explicit_embed_model = embed_model
        self._explicit_timeout = timeout_seconds
        self._explicit_keep_alive = keep_alive
        self._explicit_context_window = context_window
        self._explicit_max_retries = max_retries

        self._client_lock = threading.Lock()
        self._cached_client: Optional[Any] = None
        self._cached_client_key: Optional[tuple] = None

    @property
    def host(self) -> str:
        return (self._explicit_host or settings.OLLAMA_HOST or "http://localhost:11434").strip()

    @property
    def default_model(self) -> str:
        return (self._explicit_default_model or settings.OLLAMA_MODEL or "qwen3.5:4b").strip()

    @property
    def timeout_seconds(self) -> float:
        return float(self._explicit_timeout if self._explicit_timeout is not None else settings.OLLAMA_TIMEOUT_SECONDS)

    @property
    def keep_alive(self) -> str:
        return (self._explicit_keep_alive if self._explicit_keep_alive is not None else settings.OLLAMA_KEEP_ALIVE) or "5m"

    @property
    def context_window(self) -> int:
        return int(self._explicit_context_window if self._explicit_context_window is not None else settings.OLLAMA_CONTEXT_WINDOW)

    @property
    def max_retries(self) -> int:
        return max(0, int(self._explicit_max_retries if self._explicit_max_retries is not None else settings.OLLAMA_MAX_RETRIES))

    def get_client(self, timeout: Optional[float] = None) -> Any:
        """Return a reused ollama.Client for the configured host and timeout."""
        eff_timeout = float(timeout if timeout is not None else self.timeout_seconds)
        key = (self.host, eff_timeout)
        with self._client_lock:
            if self._cached_client is not None and self._cached_client_key == key:
                return self._cached_client
            try:
                client = ollama.Client(host=self.host, timeout=eff_timeout)
            except TypeError:
                # Backward-compatibility for mocked or older Client signatures
                client = ollama.Client(host=self.host)
            self._cached_client = client
            self._cached_client_key = key
            return client

    def resolve_model(self, role: str = "chat", model: Optional[str] = None) -> str:
        """
        Resolve target Ollama model for an explicit role with backward-compatible fallback
        to `OLLAMA_MODEL`.
        """
        if model and model.strip():
            return model.strip()

        role_norm = (role or "chat").strip().lower()
        legacy_default = self.default_model

        if role_norm in _EMBED_ROLES:
            configured = (self._explicit_embed_model or settings.OLLAMA_EMBED_MODEL or "").strip()
            return configured or "qwen3-embedding:0.6b"

        if role_norm in _VISION_ROLES:
            if self._explicit_vision_model and self._explicit_vision_model.strip():
                return self._explicit_vision_model.strip()
            if getattr(settings, "_VISION_MODEL_EXPLICIT", False) and (settings.OLLAMA_VISION_MODEL or "").strip():
                return settings.OLLAMA_VISION_MODEL.strip()
            env_vision = (settings.OLLAMA_VISION_MODEL or "").strip()
            if env_vision and env_vision != "qwen3.5:4b":
                return env_vision
            return legacy_default or env_vision or "qwen3.5:4b"

        if role_norm in _CHAT_ROLES:
            if self._explicit_chat_model and self._explicit_chat_model.strip():
                return self._explicit_chat_model.strip()
            if getattr(settings, "_CHAT_MODEL_EXPLICIT", False) and (settings.OLLAMA_CHAT_MODEL or "").strip():
                return settings.OLLAMA_CHAT_MODEL.strip()
            env_chat = (settings.OLLAMA_CHAT_MODEL or "").strip()
            if env_chat and env_chat != "qwen3.5:4b":
                return env_chat
            return legacy_default or env_chat or "qwen3.5:4b"

        return legacy_default or "qwen3.5:4b"

    def get_queue_status(self) -> Dict[str, Any]:
        return _GLOBAL_AI_MONITOR.snapshot()

    def _run_with_retries(
        self,
        task_name: str,
        target_model: str,
        fn,
    ) -> Dict[str, Any]:
        t0 = time.time()
        attempts = self.max_retries + 1
        last_err_info: Dict[str, Any] = {"error_type": "error", "message": "Unknown error", "install_command": None}

        _GLOBAL_AI_MONITOR.acquire(task_name, target_model)
        try:
            for attempt in range(attempts):
                try:
                    payload = fn()
                    elapsed_ms = int((time.time() - t0) * 1000)
                    _GLOBAL_AI_MONITOR.release(ok=True)
                    return {"ok": True, "elapsed_ms": elapsed_ms, **payload}
                except Exception as exc:
                    last_err_info = _classify_ollama_error(exc, target_model, self.host)
                    if last_err_info["error_type"] in ("model_not_installed", "timeout", "feature_disabled"):
                        break
                    if attempt < attempts - 1:
                        time.sleep(min(0.5 * (attempt + 1), 1.5))

            elapsed_ms = int((time.time() - t0) * 1000)
            _GLOBAL_AI_MONITOR.release(ok=False, error=last_err_info["message"])
            return {
                "ok": False,
                "error": last_err_info["message"],
                "error_type": last_err_info["error_type"],
                "install_command": last_err_info["install_command"],
                "elapsed_ms": elapsed_ms,
                "model": target_model,
            }
        except BaseException as exc:
            _GLOBAL_AI_MONITOR.release(ok=False, error=str(exc))
            raise

    def chat_structured(
        self,
        messages: List[Dict[str, Any]],
        schema: Type[BaseModel],
        model: Optional[str] = None,
        role: Optional[str] = None,
        images: Optional[List[str]] = None,
        temperature: float = 0.0,
        think: Optional[bool] = False,
    ) -> Dict[str, Any]:
        """
        Invokes local Ollama with structured output enforcement.
        Explicitly routes by role ('vision' when images are present or role='vision', else 'chat').
        Disables thinking mode (`think=False`) by default so thinking models like qwen3.5:4b
        produce structured JSON rapidly without timing out.
        """
        effective_role = role or ("vision" if images else "chat")
        target_model = self.resolve_model(role=effective_role, model=model)

        if (effective_role in _VISION_ROLES or images) and not settings.ENABLE_VISION:
            return {
                "ok": False,
                "error": "Vision processing is disabled in settings.",
                "error_type": "feature_disabled",
                "raw_response": None,
                "elapsed_ms": 0,
                "model": target_model,
            }

        formatted_msgs = [dict(m) for m in messages]
        if images and formatted_msgs:
            formatted_msgs[-1]["images"] = images

        client = self.get_client()

        def _call():
            kwargs: Dict[str, Any] = {
                "model": target_model,
                "messages": formatted_msgs,
                "format": schema.model_json_schema(),
                "options": {
                    "temperature": temperature,
                    "num_ctx": self.context_window,
                },
                "keep_alive": self.keep_alive,
            }
            if think is not None:
                kwargs["think"] = think
            try:
                response = client.chat(**kwargs)
            except TypeError:
                kwargs.pop("think", None)
                response = client.chat(**kwargs)
            raw_text = response.message.content
            parsed = schema.model_validate_json(raw_text)
            return {
                "structured": parsed,
                "raw_response": raw_text,
                "model": target_model,
            }

        res = self._run_with_retries(f"chat_structured:{effective_role}", target_model, _call)
        if not res["ok"]:
            res.setdefault("raw_response", None)
        return res

    def chat_completion(
        self,
        messages: List[Dict[str, Any]],
        model: Optional[str] = None,
        role: str = "chat",
        temperature: float = 0.3,
        think: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """Standard conversational/reasoning response from local Ollama using role routing."""
        target_model = self.resolve_model(role=role, model=model)
        client = self.get_client()

        def _call():
            kwargs: Dict[str, Any] = {
                "model": target_model,
                "messages": messages,
                "options": {
                    "temperature": temperature,
                    "num_ctx": self.context_window,
                },
                "keep_alive": self.keep_alive,
            }
            if think is not None:
                kwargs["think"] = think
            response = client.chat(**kwargs)
            return {
                "content": response.message.content,
                "model": target_model,
            }

        res = self._run_with_retries(f"chat_completion:{role}", target_model, _call)
        if not res["ok"]:
            res["content"] = f"Ollama local model note: {res['error']}"
        return res

    def embed(
        self,
        texts: Union[str, Sequence[str]],
        model: Optional[str] = None,
        role: str = "embed",
    ) -> Dict[str, Any]:
        """
        Compute text embeddings using Ollama's dedicated embedding API (`client.embed`),
        never the chat completion API.
        """
        target_model = self.resolve_model(role=role, model=model)
        if not settings.ENABLE_EMBEDDINGS:
            return {
                "ok": False,
                "embeddings": [],
                "error": "Embeddings are disabled in settings.",
                "error_type": "feature_disabled",
                "elapsed_ms": 0,
                "model": target_model,
            }

        input_items = [texts] if isinstance(texts, str) else list(texts)
        if not input_items:
            return {
                "ok": True,
                "embeddings": [],
                "elapsed_ms": 0,
                "model": target_model,
            }

        client = self.get_client()

        def _call():
            response = client.embed(
                model=target_model,
                input=input_items if len(input_items) > 1 else input_items[0],
                keep_alive=self.keep_alive,
            )
            if isinstance(response, dict):
                raw_vecs = response.get("embeddings") or (
                    [response["embedding"]] if "embedding" in response else []
                )
            else:
                raw_vecs = getattr(response, "embeddings", None)
                if raw_vecs is None and hasattr(response, "embedding"):
                    raw_vecs = [getattr(response, "embedding")]
            vectors = [[float(x) for x in vec] for vec in (raw_vecs or [])]
            if not vectors:
                raise ValueError(f"Ollama embedding model '{target_model}' returned empty embeddings.")
            return {
                "embeddings": vectors,
                "model": target_model,
            }

        res = self._run_with_retries("embed", target_model, _call)
        if not res["ok"]:
            res.setdefault("embeddings", [])
        return res


# Shared singleton adapter so Ollama client reuse and sequential queue apply app-wide
shared_model_adapter = ModelAdapter()
