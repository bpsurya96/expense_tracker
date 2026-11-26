"""
Unit Tests for Phase 2: Product-Level Intelligence & Embedding Matching
Covers:
- Exact description matching
- Alias matching (avoiding repeated AI calls)
- Brand and variant matching (Amul Taaza Toned Milk vs Gold Full Cream)
- Similar product names with DIFFERENT sizes (500ml vs 1L must NOT unconditionally merge)
- Embedding-based similarity via qwen3-embedding:0.6b (mocked client.embed)
- Ambiguous matching requiring user review
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.core.database import Base
from backend.ai.model_adapter import ModelAdapter
from backend.services.embedding_service import EmbeddingService
from backend.services.product_normalizer import normalize_product_item, sizes_compatible, variants_compatible
from backend.services.product_service import ProductService
from database.connection import init_db


def _make_isolated_session(db_path: str):
    from sqlalchemy import create_engine, event
    from sqlalchemy.orm import sessionmaker

    init_db(db_path)
    engine = create_engine(
        f"sqlite:///{Path(db_path).resolve().as_posix()}",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_con, _):
        cur = dbapi_con.cursor()
        cur.execute("PRAGMA foreign_keys = ON;")
        cur.close()

    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine, expire_on_commit=False)
    return engine, Session


class TestProductMatchingAndEmbeddings(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test_prod_match.db")
        self.engine, self.Session = _make_isolated_session(self.db_path)

    def tearDown(self):
        self.engine.dispose()
        self.temp_dir.cleanup()

    def test_01_amul_taaza_normalization_and_size_variant_guards(self):
        norm = normalize_product_item("AMUL TAAZA TONED MILK 1L", "Dairy", line_price=60.0)
        self.assertEqual(norm["original_description"], "AMUL TAAZA TONED MILK 1L")
        self.assertEqual(norm["brand"], "Amul")
        self.assertEqual(norm["variant"], "Toned")
        self.assertEqual(norm["normalized_name"], "Toned Milk")
        self.assertEqual(norm["pack_size"], "1 L")
        self.assertEqual(norm["micro_category"], "Dairy")

        # 500ml vs 1L are incompatible sizes; 1000ml vs 1L are compatible
        self.assertFalse(sizes_compatible("500 ml", "1 L"))
        self.assertTrue(sizes_compatible("1000 ml", "1 L"))
        self.assertFalse(variants_compatible("Toned", "Full Cream"))

    def test_02_exact_alias_and_brand_variant_matching_skip_ai(self):
        db = self.Session()
        svc = ProductService(db)
        svc.create_product("Toned Milk", "Dairy", variant="Toned", brand="Amul", default_unit="L")
        prod = svc.list_products()[0]
        # Update pack_size on created product
        from backend.models.models import Product, ProductAlias
        p_row = db.query(Product).filter(Product.product_id == prod["product_id"]).first()
        p_row.pack_size = "1 L"
        db.add(ProductAlias(
            alias_text="AMUL TAAZA TONED MILK 1L",
            normalized_alias="amul taaza toned milk 1l",
            product_id=p_row.product_id,
            brand="Amul",
            variant="Toned",
            micro_category="Dairy",
            source="user_correction",
            confidence=1.0,
            usage_count=1,
            created_at="2026-11-01T00:00:00Z",
            updated_at="2026-11-01T00:00:00Z",
        ))
        db.commit()

        ai_fallback = MagicMock()
        # Tier 1/2: Exact alias match — AI fallback must NEVER be called
        m1 = svc.match_product_candidate(
            {"name": "AMUL TAAZA TONED MILK 1L", "qty": 1, "unit": "L", "price": 60.0},
            use_embeddings=False,
            ai_fallback_fn=ai_fallback,
        )
        self.assertEqual(m1["match_tier"], "exact_description")
        self.assertEqual(m1["matched_product"].product_id, p_row.product_id)
        self.assertFalse(m1["needs_user_review"])
        ai_fallback.assert_not_called()

        # Different size (500 ml) on same brand+variant -> blocked auto-merge, flagged for review
        m_diff_size = svc.match_product_candidate(
            {"name": "Amul Taaza Toned Milk 500ml", "qty": 1, "unit": "pcs", "price": 30.0},
            use_embeddings=False,
        )
        self.assertIsNone(m_diff_size["matched_product"])
        self.assertTrue(m_diff_size["needs_user_review"])
        self.assertGreaterEqual(len(m_diff_size["matching_candidates"]), 1)
        db.close()

    def test_03_embedding_similarity_supporting_candidate_and_ambiguous_review(self):
        db = self.Session()
        from backend.models.models import Product
        p1 = Product(
            product_id="prod_amul_1l",
            canonical_name="Toned Milk",
            variant="Toned",
            brand="Amul",
            micro_category="Dairy",
            default_unit="L",
            pack_size="1 L",
            embedding_json="[1.0, 0.0, 0.0]",
            embedding_model="qwen3-embedding:0.6b",
            created_at="2026-11-01T00:00:00Z",
            updated_at="2026-11-01T00:00:00Z",
        )
        p2 = Product(
            product_id="prod_mother_1l",
            canonical_name="Full Cream Milk",
            variant="Full Cream",
            brand="Mother Dairy",
            micro_category="Dairy",
            default_unit="L",
            pack_size="1 L",
            embedding_json="[0.95, 0.31, 0.0]",
            embedding_model="qwen3-embedding:0.6b",
            created_at="2026-11-01T00:00:00Z",
            updated_at="2026-11-01T00:00:00Z",
        )
        db.add_all([p1, p2])
        db.commit()

        mock_client = MagicMock()
        # Query embedding closely matches both milk products
        mock_client.embed.return_value = {"embeddings": [[0.98, 0.15, 0.0]]}
        adapter = ModelAdapter(embed_model="qwen3-embedding:0.6b")
        adapter._cached_client = mock_client
        adapter._cached_client_key = (adapter.host, adapter.timeout_seconds)

        emb_svc = EmbeddingService(adapter=adapter)
        svc = ProductService(db, embedding_service=emb_svc)

        # Item with unknown/ambiguous description -> embedding surfaces candidates for user review, does NOT blindly merge
        res = svc.match_product_candidate(
            {"name": "Fresh Pouch Dairy Beverage 1L", "category": "Dairy", "qty": 1, "unit": "L", "price": 62.0},
            use_embeddings=True,
        )
        self.assertTrue(res["needs_user_review"])
        self.assertIsNone(res["matched_product"])
        self.assertGreaterEqual(len(res["matching_candidates"]), 1)
        mock_client.embed.assert_called_once()
        db.close()


if __name__ == "__main__":
    unittest.main()
