"""
Central Ollama Connectivity & Health Service + Honest System Resource Inspection
Checks Ollama API connectivity, chat/vision/embed model availability, loading status,
and provides clear installation instructions without ever auto-pulling models.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from typing import Any, Dict, List, Optional

from backend.core.config import settings
from backend.ai.model_adapter import ModelAdapter, shared_model_adapter


def _normalize_model_tag(name: str) -> str:
    clean = (name or "").strip().lower()
    if ":" not in clean and clean:
        return f"{clean}:latest"
    return clean


def _model_matches_installed(target: str, installed_names: List[str]) -> bool:
    if not target:
        return False
    t_low = target.strip().lower()
    t_norm = _normalize_model_tag(t_low)
    for inst in installed_names:
        i_low = (inst or "").strip().lower()
        if i_low == t_low or _normalize_model_tag(i_low) == t_norm:
            return True
    return False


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
        # Fallback to /proc/meminfo on Linux/WSL2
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
    """Checks Ollama connectivity, installed role models, running models, and errors."""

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
        chat_model = target_adapter.resolve_model("chat")
        vision_model = target_adapter.resolve_model("vision")
        embed_model = target_adapter.resolve_model("embed")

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
                m_name = m.get("model") or m.get("name") if isinstance(m, dict) else (getattr(m, "model", None) or getattr(m, "name", None))
                if m_name:
                    installed_models.append(str(m_name))
            connected = True

            # Check currently loaded models (/api/ps) if client supports it
            if hasattr(client, "ps"):
                try:
                    ps_resp = client.ps()
                    raw_ps = (
                        ps_resp.get("models", [])
                        if isinstance(ps_resp, dict)
                        else getattr(ps_resp, "models", [])
                    )
                    for rm in raw_ps or []:
                        rm_name = rm.get("model") or rm.get("name") if isinstance(rm, dict) else (getattr(rm, "model", None) or getattr(rm, "name", None))
                        if rm_name:
                            running_models.append({"name": str(rm_name)})
                except Exception:
                    pass
        except Exception as exc:
            err_txt = str(exc) or type(exc).__name__
            low = err_txt.lower()
            if "timed out" in low or "timeout" in low:
                status = "Error"
                error_msg = f"Timed out connecting to Ollama at {effective_host} after {timeout_seconds:.0f}s."
            elif "connection" in low or "refused" in low or "connect" in low or "unreachable" in low:
                status = "Disconnected"
                error_msg = f"Cannot reach Ollama at {effective_host}."
            else:
                status = "Error"
                error_msg = err_txt

        latency_ms = int((time.time() - t0) * 1000)

        def _role_info(role_name: str, model_tag: str, enabled: bool = True) -> Dict[str, Any]:
            if not enabled:
                return {
                    "role": role_name,
                    "model": model_tag,
                    "enabled": False,
                    "installed": _model_matches_installed(model_tag, installed_models) if connected else False,
                    "status": "Disabled",
                    "install_command": f"ollama pull {model_tag}",
                }
            if not connected:
                return {
                    "role": role_name,
                    "model": model_tag,
                    "enabled": True,
                    "installed": False,
                    "status": "Unknown (Disconnected)",
                    "install_command": f"ollama pull {model_tag}",
                }
            is_inst = _model_matches_installed(model_tag, installed_models)
            is_loaded = any(_model_matches_installed(model_tag, [r["name"]]) for r in running_models)
            return {
                "role": role_name,
                "model": model_tag,
                "enabled": True,
                "installed": is_inst,
                "loaded": is_loaded,
                "status": "Ready" if is_inst else "Model not installed",
                "install_command": None if is_inst else f"ollama pull {model_tag}",
            }

        roles = {
            "chat": _role_info("chat", chat_model, enabled=True),
            "vision": _role_info("vision", vision_model, enabled=settings.ENABLE_VISION),
            "embed": _role_info("embed", embed_model, enabled=settings.ENABLE_EMBEDDINGS),
        }

        missing_commands: List[str] = []
        seen_cmds = set()
        for r in roles.values():
            if r["enabled"] and not r["installed"] and r.get("install_command"):
                cmd = r["install_command"]
                if cmd not in seen_cmds:
                    seen_cmds.add(cmd)
                    missing_commands.append(cmd)

        queue_snap = self.adapter.get_queue_status()
        if connected:
            if queue_snap.get("busy") and queue_snap.get("active_model"):
                status = "Ready"
            elif roles["chat"]["installed"] and (not settings.ENABLE_VISION or roles["vision"]["installed"]) and (not settings.ENABLE_EMBEDDINGS or roles["embed"]["installed"]):
                status = "Ready"
            elif not roles["chat"]["installed"] or (settings.ENABLE_VISION and not roles["vision"]["installed"]) or (settings.ENABLE_EMBEDDINGS and not roles["embed"]["installed"]):
                status = "Model not installed"
            else:
                status = "Connected"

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
            "queue": queue_snap,
            "wsl_windows_gateway_ip": get_wsl_windows_host_hint(),
        }
