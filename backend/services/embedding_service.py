"""
Embedding Service
Computes, caches, and compares product/text embeddings via Ollama's dedicated
embedding API (`qwen3-embedding:0.6b` through ModelAdapter.embed).
Used strictly as a supporting matching mechanism, never as an unconditional merge decision.
"""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple
from sqlalchemy.orm import Session

from backend.core.config import settings
from backend.ai.model_adapter import ModelAdapter, shared_model_adapter
from backend.models.models import Product


def cosine_similarity(vec_a: Sequence[float], vec_b: Sequence[float]) -> float:
    """Compute cosine similarity between two equal-length float vectors."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = 0.0
    norm_a = 0.0
    norm_b = 0.0
    for a, b in zip(vec_a, vec_b):
        fa = float(a)
        fb = float(b)
        dot += fa * fb
        norm_a += fa * fa
        norm_b += fb * fb
    if norm_a <= 0.0 or norm_b <= 0.0:
        return 0.0
    return max(-1.0, min(1.0, dot / (math.sqrt(norm_a) * math.sqrt(norm_b))))


def build_product_embedding_text(
    canonical_name: str,
    brand: str = "",
    variant: str = "",
    pack_size: str = "",
    micro_category: str = "",
) -> str:
    parts = [p.strip() for p in (brand, canonical_name, variant, pack_size, micro_category) if p and p.strip()]
    return " | ".join(parts)


class EmbeddingService:
    """Lazy, memory-aware embedding client built on ModelAdapter.embed."""

    def __init__(self, adapter: Optional[ModelAdapter] = None):
        self.adapter = adapter or shared_model_adapter

    def is_enabled(self) -> bool:
        return bool(settings.ENABLE_EMBEDDINGS)

    def embed_texts(self, texts: List[str]) -> Dict[str, Any]:
        if not self.is_enabled():
            return {"ok": False, "embeddings": [], "error": "Embeddings are disabled."}
        clean = [t.strip() for t in texts if t and t.strip()]
        if not clean:
            return {"ok": True, "embeddings": [], "model": self.adapter.resolve_model("embed")}
        return self.adapter.embed(
            clean,
            role="embedding",
            agent_name="embedding_service",
            task_type="product_embedding",
        )

    def get_or_compute_product_embedding(
        self,
        db: Session,
        product: Product,
        commit: bool = False,
    ) -> Optional[List[float]]:
        """Return cached embedding if model matches, otherwise compute and persist lazily."""
        target_model = self.adapter.resolve_model("embed")
        if product.embedding_json and product.embedding_model == target_model:
            try:
                parsed = json.loads(product.embedding_json)
                if isinstance(parsed, list) and parsed:
                    return [float(x) for x in parsed]
            except Exception:
                pass

        if not self.is_enabled():
            return None

        text = build_product_embedding_text(
            canonical_name=product.canonical_name,
            brand=product.brand or "",
            variant=product.variant or "",
            pack_size=getattr(product, "pack_size", "") or "",
            micro_category=product.micro_category or "",
        )
        res = self.embed_texts([text])
        if not res.get("ok") or not res.get("embeddings"):
            return None

        vec = res["embeddings"][0]
        product.embedding_json = json.dumps(vec)
        product.embedding_model = res.get("model") or target_model
        product.embedding_updated_at = datetime.now(timezone.utc).isoformat()
        if commit:
            db.commit()
        return vec

    def find_similar_products(
        self,
        db: Session,
        query_text: str,
        products: Optional[List[Product]] = None,
        min_similarity: float = 0.72,
        top_k: int = 3,
    ) -> List[Tuple[Product, float]]:
        """
        Rank candidate products by embedding similarity.
        Loads embedding model ONLY when called (lazy on-demand).
        """
        if not self.is_enabled() or not query_text.strip():
            return []

        candidates = products if products is not None else db.query(Product).all()
        if not candidates:
            return []

        q_res = self.embed_texts([query_text])
        if not q_res.get("ok") or not q_res.get("embeddings"):
            return []
        q_vec = q_res["embeddings"][0]

        scored: List[Tuple[Product, float]] = []
        for prod in candidates:
            p_vec = self.get_or_compute_product_embedding(db, prod, commit=False)
            if not p_vec:
                continue
            sim = cosine_similarity(q_vec, p_vec)
            if sim >= min_similarity:
                scored.append((prod, round(sim, 4)))

        scored.sort(key=lambda pair: -pair[1])
        return scored[:top_k]
