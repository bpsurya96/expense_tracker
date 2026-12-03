"""
Central Role-Based AI Model Registry
Defines the five canonical logical model roles, their defaults, environment/DB keys,
precedence resolution, and strict cross-role fallback safety rules.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, List, Optional, Set, Tuple, Union

from config import (
    DEFAULT_OLLAMA_CHAT_MODEL,
    DEFAULT_OLLAMA_REASONING_MODEL,
    DEFAULT_OLLAMA_FAST_MODEL,
    DEFAULT_OLLAMA_VISION_MODEL,
    DEFAULT_OLLAMA_EMBED_MODEL,
)
from backend.core.config import settings


class InvalidModelRoleError(ValueError):
    """Raised when an unknown or invalid logical AI model role is requested."""


class ModelRole(str, Enum):
    MAIN_CHAT = "main_chat"
    REASONING = "reasoning"
    FAST_CLASSIFIER = "fast_classifier"
    VISION = "vision"
    EMBEDDING = "embedding"


@dataclass(frozen=True)
class RoleSpec:
    role: ModelRole
    label: str
    default_model: str
    env_var: str
    db_key: str
    settings_attr: str
    explicit_attr: str
    fallback_settings_attr: Optional[str]
    fallback_db_key: Optional[str]
    required_capability: str
    allow_legacy_fallback: bool
    description: str


ROLE_SPECS: Dict[ModelRole, RoleSpec] = {
    ModelRole.MAIN_CHAT: RoleSpec(
        role=ModelRole.MAIN_CHAT,
        label="Main Chat",
        default_model=DEFAULT_OLLAMA_CHAT_MODEL,
        env_var="OLLAMA_CHAT_MODEL",
        db_key="ollama_chat_model",
        settings_attr="OLLAMA_CHAT_MODEL",
        explicit_attr="_CHAT_MODEL_EXPLICIT",
        fallback_settings_attr="OLLAMA_CHAT_FALLBACK_MODEL",
        fallback_db_key="ollama_chat_fallback_model",
        required_capability="completion",
        allow_legacy_fallback=True,
        description="General conversation, spending summaries, explanations, and simple SQL queries",
    ),
    ModelRole.REASONING: RoleSpec(
        role=ModelRole.REASONING,
        label="Reasoning",
        default_model=DEFAULT_OLLAMA_REASONING_MODEL,
        env_var="OLLAMA_REASONING_MODEL",
        db_key="ollama_reasoning_model",
        settings_attr="OLLAMA_REASONING_MODEL",
        explicit_attr="_REASONING_MODEL_EXPLICIT",
        fallback_settings_attr="OLLAMA_REASONING_FALLBACK_MODEL",
        fallback_db_key="ollama_reasoning_fallback_model",
        required_capability="completion",
        allow_legacy_fallback=False,  # Never silently route reasoning to legacy classifier
        description="Multi-step financial analysis, month comparisons, anomaly detection, and complex SQL",
    ),
    ModelRole.FAST_CLASSIFIER: RoleSpec(
        role=ModelRole.FAST_CLASSIFIER,
        label="Fast Classifier",
        default_model=DEFAULT_OLLAMA_FAST_MODEL,
        env_var="OLLAMA_FAST_MODEL",
        db_key="ollama_fast_model",
        settings_attr="OLLAMA_FAST_MODEL",
        explicit_attr="_FAST_MODEL_EXPLICIT",
        fallback_settings_attr="OLLAMA_FAST_FALLBACK_MODEL",
        fallback_db_key="ollama_fast_fallback_model",
        required_capability="completion",
        allow_legacy_fallback=True,
        description="SMS transaction categorisation, merchant classification, and lightweight extraction",
    ),
    ModelRole.VISION: RoleSpec(
        role=ModelRole.VISION,
        label="Vision",
        default_model=DEFAULT_OLLAMA_VISION_MODEL,
        env_var="OLLAMA_VISION_MODEL",
        db_key="ollama_vision_model",
        settings_attr="OLLAMA_VISION_MODEL",
        explicit_attr="_VISION_MODEL_EXPLICIT",
        fallback_settings_attr="OLLAMA_VISION_FALLBACK_MODEL",
        fallback_db_key="ollama_vision_fallback_model",
        required_capability="vision",
        allow_legacy_fallback=False,  # Never silently route vision to a text-only legacy model
        description="Receipt images, item extraction, taxes, discounts, and visual verification",
    ),
    ModelRole.EMBEDDING: RoleSpec(
        role=ModelRole.EMBEDDING,
        label="Embedding",
        default_model=DEFAULT_OLLAMA_EMBED_MODEL,
        env_var="OLLAMA_EMBED_MODEL",
        db_key="ollama_embed_model",
        settings_attr="OLLAMA_EMBED_MODEL",
        explicit_attr="_EMBED_MODEL_EXPLICIT",
        fallback_settings_attr=None,
        fallback_db_key=None,
        required_capability="embedding",
        allow_legacy_fallback=False,  # Never route embeddings to a chat model
        description="Semantic retrieval, product matching, and vector embeddings",
    ),
}

_ROLE_ALIASES: Dict[str, ModelRole] = {
    "main_chat": ModelRole.MAIN_CHAT,
    "chat": ModelRole.MAIN_CHAT,
    "dialogue": ModelRole.MAIN_CHAT,
    "auditor": ModelRole.MAIN_CHAT,
    "default": ModelRole.MAIN_CHAT,
    "reasoning": ModelRole.REASONING,
    "complex_reasoning": ModelRole.REASONING,
    "analyst": ModelRole.REASONING,
    "sql_reasoning": ModelRole.REASONING,
    "fast_classifier": ModelRole.FAST_CLASSIFIER,
    "fast": ModelRole.FAST_CLASSIFIER,
    "classifier": ModelRole.FAST_CLASSIFIER,
    "categorisation": ModelRole.FAST_CLASSIFIER,
    "extraction": ModelRole.FAST_CLASSIFIER,
    "vision": ModelRole.VISION,
    "receipt_vision": ModelRole.VISION,
    "ocr_vision": ModelRole.VISION,
    "embedding": ModelRole.EMBEDDING,
    "embed": ModelRole.EMBEDDING,
    "embeddings": ModelRole.EMBEDDING,
}


def normalize_role(role: Optional[Union[str, ModelRole]]) -> ModelRole:
    """
    Map canonical or documented legacy role strings to a `ModelRole` enum value.
    Never silently redirects unknown or misspelled roles to another role.
    """
    if isinstance(role, ModelRole):
        return role
    if not isinstance(role, str) or not role.strip():
        valid = ", ".join(r.value for r in ModelRole)
        raise InvalidModelRoleError(f"Invalid model role {role!r}. Valid roles are: {valid}.")
    key = role.strip().lower()
    if key not in _ROLE_ALIASES:
        valid = ", ".join(r.value for r in ModelRole)
        raise InvalidModelRoleError(f"Unknown model role '{role}'. Valid roles are: {valid}.")
    return _ROLE_ALIASES[key]


_EMBEDDING_ONLY_FAMILIES: Set[str] = {
    "bert",
    "nomic-bert",
    "bge",
    "snowflake-arctic-embed",
    "e5",
    "gte",
    "jina-bert-v2",
}
_VISION_FAMILIES: Set[str] = {
    "clip",
    "mllama",
    "qwen2vl",
    "qwen25vl",
    "qwen2_vl",
    "qwen2_5_vl",
    "llava",
    "minicpmv",
    "internvl",
    "pixtral",
}


def extract_model_capabilities(metadata: Optional[Dict[str, Any]]) -> Tuple[Optional[Set[str]], str]:
    """
    Extract normalized Ollama model capabilities strictly from Ollama metadata
    (`/api/show` `capabilities`, `details.families`, and `modelinfo`) without
    guessing from model names.

    Returns `(capabilities_set_or_None, source_label)`:
    - `capabilities_set` is None when no real capability metadata was provided.
    """
    if not isinstance(metadata, dict) or not metadata:
        return None, "unknown"

    raw_caps = metadata.get("capabilities")
    if isinstance(raw_caps, (list, tuple, set)):
        caps = {str(c).strip().lower() for c in raw_caps if isinstance(c, str) and c.strip()}
        if caps:
            return caps, "ollama_capabilities"

    details = metadata.get("details")
    modelinfo = metadata.get("modelinfo") if isinstance(metadata.get("modelinfo"), dict) else metadata.get("model_info")

    fams: Set[str] = set()
    if isinstance(details, dict):
        fam = details.get("family")
        if isinstance(fam, str) and fam.strip():
            fams.add(fam.strip().lower())
        raw_fams = details.get("families")
        if isinstance(raw_fams, (list, tuple, set)):
            for f in raw_fams:
                if isinstance(f, str) and f.strip():
                    fams.add(f.strip().lower())

    has_vision_info = False
    if isinstance(modelinfo, dict) and modelinfo:
        for k in modelinfo.keys():
            if isinstance(k, str):
                kl = k.lower()
                if kl.startswith("vision.") or ".vision." in kl or "mmproj" in kl:
                    has_vision_info = True
                    break

    if fams or has_vision_info:
        inferred: Set[str] = set()
        if fams and fams.issubset(_EMBEDDING_ONLY_FAMILIES):
            inferred.add("embedding")
        else:
            inferred.add("completion")
            if has_vision_info or any(
                f in _VISION_FAMILIES or f.endswith("vl") for f in fams
            ):
                inferred.add("vision")
        return inferred, "ollama_metadata"

    return None, "unknown"


def check_role_model_compatibility(
    role: Union[str, ModelRole],
    metadata: Optional[Dict[str, Any]],
    model_name: str = "",
) -> Dict[str, Any]:
    """
    Validate whether a model's Ollama capability metadata satisfies the requirements for `role`:
    - main_chat / reasoning / fast_classifier: `completion`
    - vision: `vision` + `completion`
    - embedding: `embedding`
    """
    canon_role = normalize_role(role)
    spec = ROLE_SPECS[canon_role]
    caps, source = extract_model_capabilities(metadata)

    if caps is None:
        return {
            "compatible": None,
            "verified": False,
            "role": canon_role.value,
            "required_capability": spec.required_capability,
            "capabilities": [],
            "capability_source": source,
            "reason": None,
        }

    sorted_caps = sorted(caps)
    label = f"'{model_name}'" if model_name else "Selected model"

    if canon_role in (ModelRole.MAIN_CHAT, ModelRole.REASONING, ModelRole.FAST_CLASSIFIER):
        ok = "completion" in caps
        reason = (
            None
            if ok
            else f"{label} reports capabilities {sorted_caps} and does not support text completion required for role '{canon_role.value}'."
        )
    elif canon_role == ModelRole.VISION:
        ok = ("vision" in caps) and ("completion" in caps)
        if not ok:
            if "vision" not in caps:
                reason = f"{label} reports capabilities {sorted_caps} and lacks 'vision' capability required for role 'vision'."
            else:
                reason = f"{label} reports capabilities {sorted_caps} and lacks compatible 'completion' capability required for role 'vision'."
        else:
            reason = None
    elif canon_role == ModelRole.EMBEDDING:
        ok = "embedding" in caps
        reason = (
            None
            if ok
            else f"{label} reports capabilities {sorted_caps} and lacks 'embedding' capability required for role 'embedding'."
        )
    else:
        ok = False
        reason = f"Unsupported role '{canon_role.value}'."

    return {
        "compatible": ok,
        "verified": True,
        "role": canon_role.value,
        "required_capability": spec.required_capability,
        "capabilities": sorted_caps,
        "capability_source": source,
        "reason": reason,
    }


def normalize_model_tag(name: str) -> str:
    clean = (name or "").strip().lower()
    if clean and ":" not in clean:
        return f"{clean}:latest"
    return clean


def model_matches_installed(target: str, installed_names: List[str]) -> bool:
    if not target:
        return False
    t_low = target.strip().lower()
    t_norm = normalize_model_tag(t_low)
    for inst in installed_names:
        i_low = (inst or "").strip().lower()
        if i_low == t_low or normalize_model_tag(i_low) == t_norm:
            return True
    return False


class ModelRegistry:
    """
    Resolves models for all five logical roles from explicit overrides,
    persisted database settings, environment variables, and documented defaults.
    """

    def __init__(
        self,
        explicit_models: Optional[Dict[ModelRole, Optional[str]]] = None,
        explicit_default_model: Optional[str] = None,
        explicit_fallbacks: Optional[Dict[ModelRole, Optional[str]]] = None,
    ) -> None:
        self._explicit_models: Dict[ModelRole, Optional[str]] = explicit_models or {}
        self._explicit_default_model = (explicit_default_model or "").strip() or None
        self._explicit_fallbacks: Dict[ModelRole, Optional[str]] = explicit_fallbacks or {}

    def resolve(
        self,
        role: str | ModelRole = ModelRole.MAIN_CHAT,
        model_override: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Resolve model name + provenance + configured fallback for a role.

        Precedence:
        1. Explicit per-call `model_override`
        2. Explicit ModelAdapter constructor override for the role
        3. Runtime `settings.<ROLE_ATTR>` (already synced from DB > env > role default)
        4. Legacy `OLLAMA_MODEL` (only if `settings.<ROLE_ATTR>` is empty AND role allows legacy fallback)
        5. Role built-in default
        """
        canon_role = normalize_role(role)
        spec = ROLE_SPECS[canon_role]
        role_sources = getattr(settings, "_ROLE_SOURCES", {}) or {}

        if model_override and model_override.strip():
            chosen = model_override.strip()
            return {
                "role": canon_role,
                "configured_model": chosen,
                "resolved_model": chosen,
                "fallback_model": self.get_explicit_fallback(canon_role, chosen),
                "source": "call_override",
                "spec": spec,
            }

        ctor_val = (self._explicit_models.get(canon_role) or "").strip()
        if ctor_val:
            return {
                "role": canon_role,
                "configured_model": ctor_val,
                "resolved_model": ctor_val,
                "fallback_model": self.get_explicit_fallback(canon_role, ctor_val),
                "source": "adapter_override",
                "spec": spec,
            }

        settings_val = (getattr(settings, spec.settings_attr, "") or "").strip()
        legacy_default = (self._explicit_default_model or getattr(settings, "OLLAMA_MODEL", "") or "").strip()

        if settings_val:
            source = role_sources.get(canon_role.value)
            if not source:
                source = "env" if getattr(settings, spec.explicit_attr, False) else "default"
            resolved = settings_val
        elif spec.allow_legacy_fallback and legacy_default:
            resolved = legacy_default
            source = "legacy_fallback"
        else:
            resolved = spec.default_model
            source = "default"

        return {
            "role": canon_role,
            "configured_model": resolved,
            "resolved_model": resolved,
            "fallback_model": self.get_explicit_fallback(canon_role, resolved),
            "source": source,
            "spec": spec,
        }

    def get_explicit_fallback(self, role: ModelRole, primary_model: str) -> Optional[str]:
        """
        Return an explicitly configured fallback model for `role` ONLY if it obeys
        strict safety rules (never classifier for reasoning; never chat for embedding).
        """
        spec = ROLE_SPECS[role]
        fb = (self._explicit_fallbacks.get(role) or "").strip()
        if not fb and spec.fallback_settings_attr:
            fb = (getattr(settings, spec.fallback_settings_attr, "") or "").strip()
        if not fb:
            return None
        if normalize_model_tag(fb) == normalize_model_tag(primary_model):
            return None

        # Safety guards against unsafe cross-role fallbacks
        if role == ModelRole.EMBEDDING:
            return None
        if role == ModelRole.REASONING:
            fast_model = (getattr(settings, "OLLAMA_FAST_MODEL", "") or DEFAULT_OLLAMA_FAST_MODEL).strip()
            if normalize_model_tag(fb) == normalize_model_tag(fast_model):
                return None
        return fb

    def validate_fallback_candidate(
        self,
        role: ModelRole,
        candidate_model: str,
        fast_model_override: Optional[str] = None,
    ) -> Tuple[bool, Optional[str]]:
        """Validate whether an explicit fallback model is permitted for `role`."""
        cand = (candidate_model or "").strip()
        if not cand:
            return False, "Fallback model cannot be empty."
        if role == ModelRole.EMBEDDING:
            return False, "Embedding requests cannot fall back to a non-embedding model."
        if role == ModelRole.REASONING:
            fast_model = (
                (fast_model_override or "").strip()
                or getattr(settings, "OLLAMA_FAST_MODEL", "")
                or DEFAULT_OLLAMA_FAST_MODEL
            ).strip()
            if normalize_model_tag(cand) == normalize_model_tag(fast_model):
                return False, "Reasoning requests cannot fall back to the fast classifier model."
        return True, None

    def get_all_role_summaries(self) -> Dict[str, Dict[str, Any]]:
        out: Dict[str, Dict[str, Any]] = {}
        for role in ModelRole:
            info = self.resolve(role)
            spec: RoleSpec = info["spec"]
            out[role.value] = {
                "role": role.value,
                "label": spec.label,
                "configured_model": info["configured_model"],
                "resolved_model": info["resolved_model"],
                "fallback_model": info["fallback_model"],
                "default_model": spec.default_model,
                "source": info["source"],
                "env_var": spec.env_var,
                "db_key": spec.db_key,
                "required_capability": spec.required_capability,
                "description": spec.description,
            }
        return out


_COMPLEX_REASONING_MARKERS = (
    "compare",
    "comparison",
    "versus",
    " vs ",
    "month over month",
    "month-over-month",
    "across months",
    "across six months",
    "across 6 months",
    "multiple months",
    "last 3 months",
    "last 6 months",
    "last six months",
    "past 6 months",
    "past six months",
    "six months",
    "6 months",
    "three months",
    "3 months",
    "12 months",
    "current and previous month",
    "average monthly",
    "unusual",
    "anomaly",
    "anomalies",
    "spike",
    "spikes",
    "outlier",
    "inconsistenc",
    "mismatch",
    "discrepanc",
    "reconcil",
    "why did",
    "why am i",
    "pattern",
    "trend",
    "correlation",
    "recommend",
    "audit",
    "investigat",
)


def classify_query_model_role(question: str) -> str:
    """
    Route SQL generation & analytical interpretation to `reasoning` (deepseek-r1:8b)
    only when multi-step, comparative, anomaly, or cross-table reasoning is genuinely needed;
    otherwise use `main_chat` (qwen2.5:7b).
    """
    q_low = f" {(question or '').strip().lower()} "
    if any(marker in q_low for marker in _COMPLEX_REASONING_MARKERS):
        return "reasoning"
    if len(q_low.split()) >= 16 and any(w in q_low for w in ("and", "between", "average", "growth", "change", "difference")):
        return "reasoning"
    return "main_chat"
