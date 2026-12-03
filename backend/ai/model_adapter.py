"""
Model Abstraction Layer
Single entry point for all local Ollama model interactions:
- 5-role model registry (main_chat, reasoning, fast_classifier, vision, embedding)
- Hardware-aware concurrency queue (OLLAMA_NUM_PARALLEL=1, OLLAMA_MAX_LOADED_MODELS=1)
- Safe sequential model switching & unloading (keep_alive=0 inside execution lock)
- DeepSeek thinking-token sanitization for clean user-facing answers
- Structured schema validation with bounded retries & malformed-output handling
- Model availability validation & explicit safe fallback support
- Central model usage observability logging
"""

from __future__ import annotations

import logging
import re
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple, Type, Union

import ollama
from pydantic import BaseModel, ValidationError

from backend.core.config import settings
from backend.ai.model_registry import (
    ModelRegistry,
    ModelRole,
    ROLE_SPECS,
    model_matches_installed,
    normalize_model_tag,
    normalize_role,
)
from backend.ai.usage_logger import ModelUsageEvent, ModelUsageTracker, shared_usage_tracker

logger = logging.getLogger(__name__)

_THINK_BLOCK_RE = re.compile(r"<think>[\s\S]*?</think>", re.IGNORECASE)
_UNCLOSED_THINK_RE = re.compile(r"<think>[\s\S]*$", re.IGNORECASE)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def strip_reasoning_tokens(text: Optional[str]) -> Tuple[str, bool]:
    """
    Strip internal DeepSeek/reasoning `<think>...</think>` blocks so user-facing
    answers contain only the clean final output.
    """
    raw = str(text or "")
    if "<think" not in raw.lower():
        return raw.strip(), False
    cleaned = _THINK_BLOCK_RE.sub("", raw)
    cleaned = _UNCLOSED_THINK_RE.sub("", cleaned)
    return cleaned.strip(), True


def _strip_json_fences(raw_text: str) -> str:
    txt = raw_text.strip()
    if txt.startswith("```"):
        txt = re.sub(r"^```(?:json)?\s*", "", txt, flags=re.IGNORECASE)
        txt = re.sub(r"\s*```$", "", txt).strip()
    return txt


def _extract_token_counts(response: Any) -> Tuple[Optional[int], Optional[int]]:
    if response is None:
        return None, None
    if isinstance(response, dict):
        in_tok = response.get("prompt_eval_count")
        out_tok = response.get("eval_count")
    else:
        in_tok = getattr(response, "prompt_eval_count", None)
        out_tok = getattr(response, "eval_count", None)
    try:
        in_val = int(in_tok) if isinstance(in_tok, (int, float)) else None
    except (TypeError, ValueError):
        in_val = None
    try:
        out_val = int(out_tok) if isinstance(out_tok, (int, float)) else None
    except (TypeError, ValueError):
        out_val = None
    return in_val, out_val


def _classify_ollama_error(exc: Exception, model_name: str, host: str) -> Dict[str, Any]:
    """Classify Ollama failures into actionable statuses and install instructions."""
    if isinstance(exc, ValidationError) or exc.__class__.__name__ == "JSONDecodeError":
        return {
            "error_type": "malformed_output",
            "message": f"Model '{model_name}' returned malformed structured output.",
            "install_command": None,
        }

    msg = str(exc) or type(exc).__name__
    low = msg.lower()

    if "cancelled" in low or "canceled" in low or "abandoned" in low:
        return {
            "error_type": "cancelled",
            "message": f"AI request using '{model_name}' was cancelled.",
            "install_command": None,
        }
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
    """Thread-safe queue, concurrency gate, and active-model tracker for Ollama inference."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._gate_cond = threading.Condition(self._lock)
        self.queued_count: int = 0
        self.active_count: int = 0
        self.active_tasks: List[Dict[str, str]] = []
        self.active_task: Optional[str] = None
        self.active_model: Optional[str] = None
        self.active_role: Optional[str] = None
        self.last_loaded_model: Optional[str] = None
        self.last_success_at: Optional[str] = None
        self.last_error: Optional[str] = None
        self.last_error_at: Optional[str] = None
        self.total_requests: int = 0

    def acquire(
        self,
        task_name: str,
        model_name: str,
        role: str = "main_chat",
        max_parallel: int = 1,
        cancel_event: Optional[threading.Event] = None,
    ) -> Optional[str]:
        """
        Acquire an execution slot respecting `max_parallel`.
        Returns previous loaded model name if switching models under single-model memory mode.
        """
        limit = max(1, int(max_parallel or 1))
        with self._gate_cond:
            self.queued_count += 1
            try:
                while self.active_count >= limit:
                    if cancel_event is not None and cancel_event.is_set():
                        raise InterruptedError("Request cancelled while waiting in AI queue.")
                    self._gate_cond.wait(timeout=0.25)
                if cancel_event is not None and cancel_event.is_set():
                    raise InterruptedError("Request cancelled before execution.")
            except BaseException:
                self.queued_count = max(0, self.queued_count - 1)
                raise

            self.queued_count = max(0, self.queued_count - 1)
            self.active_count += 1
            self.active_tasks.append({"task": task_name, "model": model_name, "role": role})
            self.active_task = task_name
            self.active_model = model_name
            self.active_role = role
            self.total_requests += 1
            prev_model = self.last_loaded_model
            return prev_model

    def mark_loaded_model(self, model_name: str) -> None:
        with self._lock:
            self.last_loaded_model = model_name

    def release(
        self,
        ok: bool,
        task_name: Optional[str] = None,
        error: Optional[str] = None,
    ) -> None:
        with self._gate_cond:
            self.active_count = max(0, self.active_count - 1)
            if task_name:
                for idx, item in enumerate(self.active_tasks):
                    if item["task"] == task_name:
                        self.active_tasks.pop(idx)
                        break
            elif self.active_tasks:
                self.active_tasks.pop(0)

            if ok:
                self.last_success_at = _now_iso()
            elif error:
                self.last_error = error
                self.last_error_at = _now_iso()

            if self.active_tasks:
                self.active_task = self.active_tasks[0]["task"]
                self.active_model = self.active_tasks[0]["model"]
                self.active_role = self.active_tasks[0]["role"]
            else:
                self.active_task = None
                self.active_model = None
                self.active_role = None
            self._gate_cond.notify_all()

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "queued_count": self.queued_count,
                "busy": self.active_count > 0,
                "active_count": self.active_count,
                "max_parallel": max(1, int(getattr(settings, "OLLAMA_NUM_PARALLEL", 1) or 1)),
                "max_loaded_models": max(1, int(getattr(settings, "OLLAMA_MAX_LOADED_MODELS", 1) or 1)),
                "active_task": self.active_task,
                "active_model": self.active_model,
                "active_role": self.active_role,
                "last_loaded_model": self.last_loaded_model,
                "last_success_at": self.last_success_at,
                "last_error": self.last_error,
                "last_error_at": self.last_error_at,
                "total_requests": self.total_requests,
            }


_GLOBAL_AI_MONITOR = AIExecutionMonitor()


class ModelAdapter:
    """
    Central Ollama client wrapper supporting 5-role routing, model registry & validation,
    single-client reuse per host/timeout, hardware-aware concurrency & model unloading,
    retries, thinking-token stripping, structured output validation, and usage telemetry.
    """

    def __init__(
        self,
        host: Optional[str] = None,
        default_model: Optional[str] = None,
        chat_model: Optional[str] = None,
        reasoning_model: Optional[str] = None,
        fast_model: Optional[str] = None,
        vision_model: Optional[str] = None,
        embed_model: Optional[str] = None,
        fallback_models: Optional[Dict[str, str]] = None,
        timeout_seconds: Optional[float] = None,
        keep_alive: Optional[str] = None,
        context_window: Optional[int] = None,
        max_retries: Optional[int] = None,
        usage_tracker: Optional[ModelUsageTracker] = None,
        db_path: Optional[str] = None,
    ):
        self._explicit_host = host
        self._explicit_default_model = default_model
        self._explicit_chat_model = chat_model
        self._explicit_reasoning_model = reasoning_model
        self._explicit_fast_model = fast_model
        self._explicit_vision_model = vision_model
        self._explicit_embed_model = embed_model
        self._explicit_fallbacks: Dict[ModelRole, Optional[str]] = {
            normalize_role(k): v for k, v in (fallback_models or {}).items()
        }
        self._explicit_timeout = timeout_seconds
        self._explicit_keep_alive = keep_alive
        self._explicit_context_window = context_window
        self._explicit_max_retries = max_retries
        self._usage_tracker = usage_tracker or shared_usage_tracker
        self._db_path = db_path

        self._client_lock = threading.Lock()
        self._cached_client: Optional[Any] = None
        self._cached_client_key: Optional[tuple] = None

        self._installed_cache_lock = threading.Lock()
        self._installed_cache: Optional[Tuple[str, float, List[str]]] = None

    @property
    def registry(self) -> ModelRegistry:
        return ModelRegistry(
            explicit_models={
                ModelRole.MAIN_CHAT: self._explicit_chat_model,
                ModelRole.REASONING: self._explicit_reasoning_model,
                ModelRole.FAST_CLASSIFIER: self._explicit_fast_model,
                ModelRole.VISION: self._explicit_vision_model,
                ModelRole.EMBEDDING: self._explicit_embed_model,
            },
            explicit_default_model=self._explicit_default_model,
            explicit_fallbacks=self._explicit_fallbacks,
        )

    @property
    def host(self) -> str:
        return (self._explicit_host or settings.OLLAMA_HOST or "http://localhost:11434").strip()

    @property
    def default_model(self) -> str:
        return (self._explicit_default_model or settings.OLLAMA_MODEL or "qwen3.5:4b").strip()

    @property
    def timeout_seconds(self) -> float:
        default_t = getattr(settings, "OLLAMA_REQUEST_TIMEOUT", None)
        if default_t is None:
            default_t = settings.OLLAMA_TIMEOUT_SECONDS
        return float(self._explicit_timeout if self._explicit_timeout is not None else default_t)

    @property
    def keep_alive(self) -> str:
        return (self._explicit_keep_alive if self._explicit_keep_alive is not None else settings.OLLAMA_KEEP_ALIVE) or "5m"

    @property
    def context_window(self) -> int:
        return int(self._explicit_context_window if self._explicit_context_window is not None else settings.OLLAMA_CONTEXT_WINDOW)

    @property
    def max_retries(self) -> int:
        return max(0, int(self._explicit_max_retries if self._explicit_max_retries is not None else settings.OLLAMA_MAX_RETRIES))

    @property
    def num_parallel(self) -> int:
        return max(1, int(getattr(settings, "OLLAMA_NUM_PARALLEL", 1) or 1))

    @property
    def max_loaded_models(self) -> int:
        return max(1, int(getattr(settings, "OLLAMA_MAX_LOADED_MODELS", 1) or 1))

    def get_client(self, timeout: Optional[float] = None) -> Any:
        """
        Return a reused ollama.Client for the configured host and default timeout.
        When a custom short probe `timeout` differs from `self.timeout_seconds`,
        reuse an existing cached client if it matches, or return a non-clobbering
        temporary client so injected/main clients are never overwritten.
        """
        eff_timeout = float(timeout if timeout is not None else self.timeout_seconds)
        key = (self.host, eff_timeout)
        with self._client_lock:
            if self._cached_client is not None and self._cached_client_key == key:
                return self._cached_client
            try:
                client = ollama.Client(host=self.host, timeout=eff_timeout)
            except TypeError:
                client = ollama.Client(host=self.host)
            if timeout is None or eff_timeout == self.timeout_seconds:
                self._cached_client = client
                self._cached_client_key = key
            return client

    def resolve_model_details(
        self,
        role: Union[str, ModelRole] = ModelRole.MAIN_CHAT,
        model: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Return full resolution metadata (role, configured_model, resolved_model, fallback_model, source)."""
        return self.registry.resolve(role=role, model_override=model)

    def resolve_model(
        self,
        role: Union[str, ModelRole] = "chat",
        model: Optional[str] = None,
    ) -> str:
        """Resolve the target Ollama model name for a logical role."""
        return self.registry.resolve(role=role, model_override=model)["resolved_model"]

    def get_queue_status(self) -> Dict[str, Any]:
        return _GLOBAL_AI_MONITOR.snapshot()

    def list_installed_models(self, use_cache: bool = True, cache_ttl_seconds: float = 30.0) -> Optional[List[str]]:
        """
        Query installed models from Ollama `/api/tags`.
        Returns None if Ollama cannot be queried or the client is an unconfigured mock.
        """
        now = time.time()
        if use_cache:
            with self._installed_cache_lock:
                if self._installed_cache is not None:
                    c_host, c_ts, c_models = self._installed_cache
                    if c_host == self.host and (now - c_ts) <= cache_ttl_seconds:
                        return list(c_models)

        try:
            with self._client_lock:
                cached = (
                    self._cached_client
                    if (self._cached_client is not None and self._cached_client_key and self._cached_client_key[0] == self.host)
                    else None
                )
            client = cached if cached is not None else self.get_client()
            tags_resp = client.list()
        except Exception:
            return None

        raw_models = (
            tags_resp.get("models", [])
            if isinstance(tags_resp, dict)
            else getattr(tags_resp, "models", None)
        )
        if not isinstance(raw_models, list):
            # e.g. MagicMock in unit tests where client.list wasn't explicitly configured
            return None

        installed: List[str] = []
        for m in raw_models:
            m_name = m.get("model") or m.get("name") if isinstance(m, dict) else (
                getattr(m, "model", None) or getattr(m, "name", None)
            )
            if isinstance(m_name, str) and m_name.strip():
                installed.append(m_name.strip())

        with self._installed_cache_lock:
            self._installed_cache = (self.host, now, list(installed))
        return installed

    def invalidate_model_cache(self) -> None:
        with self._installed_cache_lock:
            self._installed_cache = None

    def validate_model_for_role(
        self,
        role: Union[str, ModelRole],
        model: Optional[str] = None,
        allow_fallback: bool = True,
    ) -> Dict[str, Any]:
        """
        Validate the configured model for `role` against Ollama's installed models.
        Never auto-pulls missing models and never silently routes to an unsafe role.
        """
        details = self.resolve_model_details(role=role, model=model)
        canon_role: ModelRole = details["role"]
        configured = details["configured_model"]
        fallback = details["fallback_model"]

        installed = self.list_installed_models(use_cache=True)
        if installed is None:
            # Ollama tags unavailable (offline or mocked) — let execution path handle connectivity cleanly
            return {
                "ok": True,
                "validated": False,
                "role": canon_role.value,
                "configured_model": configured,
                "selected_model": configured,
                "fallback_used": False,
                "fallback_model": fallback,
            }

        if model_matches_installed(configured, installed):
            return {
                "ok": True,
                "validated": True,
                "role": canon_role.value,
                "configured_model": configured,
                "selected_model": configured,
                "fallback_used": False,
                "fallback_model": fallback,
            }

        if allow_fallback and fallback and model_matches_installed(fallback, installed):
            ok_fb, _ = self.registry.validate_fallback_candidate(canon_role, fallback)
            if ok_fb:
                logger.warning(
                    "Model '%s' for role '%s' not installed; using explicitly configured fallback '%s'.",
                    configured,
                    canon_role.value,
                    fallback,
                )
                return {
                    "ok": True,
                    "validated": True,
                    "role": canon_role.value,
                    "configured_model": configured,
                    "selected_model": fallback,
                    "fallback_used": True,
                    "fallback_model": fallback,
                }

        return {
            "ok": False,
            "validated": True,
            "role": canon_role.value,
            "configured_model": configured,
            "selected_model": configured,
            "fallback_used": False,
            "fallback_model": fallback,
            "error_type": "model_not_installed",
            "error": (
                f"Model '{configured}' configured for role '{canon_role.value}' is not installed in Ollama. "
                f"Run: ollama pull {configured}"
            ),
            "install_command": f"ollama pull {configured}",
        }

    def _unload_model_if_needed(
        self,
        client: Any,
        prev_model: Optional[str],
        next_model: str,
    ) -> None:
        """
        When OLLAMA_MAX_LOADED_MODELS <= 1 and switching to a different model,
        unload the previous model safely inside the execution gate.
        """
        if self.max_loaded_models > 1 or not prev_model:
            return
        if normalize_model_tag(prev_model) == normalize_model_tag(next_model):
            return
        if not hasattr(client, "generate"):
            return
        try:
            client.generate(model=prev_model, prompt="", keep_alive=0)
            logger.info("Unloaded previous Ollama model '%s' before loading '%s'.", prev_model, next_model)
        except Exception as exc:
            logger.debug("Non-fatal unload skipped for '%s': %s", prev_model, exc)

    def _record_usage(
        self,
        *,
        request_id: str,
        agent_name: str,
        role: ModelRole,
        actual_model: str,
        configured_model: str,
        task_type: str,
        requested_at: str,
        completed_at: str,
        duration_ms: int,
        success: bool,
        error_category: Optional[str] = None,
        error_message: Optional[str] = None,
        retry_count: int = 0,
        input_tokens: Optional[int] = None,
        output_tokens: Optional[int] = None,
        fallback_used: bool = False,
    ) -> None:
        self._usage_tracker.record(
            ModelUsageEvent(
                request_id=request_id,
                agent_name=agent_name,
                model_role=role.value,
                actual_model_name=actual_model,
                configured_model_name=configured_model,
                task_type=task_type,
                requested_at=requested_at,
                completed_at=completed_at,
                duration_ms=duration_ms,
                success=success,
                error_category=error_category,
                error_message=error_message,
                retry_count=retry_count,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                fallback_used=fallback_used,
            ),
            db_path=self._db_path,
        )

    def _run_with_retries(
        self,
        *,
        task_name: str,
        task_type: str,
        agent_name: str,
        role: ModelRole,
        configured_model: str,
        target_model: str,
        fallback_model: Optional[str],
        fallback_used: bool,
        fn,
        cancel_event: Optional[threading.Event] = None,
    ) -> Dict[str, Any]:
        request_id = uuid.uuid4().hex[:12]
        requested_at = _now_iso()
        t0 = time.time()
        attempts = self.max_retries + 1
        active_target = target_model
        used_fallback = fallback_used
        last_err_info: Dict[str, Any] = {"error_type": "error", "message": "Unknown error", "install_command": None}
        retries_performed = 0

        try:
            prev_model = _GLOBAL_AI_MONITOR.acquire(
                task_name,
                active_target,
                role=role.value,
                max_parallel=self.num_parallel,
                cancel_event=cancel_event,
            )
        except InterruptedError as cancel_exc:
            elapsed_ms = int((time.time() - t0) * 1000)
            self._record_usage(
                request_id=request_id,
                agent_name=agent_name,
                role=role,
                actual_model=active_target,
                configured_model=configured_model,
                task_type=task_type,
                requested_at=requested_at,
                completed_at=_now_iso(),
                duration_ms=elapsed_ms,
                success=False,
                error_category="cancelled",
                error_message=str(cancel_exc),
                retry_count=0,
                fallback_used=used_fallback,
            )
            return {
                "ok": False,
                "request_id": request_id,
                "error": str(cancel_exc),
                "error_type": "cancelled",
                "install_command": None,
                "elapsed_ms": elapsed_ms,
                "model": active_target,
                "configured_model": configured_model,
                "role": role.value,
                "fallback_used": used_fallback,
            }

        try:
            client = self.get_client()
            self._unload_model_if_needed(client, prev_model, active_target)

            for attempt in range(attempts):
                if cancel_event is not None and cancel_event.is_set():
                    last_err_info = {
                        "error_type": "cancelled",
                        "message": f"AI request using '{active_target}' was cancelled.",
                        "install_command": None,
                    }
                    break
                try:
                    payload = fn(active_target)
                    elapsed_ms = int((time.time() - t0) * 1000)
                    in_tok = payload.pop("_input_tokens", None)
                    out_tok = payload.pop("_output_tokens", None)
                    _GLOBAL_AI_MONITOR.mark_loaded_model(active_target)
                    _GLOBAL_AI_MONITOR.release(ok=True, task_name=task_name)
                    logger.info(
                        "Ollama call succeeded role=%s model=%s agent=%s task=%s duration_ms=%d retries=%d fallback=%s",
                        role.value,
                        active_target,
                        agent_name,
                        task_type,
                        elapsed_ms,
                        retries_performed,
                        used_fallback,
                    )
                    self._record_usage(
                        request_id=request_id,
                        agent_name=agent_name,
                        role=role,
                        actual_model=active_target,
                        configured_model=configured_model,
                        task_type=task_type,
                        requested_at=requested_at,
                        completed_at=_now_iso(),
                        duration_ms=elapsed_ms,
                        success=True,
                        retry_count=retries_performed,
                        input_tokens=in_tok,
                        output_tokens=out_tok,
                        fallback_used=used_fallback,
                    )
                    return {
                        "ok": True,
                        "request_id": request_id,
                        "elapsed_ms": elapsed_ms,
                        "role": role.value,
                        "configured_model": configured_model,
                        "fallback_used": used_fallback,
                        "retry_count": retries_performed,
                        "input_tokens": in_tok,
                        "output_tokens": out_tok,
                        **payload,
                    }
                except Exception as exc:
                    last_err_info = _classify_ollama_error(exc, active_target, self.host)
                    # If model missing and an explicit valid fallback is configured, try fallback once
                    if (
                        last_err_info["error_type"] == "model_not_installed"
                        and not used_fallback
                        and fallback_model
                    ):
                        ok_fb, _ = self.registry.validate_fallback_candidate(role, fallback_model)
                        if ok_fb:
                            logger.warning(
                                "Primary model '%s' unavailable; switching to explicit fallback '%s' for role '%s'.",
                                active_target,
                                fallback_model,
                                role.value,
                            )
                            self._unload_model_if_needed(client, active_target, fallback_model)
                            active_target = fallback_model
                            used_fallback = True
                            retries_performed += 1
                            continue

                    if last_err_info["error_type"] in ("model_not_installed", "timeout", "feature_disabled", "cancelled"):
                        break
                    if attempt < attempts - 1:
                        retries_performed += 1
                        time.sleep(min(0.5 * (attempt + 1), 1.5))

            elapsed_ms = int((time.time() - t0) * 1000)
            _GLOBAL_AI_MONITOR.release(ok=False, task_name=task_name, error=last_err_info["message"])
            logger.warning(
                "Ollama call failed role=%s model=%s agent=%s task=%s error_type=%s duration_ms=%d",
                role.value,
                active_target,
                agent_name,
                task_type,
                last_err_info["error_type"],
                elapsed_ms,
            )
            self._record_usage(
                request_id=request_id,
                agent_name=agent_name,
                role=role,
                actual_model=active_target,
                configured_model=configured_model,
                task_type=task_type,
                requested_at=requested_at,
                completed_at=_now_iso(),
                duration_ms=elapsed_ms,
                success=False,
                error_category=last_err_info["error_type"],
                error_message=last_err_info["message"],
                retry_count=retries_performed,
                fallback_used=used_fallback,
            )
            return {
                "ok": False,
                "request_id": request_id,
                "error": last_err_info["message"],
                "error_type": last_err_info["error_type"],
                "install_command": last_err_info["install_command"],
                "elapsed_ms": elapsed_ms,
                "model": active_target,
                "configured_model": configured_model,
                "role": role.value,
                "fallback_used": used_fallback,
                "retry_count": retries_performed,
            }
        except BaseException as exc:
            _GLOBAL_AI_MONITOR.release(ok=False, task_name=task_name, error=str(exc))
            raise

    def chat_structured(
        self,
        messages: List[Dict[str, Any]],
        schema: Type[BaseModel],
        model: Optional[str] = None,
        role: Optional[Union[str, ModelRole]] = None,
        images: Optional[List[str]] = None,
        temperature: float = 0.0,
        think: Optional[bool] = False,
        agent_name: str = "direct",
        task_type: str = "structured_extraction",
        cancel_event: Optional[threading.Event] = None,
    ) -> Dict[str, Any]:
        """
        Invoke local Ollama with strict Pydantic JSON schema validation.
        Routes by role ('vision' when images are present or role='vision', else requested role).
        Disables thinking mode (`think=False`) by default and strips any residual `<think>` tags.
        """
        effective_role_in = role or (ModelRole.VISION if images else ModelRole.FAST_CLASSIFIER)
        canon_role = normalize_role(effective_role_in)

        if (canon_role == ModelRole.VISION or images) and not settings.ENABLE_VISION:
            details = self.resolve_model_details(role=canon_role, model=model)
            return {
                "ok": False,
                "error": "Vision processing is disabled in settings.",
                "error_type": "feature_disabled",
                "raw_response": None,
                "elapsed_ms": 0,
                "model": details["resolved_model"],
                "configured_model": details["configured_model"],
                "role": canon_role.value,
                "fallback_used": False,
            }

        if canon_role == ModelRole.EMBEDDING:
            details = self.resolve_model_details(role=canon_role, model=model)
            return {
                "ok": False,
                "error": "Embedding model cannot be used for chat completion.",
                "error_type": "invalid_role",
                "raw_response": None,
                "elapsed_ms": 0,
                "model": details["resolved_model"],
                "configured_model": details["configured_model"],
                "role": canon_role.value,
                "fallback_used": False,
            }

        validation = self.validate_model_for_role(
            role=canon_role,
            model=model,
            allow_fallback=True,
        )
        if not validation["ok"]:
            self._record_usage(
                request_id=uuid.uuid4().hex[:12],
                agent_name=agent_name,
                role=canon_role,
                actual_model=validation["selected_model"],
                configured_model=validation["configured_model"],
                task_type=task_type,
                requested_at=_now_iso(),
                completed_at=_now_iso(),
                duration_ms=0,
                success=False,
                error_category=validation["error_type"],
                error_message=validation["error"],
                fallback_used=False,
            )
            return {
                "ok": False,
                "error": validation["error"],
                "error_type": validation["error_type"],
                "install_command": validation.get("install_command"),
                "raw_response": None,
                "elapsed_ms": 0,
                "model": validation["selected_model"],
                "configured_model": validation["configured_model"],
                "role": canon_role.value,
                "fallback_used": False,
            }

        target_model = validation["selected_model"]
        configured_model = validation["configured_model"]
        fallback_model = validation.get("fallback_model")
        fallback_used = bool(validation.get("fallback_used", False))

        formatted_msgs = [dict(m) for m in messages]
        if images and formatted_msgs:
            formatted_msgs[-1]["images"] = images

        client = self.get_client()

        def _call(model_to_call: str) -> Dict[str, Any]:
            kwargs: Dict[str, Any] = {
                "model": model_to_call,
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

            raw_text = response.message.content if hasattr(response, "message") else response["message"]["content"]
            clean_text, _ = strip_reasoning_tokens(raw_text)
            clean_json = _strip_json_fences(clean_text)
            parsed = schema.model_validate_json(clean_json)
            in_tok, out_tok = _extract_token_counts(response)
            return {
                "structured": parsed,
                "raw_response": clean_json,
                "model": model_to_call,
                "_input_tokens": in_tok,
                "_output_tokens": out_tok,
            }

        res = self._run_with_retries(
            task_name=f"chat_structured:{canon_role.value}",
            task_type=task_type,
            agent_name=agent_name,
            role=canon_role,
            configured_model=configured_model,
            target_model=target_model,
            fallback_model=fallback_model,
            fallback_used=fallback_used,
            fn=_call,
            cancel_event=cancel_event,
        )
        if not res["ok"]:
            res.setdefault("raw_response", None)
        return res

    def chat_completion(
        self,
        messages: List[Dict[str, Any]],
        model: Optional[str] = None,
        role: Union[str, ModelRole] = ModelRole.MAIN_CHAT,
        temperature: float = 0.3,
        think: Optional[bool] = None,
        agent_name: str = "direct",
        task_type: str = "chat_completion",
        cancel_event: Optional[threading.Event] = None,
    ) -> Dict[str, Any]:
        """
        Standard conversational or reasoning response using central role routing.
        Strips raw `<think>...</think>` tokens before returning `content`.
        """
        canon_role = normalize_role(role)
        if canon_role == ModelRole.EMBEDDING:
            details = self.resolve_model_details(role=canon_role, model=model)
            return {
                "ok": False,
                "error": "Embedding model cannot be used for chat completion.",
                "error_type": "invalid_role",
                "content": "Ollama local model note: Embedding model cannot be used for chat completion.",
                "elapsed_ms": 0,
                "model": details["resolved_model"],
                "configured_model": details["configured_model"],
                "role": canon_role.value,
                "fallback_used": False,
            }

        validation = self.validate_model_for_role(
            role=canon_role,
            model=model,
            allow_fallback=True,
        )
        if not validation["ok"]:
            self._record_usage(
                request_id=uuid.uuid4().hex[:12],
                agent_name=agent_name,
                role=canon_role,
                actual_model=validation["selected_model"],
                configured_model=validation["configured_model"],
                task_type=task_type,
                requested_at=_now_iso(),
                completed_at=_now_iso(),
                duration_ms=0,
                success=False,
                error_category=validation["error_type"],
                error_message=validation["error"],
                fallback_used=False,
            )
            return {
                "ok": False,
                "error": validation["error"],
                "error_type": validation["error_type"],
                "install_command": validation.get("install_command"),
                "content": f"Ollama local model note: {validation['error']}",
                "elapsed_ms": 0,
                "model": validation["selected_model"],
                "configured_model": validation["configured_model"],
                "role": canon_role.value,
                "fallback_used": False,
            }

        target_model = validation["selected_model"]
        configured_model = validation["configured_model"]
        fallback_model = validation.get("fallback_model")
        fallback_used = bool(validation.get("fallback_used", False))

        client = self.get_client()

        def _call(model_to_call: str) -> Dict[str, Any]:
            kwargs: Dict[str, Any] = {
                "model": model_to_call,
                "messages": messages,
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

            raw_content = response.message.content if hasattr(response, "message") else response["message"]["content"]
            clean_content, had_thinking = strip_reasoning_tokens(raw_content)
            in_tok, out_tok = _extract_token_counts(response)
            return {
                "content": clean_content,
                "thinking_stripped": had_thinking,
                "model": model_to_call,
                "_input_tokens": in_tok,
                "_output_tokens": out_tok,
            }

        res = self._run_with_retries(
            task_name=f"chat_completion:{canon_role.value}",
            task_type=task_type,
            agent_name=agent_name,
            role=canon_role,
            configured_model=configured_model,
            target_model=target_model,
            fallback_model=fallback_model,
            fallback_used=fallback_used,
            fn=_call,
            cancel_event=cancel_event,
        )
        if not res["ok"]:
            res["content"] = f"Ollama local model note: {res['error']}"
        return res

    def embed(
        self,
        texts: Union[str, Sequence[str]],
        model: Optional[str] = None,
        role: Union[str, ModelRole] = ModelRole.EMBEDDING,
        agent_name: str = "embedding_service",
        task_type: str = "embedding",
        cancel_event: Optional[threading.Event] = None,
    ) -> Dict[str, Any]:
        """
        Compute text embeddings strictly using Ollama's dedicated embedding API (`client.embed`),
        never the chat completion API and never falling back to a non-embedding model.
        """
        canon_role = normalize_role(role)
        if canon_role != ModelRole.EMBEDDING:
            canon_role = ModelRole.EMBEDDING

        details = self.resolve_model_details(role=canon_role, model=model)
        target_model = details["resolved_model"]
        configured_model = details["configured_model"]

        if not settings.ENABLE_EMBEDDINGS:
            return {
                "ok": False,
                "embeddings": [],
                "error": "Embeddings are disabled in settings.",
                "error_type": "feature_disabled",
                "elapsed_ms": 0,
                "model": target_model,
                "configured_model": configured_model,
                "role": canon_role.value,
                "fallback_used": False,
            }

        input_items = [texts] if isinstance(texts, str) else list(texts)
        if not input_items:
            return {
                "ok": True,
                "embeddings": [],
                "elapsed_ms": 0,
                "model": target_model,
                "configured_model": configured_model,
                "role": canon_role.value,
                "fallback_used": False,
            }

        validation = self.validate_model_for_role(role=canon_role, model=model, allow_fallback=False)
        if not validation["ok"]:
            self._record_usage(
                request_id=uuid.uuid4().hex[:12],
                agent_name=agent_name,
                role=canon_role,
                actual_model=target_model,
                configured_model=configured_model,
                task_type=task_type,
                requested_at=_now_iso(),
                completed_at=_now_iso(),
                duration_ms=0,
                success=False,
                error_category=validation["error_type"],
                error_message=validation["error"],
                fallback_used=False,
            )
            return {
                "ok": False,
                "embeddings": [],
                "error": validation["error"],
                "error_type": validation["error_type"],
                "install_command": validation.get("install_command"),
                "elapsed_ms": 0,
                "model": target_model,
                "configured_model": configured_model,
                "role": canon_role.value,
                "fallback_used": False,
            }

        client = self.get_client()

        def _call(model_to_call: str) -> Dict[str, Any]:
            response = client.embed(
                model=model_to_call,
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
                raise ValueError(f"Ollama embedding model '{model_to_call}' returned empty embeddings.")
            in_tok, out_tok = _extract_token_counts(response)
            return {
                "embeddings": vectors,
                "model": model_to_call,
                "_input_tokens": in_tok,
                "_output_tokens": out_tok,
            }

        res = self._run_with_retries(
            task_name="embed",
            task_type=task_type,
            agent_name=agent_name,
            role=canon_role,
            configured_model=configured_model,
            target_model=target_model,
            fallback_model=None,
            fallback_used=False,
            fn=_call,
            cancel_event=cancel_event,
        )
        if not res["ok"]:
            res.setdefault("embeddings", [])
        return res


# Shared singleton adapter so Ollama client reuse and sequential queue apply app-wide
shared_model_adapter = ModelAdapter()
