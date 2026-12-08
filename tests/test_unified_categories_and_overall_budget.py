"""
Comprehensive E2E & Regression Suite for:
1. Unified user-managed categories lifecycle (add, duplicate guard, rename, deactivate/reactivate, safe delete + reassignment)
2. Direct receipt-item categorization & explicit override precedence over product default
3. Overall monthly budget calculation, exclusions, non-double-counting, over-budget alert, and historical trend
4. Lossless idempotent Migration 009 on legacy v8 schema & production backup verification
5. Product analytics honoring explicit item category overrides
6. Backup & restore roundtrip on unified v9 database
7. Deterministic AI agent contracts (BudgetPlanningAgent, CategorisationAgent, ReceiptProcessingAgent)
"""

import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.ai.agents.budget_agent import BudgetPlanningAgent
from backend.ai.agents.categorisation_agent import CategorisationSchema
from backend.ai.agents.receipt_agent import ParsedItem, ReceiptSchema
from backend.ai.supervisor import AgentSupervisor
from backend.core.categories import DEFAULT_CATEGORIES, resolve_ai_category, validate_category_strict
from backend.core.database import Base, get_db
from backend.main import app
from backend.models.models import BillItem, Category, MonthlyBudget, Product, ReceiptRecord, Transaction
from backend.services.product_analytics_service import ProductAnalyticsService
from backend.services.product_service import ProductService
from backend.services.receipt_service import ReceiptService
from database.connection import init_db
from database.migrations.runner import run_migrations
from services.monthly_backup_service import MonthlyBackupService


def _make_isolated_db(db_path: str):
    init_db(db_path)
    engine = create_engine(
        f"sqlite:///{Path(db_path).resolve().as_posix()}",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_con, _):
        cur = dbapi_con.cursor()
        cur.execute("PRAGMA foreign_keys = ON;")
        cur.execute("PRAGMA journal_mode = WAL;")
        cur.close()

    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine, expire_on_commit=False)
    return engine, Session


class TestUnifiedCategoriesAndOverallBudgetE2E(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "e2e_unified.db")
        self.engine, self.Session = _make_isolated_db(self.db_path)

        def _override_db():
            db = self.Session()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = _override_db
        self.client = TestClient(app)

    def tearDown(self):
        app.dependency_overrides.clear()
        self.engine.dispose()
        self.tmp.cleanup()

    def test_scenario_1_user_managed_category_lifecycle_and_safe_delete(self):
        # 1. Default 10 system categories exist
        list_res = self.client.get("/api/v1/categories?include_inactive=true")
        self.assertEqual(list_res.status_code, 200)
        cats = list_res.json()["categories"]
        self.assertEqual(len(cats), 10)
        self.assertEqual(set(list_res.json()["active_categories"]), set(DEFAULT_CATEGORIES))

        # 2. Create custom category "Pet Care"
        create_res = self.client.post("/api/v1/categories", json={"category_name": "Pet Care"})
        self.assertEqual(create_res.status_code, 201)
        pet_id = create_res.json()["category"]["category_id"]
        self.assertEqual(create_res.json()["category"]["category_name"], "Pet Care")

        # 3. Duplicate guard (case + extra whitespace)
        dup_res = self.client.post("/api/v1/categories", json={"category_name": "  pet   care "})
        self.assertIn(dup_res.status_code, (400, 409))

        # 4. System category cannot be renamed or deleted
        food_cat = next(c for c in cats if c["category_name"] == "Food")
        sys_rename = self.client.patch(
            f"/api/v1/categories/{food_cat['category_id']}",
            json={"category_name": "Dining"},
        )
        self.assertEqual(sys_rename.status_code, 400)
        sys_del = self.client.delete(f"/api/v1/categories/{food_cat['category_id']}")
        self.assertEqual(sys_del.status_code, 400)

        # 5. Rename custom category "Pet Care" -> "Pets & Vet"
        ren_res = self.client.patch(
            f"/api/v1/categories/{pet_id}",
            json={"category_name": "Pets & Vet"},
        )
        self.assertEqual(ren_res.status_code, 200)
        self.assertEqual(ren_res.json()["category"]["category_name"], "Pets & Vet")

        # 6. Assign renamed custom category to a transaction and receipt item
        tx_res = self.client.post(
            "/api/v1/transactions",
            json={
                "merchant": "PetClinic",
                "amount": 1200.0,
                "category": "Pets & Vet",
                "transaction_date": "2026-12-05",
            },
        )
        self.assertIn(tx_res.status_code, (200, 201))
        txn_id = tx_res.json()["txn_id"]

        db = self.Session()
        ProductService(db).save_transaction_items(
            txn_id=txn_id,
            raw_items=[{"name": "Dog Food 2kg", "category": "Pets & Vet", "qty": 2, "unit": "kg", "price": 1200.0}],
            printed_bill_total=1200.0,
        )
        db.close()

        # 7. Deactivate keeps historical data intact, but excludes from active classification list
        deact_res = self.client.patch(f"/api/v1/categories/{pet_id}", json={"is_active": False})
        self.assertEqual(deact_res.status_code, 200)
        active_list = self.client.get("/api/v1/categories?include_inactive=false").json()["active_categories"]
        self.assertNotIn("Pets & Vet", active_list)
        all_rows = self.client.get("/api/v1/categories?include_inactive=true").json()["categories"]
        pets_row = next(c for c in all_rows if c["category_id"] == pet_id)
        self.assertEqual(pets_row["transaction_count"], 1)
        self.assertEqual(pets_row["item_count"], 1)

        # Reactivate before strict manual assignment / delete test
        react_res = self.client.patch(f"/api/v1/categories/{pet_id}", json={"is_active": True})
        self.assertEqual(react_res.status_code, 200)

        # 8. Deleting referenced category without reassign_to fails 409 (no orphans)
        fail_del = self.client.delete(f"/api/v1/categories/{pet_id}")
        self.assertEqual(fail_del.status_code, 409)

        # 9. Deleting WITH reassign_to="Misc" safely reassigns txn + item + product atomically
        ok_del = self.client.delete(f"/api/v1/categories/{pet_id}?reassign_to=Misc")
        self.assertEqual(ok_del.status_code, 200)

        db = self.Session()
        txn = db.query(Transaction).filter(Transaction.txn_id == txn_id).first()
        itm = db.query(BillItem).filter(BillItem.txn_id == txn_id).first()
        self.assertEqual(txn.category, "Misc")
        self.assertEqual(itm.category, "Misc")
        self.assertIsNone(db.query(Category).filter(Category.category_id == pet_id).first())
        db.close()

    def test_scenario_2_and_5_receipt_item_categorization_and_override_precedence(self):
        # Create receipt preview directly and confirm with mixed item categories
        db = self.Session()
        db.add(
            ReceiptRecord(
                receipt_id="rcpt_super_1",
                status="EXTRACTED_PREVIEW",
                created_at="2026-12-05T09:00:00Z",
                updated_at="2026-12-05T09:00:00Z",
            )
        )
        db.commit()

        svc = ReceiptService(db)
        confirmed = svc.confirm_receipt(
            "rcpt_super_1",
            {
                "merchant_name": "SuperMarket",
                "invoice_date": "2026-12-05",
                "grand_total": 450.0,
                "items": [
                    {"name": "Milk 1L", "category": "Groceries", "qty": 1, "unit": "L", "price": 70.0},
                    {"name": "Shampoo 200ml", "category": "Personal / Family", "qty": 1, "unit": "pcs", "price": 180.0},
                    {"name": "Cleaning Liquid 1L", "category": "Shopping", "qty": 1, "unit": "L", "price": 200.0},
                ],
            },
            approve_now=True,
        )
        self.assertEqual(confirmed["status"], "APPROVED")

        # Verify item-level categories were preserved independently on bill_items
        items = db.query(BillItem).filter(BillItem.txn_id == confirmed["txn_id"]).all()
        cat_by_name = {it.normalized_name: it.category for it in items}
        self.assertEqual(cat_by_name["Milk"], "Groceries")
        self.assertEqual(cat_by_name["Shampoo"], "Personal / Family")
        self.assertEqual(cat_by_name["Cleaning Liquid"], "Shopping")

        # Scenario 5: Second purchase of Cleaning Liquid overrides category to "Utilities"
        # while Product default remains "Shopping" (until explicitly synced)
        db.add(
            Transaction(
                txn_id="tx_override_1",
                transaction_date="2026-12-06",
                merchant="Local Mart",
                category="Utilities",
                sms_amount=220.0,
                final_amount=220.0,
                status="APPROVED",
                is_spend=1,
                source="receipt_upload",
                month_key="2026-12",
            )
        )
        db.commit()

        cl_prod = db.query(Product).filter(Product.canonical_name.ilike("%Cleaning%")).first()
        self.assertIsNotNone(cl_prod)
        cl_cat = db.query(Category).filter(Category.category_name == "Shopping").first()
        cl_prod.category = "Shopping"
        cl_prod.category_id = cl_cat.category_id
        db.commit()

        # Add bill item directly with explicit override category="Utilities"
        util_cat = db.query(Category).filter(Category.category_name == "Utilities").first()
        db.add(
            BillItem(
                item_id="itm_override_1",
                txn_id="tx_override_1",
                product_id=cl_prod.product_id,
                item_name="Cleaning Liquid 1L",
                original_description="Cleaning Liquid 1L",
                normalized_name="Cleaning Liquid",
                category="Utilities",
                category_id=util_cat.category_id,
                item_type="PRODUCT",
                quantity=1.0,
                unit="L",
                normalized_quantity=1.0,
                normalized_unit="L",
                line_price=220.0,
                verified_by_user=1,
            )
        )
        db.commit()

        # Analytics filtered by Utilities must find the ₹220 purchase, and Shopping only ₹200
        util_analytics = ProductAnalyticsService(db).get_analytics(category="Utilities")
        self.assertEqual(len(util_analytics["products"]), 1)
        self.assertEqual(util_analytics["products"][0]["total_spent"], 220.0)

        shop_analytics = ProductAnalyticsService(db).get_analytics(category="Shopping")
        self.assertEqual(len(shop_analytics["products"]), 1)
        self.assertEqual(shop_analytics["products"][0]["total_spent"], 200.0)
        db.close()

    def test_scenario_3_overall_monthly_budget_rules_and_agent(self):
        # 1. Set ₹50,000 monthly budget for 2026-12, plus historical months 2026-10 and 2026-11
        self.client.post("/api/v1/budgets", json={"month_key": "2026-10", "budget_amount": 40000.0})
        self.client.post("/api/v1/budgets", json={"month_key": "2026-11", "budget_amount": 45000.0})
        res_set = self.client.post("/api/v1/budgets", json={"month_key": "2026-12", "budget_amount": 50000.0})
        self.assertEqual(res_set.status_code, 200)

        db = self.Session()
        rows = [
            # Included APPROVED spend: final_amount ₹32,000 (even though sms_amount=30,000!)
            Transaction(
                txn_id="tx_b_1",
                transaction_date="2026-12-03",
                merchant="Supermart",
                category="Groceries",
                sms_amount=30000.0,
                final_amount=32000.0,
                status="APPROVED",
                is_spend=1,
                month_key="2026-12",
            ),
            # Historical Oct APPROVED spend: ₹35,000
            Transaction(
                txn_id="tx_b_oct",
                transaction_date="2026-10-15",
                merchant="Rent",
                category="Utilities",
                sms_amount=35000.0,
                final_amount=35000.0,
                status="APPROVED",
                is_spend=1,
                month_key="2026-10",
            ),
            # Excluded PENDING_APPROVAL
            Transaction(
                txn_id="tx_b_pend",
                transaction_date="2026-12-04",
                merchant="Flipkart",
                category="Shopping",
                sms_amount=5000.0,
                final_amount=5000.0,
                status="PENDING_APPROVAL",
                is_spend=1,
                month_key="2026-12",
            ),
            # Excluded REJECTED
            Transaction(
                txn_id="tx_b_rej",
                transaction_date="2026-12-04",
                merchant="Wrong",
                category="Shopping",
                sms_amount=2000.0,
                final_amount=2000.0,
                status="REJECTED",
                is_spend=1,
                month_key="2026-12",
            ),
            # Excluded IGNORED
            Transaction(
                txn_id="tx_b_ign",
                transaction_date="2026-12-04",
                merchant="Noise",
                category="Misc",
                sms_amount=1500.0,
                final_amount=1500.0,
                status="IGNORED",
                is_spend=1,
                month_key="2026-12",
            ),
            # Excluded non-spend refund/transfer/CC bill payment (is_spend=0 even if APPROVED)
            Transaction(
                txn_id="tx_b_refund",
                transaction_date="2026-12-05",
                merchant="Amazon Refund",
                category="Misc",
                sms_amount=4000.0,
                final_amount=4000.0,
                status="APPROVED",
                is_spend=0,
                month_key="2026-12",
            ),
        ]
        db.add_all(rows)
        db.commit()
        # Linked receipt on tx_b_1 must NOT double count alongside SMS amount (stays 32000.0)
        db.add(
            ReceiptRecord(
                receipt_id="rcpt_linked_1",
                txn_id="tx_b_1",
                status="CONFIRMED",
                merchant_name="Supermart",
                transaction_category="Groceries",
                grand_total=32000.0,
                amount_paid=32000.0,
                created_at="2026-12-03T10:00:00Z",
                updated_at="2026-12-03T10:00:00Z",
            )
        )
        db.commit()
        db.close()

        ov = self.client.get("/api/v1/budgets?month=2026-12").json()
        self.assertEqual(ov["budget_amount"], 50000.0)
        self.assertEqual(ov["total_spent"], 32000.0)
        self.assertEqual(ov["remaining_budget"], 18000.0)
        self.assertEqual(ov["utilization_pct"], 64.0)
        self.assertFalse(ov["is_exceeded"])
        self.assertGreaterEqual(len(ov["history"]), 3)

        # Scenario 7a: BudgetPlanningAgent uses deterministic isolated db_path calculation
        agent = BudgetPlanningAgent()
        out = agent.execute({
            "question": "Compare my spending against the last three months and tell me remaining budget.",
            "month_key": "2026-12",
            "db_path": self.db_path,
        })
        self.assertTrue(out["ok"])
        self.assertEqual(out["data"]["total_spent"], 32000.0)
        self.assertEqual(out["data"]["remaining"], 18000.0)
        self.assertEqual(out["data"]["utilization_pct"], 64.0)
        self.assertIn("18,000", out["answer"])

        # Lower budget to ₹25,000 to verify exceeded flag
        over_res = self.client.post("/api/v1/budgets", json={"month_key": "2026-12", "budget_amount": 25000.0}).json()
        self.assertTrue(over_res["is_exceeded"])
        self.assertEqual(over_res["exceeded_by"], 7000.0)
        self.assertEqual(over_res["status"], "EXCEEDED")

    def test_scenario_4_lossless_idempotent_migration_009(self):
        # Construct an authentic legacy v8 SQLite DB (old micro_category columns + per-category budgets)
        legacy_db = os.path.join(self.tmp.name, "legacy_v8.db")
        conn = sqlite3.connect(legacy_db)
        conn.executescript(
            """
            CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL);
            INSERT INTO schema_migrations VALUES
                (1, '001_initial_schema', '2026-11-01T00:00:00Z'),
                (2, '002_monthly_history_details', '2026-11-01T00:00:00Z'),
                (3, '003_backup_drive_and_bills', '2026-11-01T00:00:00Z'),
                (4, '004_budgets_and_app_settings', '2026-11-01T00:00:00Z'),
                (5, '005_product_tracking_and_items', '2026-11-01T00:00:00Z'),
                (6, '006_complete_receipt_intelligence', '2026-11-01T00:00:00Z'),
                (7, '007_local_ai_ocr_and_product_embeddings', '2026-11-01T00:00:00Z'),
                (8, '008_ai_model_usage_logs', '2026-11-01T00:00:00Z');

            CREATE TABLE budgets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                month_key TEXT NOT NULL,
                category TEXT NOT NULL,
                amount_limit REAL NOT NULL,
                created_at TEXT,
                updated_at TEXT
            );
            INSERT INTO budgets (month_key, category, amount_limit) VALUES ('2026-11', 'Food', 12000.0);
            INSERT INTO budgets (month_key, category, amount_limit) VALUES ('2026-11', 'Groceries', 18000.0);

            CREATE TABLE transactions (
                txn_id TEXT PRIMARY KEY,
                sms_timestamp TEXT,
                transaction_date TEXT,
                sender TEXT,
                raw_sms TEXT,
                parsed_amount REAL,
                sms_amount REAL,
                final_amount REAL,
                merchant TEXT,
                category TEXT,
                payment_mode TEXT,
                status TEXT,
                is_spend INTEGER DEFAULT 1,
                month_key TEXT
            );
            INSERT INTO transactions (txn_id, transaction_date, sms_amount, final_amount, merchant, category, status, is_spend, month_key)
            VALUES ('legacy_tx_1', '2026-11-05', 250.0, 250.0, 'Swiggy', 'Food & Dining', 'APPROVED', 1, '2026-11');

            CREATE TABLE products (
                product_id TEXT PRIMARY KEY,
                canonical_name TEXT NOT NULL,
                micro_category TEXT,
                created_at TEXT,
                updated_at TEXT
            );
            INSERT INTO products VALUES ('prod_milk', 'Milk', 'Dairy', '2026-11-01', '2026-11-01');

            CREATE TABLE product_aliases (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                alias_text TEXT NOT NULL,
                normalized_alias TEXT NOT NULL,
                product_id TEXT NOT NULL,
                micro_category TEXT
            );
            INSERT INTO product_aliases (alias_text, normalized_alias, product_id, micro_category)
            VALUES ('AMUL MILK 1L', 'amul milk 1l', 'prod_milk', 'Dairy');

            CREATE TABLE bill_items (
                item_id TEXT PRIMARY KEY,
                txn_id TEXT NOT NULL,
                product_id TEXT,
                item_name TEXT NOT NULL,
                micro_category TEXT,
                item_type TEXT DEFAULT 'PRODUCT',
                verified_by_user INTEGER DEFAULT 0,
                uncertain_flag INTEGER DEFAULT 0,
                line_price REAL DEFAULT 60.0
            );
            INSERT INTO bill_items (item_id, txn_id, product_id, item_name, micro_category, line_price)
            VALUES ('itm_1', 'legacy_tx_1', 'prod_milk', 'Amul Milk 1L', 'Dairy', 60.0);
            """
        )
        conn.commit()
        conn.close()

        # Run migrations twice (verifying idempotency)
        run_migrations(legacy_db)
        run_migrations(legacy_db)

        chk = sqlite3.connect(legacy_db)
        fk_errors = chk.execute("PRAGMA foreign_key_check").fetchall()
        integrity = chk.execute("PRAGMA integrity_check").fetchone()
        self.assertEqual(fk_errors, [])
        self.assertEqual(integrity, ("ok",))

        tx_row = chk.execute("SELECT category, category_id FROM transactions WHERE txn_id='legacy_tx_1'").fetchone()
        tx_cat, tx_cat_id = tx_row[0], tx_row[1]
        itm_cat = chk.execute("SELECT category FROM bill_items WHERE item_id='itm_1'").fetchone()[0]
        prod_cat = chk.execute("SELECT category FROM products WHERE product_id='prod_milk'").fetchone()[0]
        alias_cat = chk.execute("SELECT category FROM product_aliases WHERE normalized_alias='amul milk 1l'").fetchone()[0]
        mb_amt = chk.execute("SELECT budget_amount FROM monthly_budgets WHERE month_key='2026-11'").fetchone()[0]
        ver = chk.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0]
        cat_exists = chk.execute("SELECT 1 FROM categories WHERE category_id=?", (tx_cat_id,)).fetchone()
        chk.close()

        self.assertEqual(tx_cat, "Food & Dining")
        self.assertIsNotNone(cat_exists)
        self.assertEqual(itm_cat, "Groceries")
        self.assertEqual(prod_cat, "Groceries")
        self.assertEqual(alias_cat, "Groceries")
        self.assertEqual(mb_amt, 30000.0)
        self.assertEqual(ver, 9)

    def test_scenario_6_backup_and_restore_roundtrip(self):
        # Populate one custom category, one transaction, and one monthly budget
        self.client.post("/api/v1/categories", json={"category_name": "Education"})
        self.client.post("/api/v1/budgets", json={"month_key": "2026-12", "budget_amount": 42000.0})
        self.client.post(
            "/api/v1/transactions",
            json={"merchant": "Coursera", "amount": 2500.0, "category": "Education", "transaction_date": "2026-12-06"},
        )

        # Dispose SQLAlchemy connection pool cleanly before online backup/restore
        self.engine.dispose()
        backup_dir = Path(self.tmp.name) / "backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        bk_svc = MonthlyBackupService(db_path=self.db_path)
        bk_svc.backups_dir = backup_dir
        try:
            created = bk_svc.backup_sqlite_database("2026-12", upload_to_drive=False)
        finally:
            bk_svc.close()

        self.assertTrue(created["ok"])
        self.assertTrue(created["checksum_verified"])
        self.assertTrue(created["table_counts_match"])
        backup_path = created["backup_path"]
        self.assertTrue(os.path.exists(backup_path))

        # Mutate database state then restore via SQLite online backup API
        conn = sqlite3.connect(self.db_path)
        conn.execute("DELETE FROM monthly_budgets WHERE month_key='2026-12'")
        conn.execute("DELETE FROM categories WHERE category_name='Education'")
        conn.commit()
        conn.close()

        src_conn = sqlite3.connect(backup_path)
        dst_conn = sqlite3.connect(self.db_path)
        try:
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
            src_conn.close()

        chk = sqlite3.connect(self.db_path)
        mb = chk.execute("SELECT budget_amount FROM monthly_budgets WHERE month_key='2026-12'").fetchone()
        cat = chk.execute("SELECT category_name FROM categories WHERE category_name='Education'").fetchone()
        integrity = chk.execute("PRAGMA integrity_check").fetchone()
        chk.close()
        self.assertEqual(mb[0], 42000.0)
        self.assertEqual(cat[0], "Education")
        self.assertEqual(integrity, ("ok",))

    def test_scenario_7b_categorisation_and_receipt_agents_respect_active_categories(self):
        mock_adapter = MagicMock()
        mock_adapter.chat_structured.return_value = {
            "ok": True,
            "structured": CategorisationSchema(
                merchant="PetClinic",
                category="Pet Care",
                is_spend=True,
                summary="Vet visit",
                confidence=0.9,
            ),
            "model": "qwen3.5:4b",
        }
        sup = AgentSupervisor(model_adapter=mock_adapter)
        with patch("backend.core.config.settings.DB_PATH", self.db_path):
            # Unknown category -> Misc fallback (never invented)
            r_unknown = sup.categorize_sms("Paid Rs 500 at PetClinic", 500.0)
            self.assertEqual(r_unknown["data"]["category"], "Misc")

            # Add custom category "Pet Care" to isolated DB -> now accepted by agent!
            self.client.post("/api/v1/categories", json={"category_name": "Pet Care"})
            r_custom = sup.categorize_sms("Paid Rs 500 at PetClinic", 500.0)
            self.assertEqual(r_custom["data"]["category"], "Pet Care")

            # ReceiptProcessingAgent preserves item categories using active list
            mock_adapter.chat_structured.return_value = {
                "ok": True,
                "structured": ReceiptSchema(
                    merchant="BigBasket",
                    bill_total=350.0,
                    category="Groceries",
                    summary="Groceries & Pet Care",
                    is_spend=True,
                    confidence=0.92,
                    items=[
                        ParsedItem(name="Organic Milk 1L", category="Groceries", qty=1, unit="L", price=90.0),
                        ParsedItem(name="Cat Litter", category="Pet Care", qty=1, unit="pcs", price=260.0),
                    ],
                ),
                "model": "qwen3.5:4b",
            }
            r_rcpt = sup.process_receipt(
                image_bytes=b"img",
                filename="bb.jpg",
            )
            self.assertTrue(r_rcpt["ok"])
            cats = {it["normalized_name"]: it["category"] for it in r_rcpt["data"]["items"]}
            self.assertEqual(cats["Organic Milk"], "Groceries")
            self.assertEqual(cats["Cat Litter"], "Pet Care")


if __name__ == "__main__":
    unittest.main()
