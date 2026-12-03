"""
Central Ollama Connectivity & Health Service + Honest System Resource Inspection
Checks Ollama API connectivity, all five role models (main_chat, reasoning,
fast_classifier, vision, embedding), loading status, and provides clear
installation instructions without ever auto-pulling models.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from typing import Any, Dict, List, Optional

from backend.core.config import settings
from backend.ai.model_adapter import ModelAdapter, shared_model_adapter
from backend.ai.model_registry import (
    InvalidModelRoleError,
    ModelRole,
    ROLE_SPECS,
    model_matches_installed,
    normalize_role,
)


def _normalize_model_tag(name: str) -> str:
    clean = (name or "").strip().lower()
    if ":" not in clean and clean:
        return f"{clean}:latest"
    return clean


def _model_matches_installed(target: str, installed_names: List[str]) -> bool:
    return model_matches_installed(target, installed_names)


def get_wsl_windows_host_hint() -> Optional[str]:
    """Detect default gateway IP inside WSL2 (often the Windows host IP) without hardcoding."""
    try:
        res = subprocess.run(
            ["ip", "route", "show", "default"],
            capture_output=True,
            text=True,
            timeout=1.5,
            check=False,
        )
        if res.returncode == 0:
            for line in res.stdout.splitlines():
                parts = line.split()
                if "via" in parts:
                    idx = parts.index("via")
                    if idx + 1 < len(parts):
                        return parts[idx + 1]
    except Exception:
        pass
    return None


def inspect_system_resources() -> Dict[str, Any]:
    """
    Collect honest local RAM and GPU metrics when reliably detectable.
    Never fabricates hardware numbers if unavailable.
    """
    ram_total_gb: Optional[float] = None
    ram_available_gb: Optional[float] = None
    ram_used_pct: Optional[float] = None
    try:
        import psutil

        vm = psutil.virtual_memory()
        ram_total_gb = round(vm.total / (1024 ** 3), 2)
        ram_available_gb = round(vm.available / (1024 ** 3), 2)
        ram_used_pct = round(float(vm.percent), 1)
    except Exception:
        try:
            with open("/proc/meminfo", "r", encoding="utf-8") as f:
                meminfo = {}
                for line in f:
                    if ":" in line:
                        k, v = line.split(":", 1)
                        num = v.strip().split()[0]
                        if num.isdigit():
                            meminfo[k.strip()] = int(num)
            if "MemTotal" in meminfo:
                ram_total_gb = round(meminfo["MemTotal"] / (1024 ** 2), 2)
            if "MemAvailable" in meminfo:
                ram_available_gb = round(meminfo["MemAvailable"] / (1024 ** 2), 2)
            if ram_total_gb and ram_available_gb is not None:
                ram_used_pct = round(((ram_total_gb - ram_available_gb) / ram_total_gb) * 100.0, 1)
        except Exception:
            pass

    gpu_available: Optional[bool] = None
    gpu_name: Optional[str] = None
    gpu_vram_total_mb: Optional[int] = None
    gpu_vram_free_mb: Optional[int] = None
    gpu_detection_source: Optional[str] = None

    for cmd in ("nvidia-smi", "nvidia-smi.exe"):
        if not shutil.which(cmd):
            continue
        try:
            out = subprocess.run(
                [cmd, "--query-gpu=name,memory.total,memory.free", "--format=csv,noheader,nounits"],
                capture_output=True,
                text=True,
                timeout=2.5,
                check=False,
            )
            if out.returncode == 0 and out.stdout.strip():
                first_line = out.stdout.strip().splitlines()[0]
                parts = [p.strip() for p in first_line.split(",")]
                if len(parts) >= 3:
                    gpu_available = True
                    gpu_name = parts[0]
                    gpu_vram_total_mb = int(float(parts[1]))
                    gpu_vram_free_mb = int(float(parts[2]))
                    gpu_detection_source = cmd
                    break
        except Exception:
            continue

    return {
        "ram_total_gb": ram_total_gb,
        "ram_available_gb": ram_available_gb,
        "ram_used_pct": ram_used_pct,
        "gpu_available": gpu_available,
        "gpu_name": gpu_name,
        "gpu_vram_total_mb": gpu_vram_total_mb,
        "gpu_vram_free_mb": gpu_vram_free_mb,
        "gpu_detection_source": gpu_detection_source,
        "is_wsl": "WSL_DISTRO_NAME" in os.environ or os.path.exists("/proc/sys/fs/binfmt_misc/WSLInterop"),
        "wsl_windows_gateway_ip": get_wsl_windows_host_hint(),
    }


class OllamaHealthService:
    """Checks Ollama connectivity, all five role models, running models, and per-role tests."""

    def __init__(self, adapter: Optional[ModelAdapter] = None):
        self.adapter = adapter or shared_model_adapter

    def check_health(
        self,
        host: Optional[str] = None,
        timeout_seconds: Optional[float] = None,
    ) -> Dict[str, Any]:
        eff_timeout = float(timeout_seconds if timeout_seconds is not None else min(self.adapter.timeout_seconds, 5.0))
        target_adapter = (
            ModelAdapter(host=host, timeout_seconds=eff_timeout)
            if host and host.strip() and host.strip() != self.adapter.host
            else self.adapter
        )
        effective_host = target_adapter.host

        t0 = time.time()
        installed_models: List[str] = []
        running_models: List[Dict[str, Any]] = []
        connected = False
        error_msg: Optional[str] = None
        status = "Disconnected"

        try:
            client = (
                target_adapter.get_client()
                if timeout_seconds is None
                else target_adapter.get_client(timeout=eff_timeout)
            )
            tags_resp = client.list()
            raw_models = (
                tags_resp.get("models", [])
                if isinstance(tags_resp, dict)
                else getattr(tags_resp, "models", [])
            )
            for m in raw_models or []:
                m_name = m.get("model") or m.get("name") if isinstance(m, dict) else (
                    getattr(m, "model", None) or getattr(m, "name", None)
                )
                if m_name:
                    installed_models.append(str(m_name))
            connected = True

            if hasattr(client, "ps"):
                try:
                    ps_resp = client.ps()
                    raw_ps = (
                        ps_resp.get("models", [])
                        if isinstance(ps_resp, dict)
                        else getattr(ps_resp, "models", [])
                    )
                    for rm in raw_ps or []:
                        rm_name = rm.get("model") or rm.get("name") if isinstance(rm, dict) else (
                            getattr(rm, "model", None) or getattr(rm, "name", None)
                        )
                        if rm_name:
                            running_models.append({"name": str(rm_name)})
                except Exception:
                    pass
        except Exception as exc:
            err_txt = str(exc) or type(exc).__name__
            low = err_txt.lower()
            if "timed out" in low or "timeout" in low:
                status = "Error"
                error_msg = f"Timed out connecting to Ollama at {effective_host} after {eff_timeout:.0f}s."
            elif "connection" in low or "refused" in low or "connect" in low or "unreachable" in low:
                status = "Disconnected"
                error_msg = f"Cannot reach Ollama at {effective_host}."
            else:
                status = "Error"
                error_msg = err_txt

        latency_ms = int((time.time() - t0) * 1000)

        def _role_info(role_enum: ModelRole, enabled: bool = True) -> Dict[str, Any]:
            details = target_adapter.resolve_model_details(role_enum)
            spec = ROLE_SPECS[role_enum]
            configured_tag = details["configured_model"]
            resolved_tag = details["resolved_model"]
            fallback_tag = details.get("fallback_model")

            if not enabled:
                return {
                    "role": role_enum.value,
                    "label": spec.label,
                    "model": resolved_tag,
                    "configured_model": configured_tag,
                    "resolved_model": resolved_tag,
                    "fallback_model": fallback_tag,
                    "source": details["source"],
                    "enabled": False,
                    "installed": _model_matches_installed(resolved_tag, installed_models) if connected else False,
                    "compatible": None,
                    "required_capability": spec.required_capability,
                    "capabilities": [],
                    "compatibility_error": None,
                    "loaded": False,
                    "status": "Disabled",
                    "install_command": f"ollama pull {resolved_tag}",
                }
            if not connected:
                return {
                    "role": role_enum.value,
                    "label": spec.label,
                    "model": resolved_tag,
                    "configured_model": configured_tag,
                    "resolved_model": resolved_tag,
                    "fallback_model": fallback_tag,
                    "source": details["source"],
                    "enabled": True,
                    "installed": False,
                    "compatible": None,
                    "required_capability": spec.required_capability,
                    "capabilities": [],
                    "compatibility_error": None,
                    "loaded": False,
                    "status": "Unknown (Disconnected)",
                    "install_command": f"ollama pull {resolved_tag}",
                }
            is_inst = _model_matches_installed(resolved_tag, installed_models)
            is_loaded = any(_model_matches_installed(resolved_tag, [r["name"]]) for r in running_models)

            compat_info = (
                target_adapter.validate_model_capability(role_enum, resolved_tag, use_cache=False)
                if is_inst
                else {
                    "compatible": None,
                    "capabilities": [],
                    "reason": None,
                }
            )
            is_compatible = compat_info.get("compatible")
            compat_err = compat_info.get("reason")
            caps_list = compat_info.get("capabilities") or []

            fb_inst = bool(fallback_tag and _model_matches_installed(fallback_tag, installed_models))
            fb_compat = None
            if fb_inst and fallback_tag:
                fb_info = target_adapter.validate_model_capability(role_enum, fallback_tag, use_cache=False)
                fb_compat = fb_info.get("compatible")
            fb_ready = fb_inst and (fb_compat is not False)

            if is_inst and is_compatible is False:
                role_status_label = "Fallback Ready" if fb_ready else "Incompatible"
            elif is_inst:
                role_status_label = "Ready"
            elif fb_ready:
                role_status_label = "Fallback Ready"
            else:
                role_status_label = "Model not installed"

            return {
                "role": role_enum.value,
                "label": spec.label,
                "model": resolved_tag,
                "configured_model": configured_tag,
                "resolved_model": resolved_tag,
                "fallback_model": fallback_tag,
                "fallback_installed": fb_inst,
                "fallback_compatible": fb_compat,
                "source": details["source"],
                "enabled": True,
                "installed": is_inst,
                "compatible": is_compatible,
                "required_capability": spec.required_capability,
                "capabilities": caps_list,
                "compatibility_error": compat_err,
                "loaded": is_loaded,
                "status": role_status_label,
                "install_command": None if is_inst else f"ollama pull {resolved_tag}",
            }

        roles: Dict[str, Dict[str, Any]] = {
            ModelRole.MAIN_CHAT.value: _role_info(ModelRole.MAIN_CHAT, enabled=True),
            ModelRole.REASONING.value: _role_info(ModelRole.REASONING, enabled=True),
            ModelRole.FAST_CLASSIFIER.value: _role_info(ModelRole.FAST_CLASSIFIER, enabled=True),
            ModelRole.VISION.value: _role_info(ModelRole.VISION, enabled=settings.ENABLE_VISION),
            ModelRole.EMBEDDING.value: _role_info(ModelRole.EMBEDDING, enabled=settings.ENABLE_EMBEDDINGS),
        }

        missing_commands: List[str] = []
        seen_cmds = set()
        incompatible_roles: List[Dict[str, Any]] = []
        for r in roles.values():
            if r["enabled"] and not r["installed"] and r.get("install_command"):
                cmd = r["install_command"]
                if cmd not in seen_cmds:
                    seen_cmds.add(cmd)
                    missing_commands.append(cmd)
            if r["enabled"] and r["installed"] and r.get("compatible") is False:
                incompatible_roles.append({
                    "role": r["role"],
                    "label": r["label"],
                    "model": r["resolved_model"],
                    "required_capability": r["required_capability"],
                    "capabilities": r.get("capabilities") or [],
                    "error": r.get("compatibility_error"),
                })

        queue_snap = self.adapter.get_queue_status()
        if connected:
            enabled_roles = [r for r in roles.values() if r["enabled"]]
            all_installed = all(r["installed"] for r in enabled_roles)
            any_incompatible = any(r["installed"] and r.get("compatible") is False for r in enabled_roles)
            if any_incompatible:
                status = "Incompatible Model"
            elif queue_snap.get("busy") and queue_snap.get("active_model"):
                status = "Ready"
            elif all_installed:
                status = "Ready"
            else:
                status = "Model not installed"

        return {
            "status": status,
            "connected": connected,
            "host": effective_host,
            "latency_ms": latency_ms,
            "error": error_msg,
            "installed_models": installed_models,
            "running_models": [r["name"] for r in running_models],
            "roles": roles,
            "missing_install_commands": missing_commands,
            "incompatible_roles": incompatible_roles,
            "queue": queue_snap,
            "wsl_windows_gateway_ip": get_wsl_windows_host_hint(),
        }

    def test_role_model(
        self,
        role: str,
        model: Optional[str] = None,
        host: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Verify connectivity and run a lightweight smoke check for a specific role & model
        through the central ModelAdapter.
        """
        canon_role = normalize_role(role)
        target_adapter = (
            ModelAdapter(host=host, timeout_seconds=min(self.adapter.timeout_seconds, 45.0))
            if host and host.strip() and host.strip() != self.adapter.host
            else self.adapter
        )
        details = target_adapter.resolve_model_details(role=canon_role, model=model)
        target_model = details["resolved_model"]

        installed = target_adapter.list_installed_models(use_cache=False)
        if installed is None:
            return {
                "ok": False,
                "role": canon_role.value,
                "configured_model": details["configured_model"],
                "resolved_model": target_model,
                "error": f"Cannot reach Ollama at {target_adapter.host}.",
                "error_type": "ollama_unavailable",
                "elapsed_ms": 0,
            }

        if not model_matches_installed(target_model, installed):
            return {
                "ok": False,
                "role": canon_role.value,
                "configured_model": details["configured_model"],
                "resolved_model": target_model,
                "error": f"Model '{target_model}' is not installed in Ollama. Run: ollama pull {target_model}",
                "error_type": "model_not_installed",
                "install_command": f"ollama pull {target_model}",
                "elapsed_ms": 0,
            }

        cap_check = target_adapter.validate_model_capability(canon_role, target_model, use_cache=False)
        if cap_check.get("compatible") is False:
            return {
                "ok": False,
                "role": canon_role.value,
                "configured_model": details["configured_model"],
                "resolved_model": target_model,
                "error": cap_check.get("reason"),
                "error_type": "model_incompatible",
                "required_capability": cap_check.get("required_capability"),
                "capabilities": cap_check.get("capabilities") or [],
                "elapsed_ms": 0,
            }

        if canon_role == ModelRole.EMBEDDING:
            res = target_adapter.embed(
                ["health check test"],
                model=target_model,
                role=canon_role,
                agent_name="settings_test",
                task_type="role_test",
            )
            return {
                "ok": bool(res.get("ok")),
                "role": canon_role.value,
                "configured_model": details["configured_model"],
                "resolved_model": res.get("model") or target_model,
                "elapsed_ms": res.get("elapsed_ms", 0),
                "error": res.get("error"),
                "error_type": res.get("error_type"),
                "dimensions": len(res["embeddings"][0]) if res.get("embeddings") else 0,
            }

        res = target_adapter.chat_completion(
            messages=[{"role": "user", "content": "Reply with OK"}],
            model=target_model,
            role=canon_role,
            temperature=0.0,
            think=False if canon_role != ModelRole.REASONING else None,
            agent_name="settings_test",
            task_type="role_test",
        )
        return {
            "ok": bool(res.get("ok")),
            "role": canon_role.value,
            "configured_model": details["configured_model"],
            "resolved_model": res.get("model") or target_model,
            "elapsed_ms": res.get("elapsed_ms", 0),
            "error": res.get("error"),
            "error_type": res.get("error_type"),
            "sample_output": (res.get("content") or "")[:80] if res.get("ok") else None,
        }
