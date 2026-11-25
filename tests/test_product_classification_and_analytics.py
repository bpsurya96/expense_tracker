"""
Comprehensive Tests for Three-Level Expense Classification, AI Extraction,
Product Normalisation, Receipt Reconciliation, SMS-to-Receipt Linking,
Product Analytics, and Google Sheets Product Export.
"""

import os
import sys
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from database.connection import init_db, get_db_connection
from database.repositories.audit_repository import AuditRepository
from backend.core.categories import (
    TRANSACTION_CATEGORIES,
    MICRO_CATEGORIES,
    validate_transaction_category_strict,
    validate_micro_category_strict,
    resolve_ai_transaction_category,
    resolve_ai_micro_category,
)
from backend.core.database import Base, get_db
from backend.main import app
from backend.models.models import Transaction, BillItem, Product, ProductAlias
from backend.ai.supervisor import AgentSupervisor
from backend.ai.agents.categorisation_agent import CategorisationSchema
from backend.ai.agents.receipt_agent import ReceiptSchema, ParsedItem
from backend.services.product_normalizer import normalize_product_item
from backend.services.product_service import ProductService, compute_receipt_reconciliation
from backend.services.product_analytics_service import ProductAnalyticsService
from backend.services.receipt_service import ReceiptService
from backend.services.approval_service import ApprovalService
from backend.services.analytics_service import AnalyticsService
from services.google_sheets_service import (
    INBOX_HEADERS,
    APPROVED_HEADERS,
    RECEIPT_ITEMS_HEADERS,
    PRODUCT_SUMMARY_HEADERS,
)
from services.sync_service import SyncService


def _make_isolated_db(db_path: str):
    from sqlalchemy import create_engine, event
    from sqlalchemy.orm import sessionmaker

    init_db(db_path)
    test_engine = create_engine(
        f"sqlite:///{Path(db_path).resolve().as_posix()}",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(test_engine, "connect")
    def _pragmas(dbapi_con, _):
        cur = dbapi_con.cursor()
        cur.execute("PRAGMA foreign_keys = ON;")
        cur.execute("PRAGMA journal_mode = WAL;")
        cur.close()

    Base.metadata.create_all(bind=test_engine)
    TestSession = sessionmaker(autocommit=False, autoflush=False, bind=test_engine, expire_on_commit=False)
    return test_engine, TestSession


class TestThreeLevelCategoriesAndAI(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test_categories.db")
        self.engine, self.Session = _make_isolated_db(self.db_path)

    def tearDown(self):
        self.engine.dispose()
        self.temp_dir.cleanup()

    def test_01_transaction_categories_strict_and_ai_fallback(self):
        self.assertEqual(len(TRANSACTION_CATEGORIES), 10)
        for cat in TRANSACTION_CATEGORIES:
            self.assertEqual(validate_transaction_category_strict(cat), cat)

        # Manual invalid & micro-category rejected
        with self.assertRaises(ValueError):
            validate_transaction_category_strict("Food & Dining")
        with self.assertRaises(ValueError):
            validate_transaction_category_strict("Dairy")
        with self.assertRaises(ValueError):
            validate_transaction_category_strict("Meat & Seafood")

        # AI invalid falls back safely to Misc
        self.assertEqual(resolve_ai_transaction_category("Groceries"), ("Groceries", False))
        self.assertEqual(resolve_ai_transaction_category("Coffee Shops"), ("Misc", True))
        self.assertEqual(resolve_ai_transaction_category("Dairy"), ("Misc", True))
        self.assertEqual(resolve_ai_transaction_category("Not a Spend / Transfer"), ("Misc", True))

    def test_02_micro_categories_include_meat_and_seafood_and_never_confuse(self):
        self.assertIn("Meat & Seafood", MICRO_CATEGORIES)
        self.assertEqual(len(MICRO_CATEGORIES), 10)
        for mc in MICRO_CATEGORIES:
            self.assertEqual(validate_micro_category_strict(mc), mc)

        with self.assertRaises(ValueError):
            validate_micro_category_strict("Groceries")
        with self.assertRaises(ValueError):
            validate_micro_category_strict("UnknownMicro")

        self.assertEqual(resolve_ai_micro_category("Meat & Seafood"), ("Meat & Seafood", False))
        self.assertEqual(resolve_ai_micro_category("Groceries"), ("Misc", True))
        self.assertEqual(resolve_ai_micro_category("RandomStuff"), ("Misc", True))

    def test_03_api_rejects_invalid_manual_category_and_preserves_legacy(self):
        def _override_db():
            db = self.Session()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = _override_db
        try:
            client = TestClient(app)

            # Seed legacy historical transaction directly
            db = self.Session()
            db.add(Transaction(
                txn_id="legacy_hist_1",
                transaction_date="2026-10-05",
                merchant="Maazi",
                category="Food & Dining",
                sms_amount=150.0,
                final_amount=150.0,
                status="APPROVED",
                is_spend=1,
                month_key="2026-10",
            ))
            db.commit()
            db.close()

            # Invalid manual transaction category -> 422
            bad_res = client.post("/api/v1/transactions", json={
                "merchant": "Zepto",
                "amount": 100.0,
                "category": "Dairy",
            })
            self.assertEqual(bad_res.status_code, 422)

            # Invalid budget category -> 422
            bad_budget = client.post("/api/v1/budgets", json={
                "month_key": "2026-11",
                "category": "InvalidCategory",
                "amount_limit": 5000.0,
            })
            self.assertEqual(bad_budget.status_code, 422)

            # Updating only amount on legacy transaction preserves historical 'Food & Dining'
            upd_res = client.put("/api/v1/transactions/legacy_hist_1", json={"amount": 160.0})
            self.assertEqual(upd_res.status_code, 200)
            self.assertEqual(upd_res.json()["category"], "Food & Dining")
            self.assertEqual(upd_res.json()["amount"], 160.0)

            # Categories endpoint exposes canonical lists
            cat_res = client.get("/api/v1/categories")
            self.assertEqual(cat_res.status_code, 200)
            self.assertEqual(cat_res.json()["transaction_categories"], list(TRANSACTION_CATEGORIES))
            self.assertEqual(cat_res.json()["micro_categories"], list(MICRO_CATEGORIES))

            # Merchant rules reject invalid category
            conn = get_db_connection(self.db_path)
            audit = AuditRepository(conn)
            with self.assertRaises(ValueError):
                audit.upsert_category_rule("test_kw", "InvalidRuleCategory")
            conn.close()
        finally:
            app.dependency_overrides.clear()

    def test_04_ai_agents_fallback_and_no_sms_item_fabrication(self):
        mock_adapter = MagicMock()
        mock_adapter.chat_structured.return_value = {
            "ok": True,
            "structured": CategorisationSchema(
                merchant="Zepto",
                category="Invalid Invented Category",
                is_spend=True,
                summary="Groceries",
                confidence=0.88,
            ),
            "model": "qwen3.5:4b",
        }
        sup = AgentSupervisor(model_adapter=mock_adapter)
        res = sup.categorize_sms("Spent INR 217 using Axis Bank Credit Card at Zepto.", 217.0)
        self.assertTrue(res["ok"])
        self.assertEqual(res["data"]["category"], "Misc")
        self.assertEqual(res["data"]["items"], [])

    def test_05_receipt_agent_extracts_meat_and_preserves_original_description(self):
        mock_adapter = MagicMock()
        mock_adapter.chat_structured.return_value = {
            "ok": True,
            "structured": ReceiptSchema(
                merchant="Zepto",
                bill_total=770.0,
                category="Groceries",
                summary="Milk, eggs, chicken and rice",
                is_spend=True,
                confidence=0.95,
                items=[
                    ParsedItem(name="MILK 2 LTR", category="Dairy", qty=2, unit="L", price=120.0),
                    ParsedItem(name="EGGS 12 PCS", category="Dairy", qty=12, unit="pcs", price=90.0),
                    ParsedItem(name="FRESH CHICKEN 1KG", category="Meat & Seafood", qty=1, unit="kg", price=260.0),
                    ParsedItem(name="RICE 5KG", category="Pantry", qty=5, unit="kg", price=300.0),
                ],
            ),
            "model": "qwen3.5:4b",
        }
        sup = AgentSupervisor(model_adapter=mock_adapter)
        res = sup.process_receipt(image_bytes=b"fakeimg", filename="rcpt.jpg")
        self.assertTrue(res["ok"])
        items = res["data"]["items"]
        self.assertEqual(len(items), 4)
        self.assertEqual(items[0]["original_description"], "MILK 2 LTR")
        self.assertEqual(items[0]["normalized_name"], "Milk")
        self.assertEqual(items[2]["normalized_name"], "Chicken")
        self.assertEqual(items[2]["category"], "Meat & Seafood")


class TestProductNormalisationAndReconciliation(unittest.TestCase):
    def test_01_normalisation_and_variant_preservation(self):
        # Standard Milk normalises cleanly
        m1 = normalize_product_item("MILK 1 LTR", "Dairy", line_price=60.0)
        m2 = normalize_product_item("Milk 500ML", "Dairy", line_price=30.0)
        self.assertEqual(m1["normalized_name"], "Milk")
        self.assertEqual(m2["normalized_name"], "Milk")
        self.assertEqual(m2["normalized_quantity"], 0.5)
        self.assertEqual(m2["normalized_unit"], "L")
        self.assertEqual(m1["original_description"], "MILK 1 LTR")

        # Variants are NEVER merged
        toned = normalize_product_item("Toned Milk 1L", "Dairy", line_price=58.0)
        full_cream = normalize_product_item("Full Cream Milk 1L", "Dairy", line_price=68.0)
        cow = normalize_product_item("Cow Milk 1L", "Dairy", line_price=72.0)
        buffalo = normalize_product_item("Buffalo Milk 1L", "Dairy", line_price=80.0)
        self.assertNotEqual(toned["normalized_name"], full_cream["normalized_name"])
        self.assertNotEqual(cow["normalized_name"], buffalo["normalized_name"])

        eggs = normalize_product_item("EGGS 12 PCS", "Dairy", line_price=90.0)
        brown_eggs = normalize_product_item("Brown Eggs 6 PCS", "Dairy", line_price=75.0)
        self.assertEqual(eggs["normalized_name"], "Eggs")
        self.assertEqual(brown_eggs["normalized_name"], "Brown Eggs")

        chkn1 = normalize_product_item("FRESH CHICKEN 1KG", "Meat & Seafood", line_price=260.0)
        chkn2 = normalize_product_item("CHKN 500 GM", "Meat & Seafood", line_price=135.0)
        chkn_breast = normalize_product_item("Chicken Breast 500g", "Meat & Seafood", line_price=190.0)
        whole_chkn = normalize_product_item("Whole Chicken 1KG", "Meat & Seafood", line_price=240.0)
        self.assertEqual(chkn1["normalized_name"], "Chicken")
        self.assertEqual(chkn2["normalized_name"], "Chicken")
        self.assertEqual(chkn2["normalized_quantity"], 0.5)
        self.assertEqual(chkn2["normalized_unit"], "kg")
        self.assertEqual(chkn_breast["normalized_name"], "Chicken Breast")
        self.assertEqual(whole_chkn["normalized_name"], "Whole Chicken")

        basmati = normalize_product_item("India Gate Basmati Rice 5KG", "Pantry", line_price=550.0)
        reg_rice = normalize_product_item("Rice 5KG", "Pantry", line_price=300.0)
        self.assertEqual(basmati["normalized_name"], "Basmati Rice")
        self.assertEqual(basmati["brand"], "India Gate")
        self.assertEqual(reg_rice["normalized_name"], "Rice")

        tom = normalize_product_item("TOMATO 1 KG", "Fruits & Veg", line_price=40.0)
        self.assertEqual(tom["normalized_name"], "Tomato")
        self.assertEqual(tom["micro_category"], "Fruits & Veg")

    def test_02_receipt_reconciliation_fees_discounts_and_mismatch(self):
        rec_ok = compute_receipt_reconciliation(
            items=[
                {"item_type": "PRODUCT", "line_price": 120.0},
                {"item_type": "PRODUCT", "line_price": 90.0},
                {"item_type": "FEE", "line_price": 15.0},
                {"item_type": "DISCOUNT", "line_price": 10.0},
            ],
            printed_bill_total=215.0,
        )
        self.assertEqual(rec_ok["items_total"], 215.0)
        self.assertFalse(rec_ok["mismatch_flag"])

        rec_mismatch = compute_receipt_reconciliation(
            items=[{"item_type": "PRODUCT", "line_price": 200.0}],
            printed_bill_total=245.0,
        )
        self.assertTrue(rec_mismatch["mismatch_flag"])
        self.assertEqual(rec_mismatch["mismatch_amount"], 45.0)


class TestProductAnalyticsAndIntegration(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test_prod_analytics.db")
        self.engine, self.Session = _make_isolated_db(self.db_path)

    def tearDown(self):
        self.engine.dispose()
        self.temp_dir.cleanup()

    def test_01_sms_linking_prevents_duplicates_and_no_double_counting(self):
        db = self.Session()
        # 1. Existing SMS transaction (no items)
        db.add(Transaction(
            txn_id="sms_zepto_1",
            transaction_date="2026-11-15",
            merchant="Zepto",
            category="Groceries",
            sms_amount=217.0,
            final_amount=217.0,
            status="APPROVED",
            is_spend=1,
            source="android_sms",
            month_key="2026-11",
        ))
        # 2. SMS-only transaction without receipt
        db.add(Transaction(
            txn_id="sms_only_1",
            transaction_date="2026-11-16",
            merchant="Local Auto",
            category="Travel",
            sms_amount=80.0,
            final_amount=80.0,
            status="APPROVED",
            is_spend=1,
            source="android_sms",
            month_key="2026-11",
        ))
        db.commit()

        rcpt_svc = ReceiptService(db)
        # Attach itemised receipt matching Zepto ₹217 on 2026-11-15
        res = rcpt_svc.ingest_receipt_payload(
            merchant="Zepto",
            category="Groceries",
            bill_total=217.0,
            receipt_date="2026-11-15",
            auto_link=True,
            items=[
                {"name": "MILK 2L", "category": "Dairy", "qty": 2, "unit": "L", "price": 120.0},
                {"name": "EGGS 12 PCS", "category": "Dairy", "qty": 12, "unit": "pcs", "price": 90.0},
                {"name": "Delivery Fee", "category": "Fees", "qty": 1, "unit": "pcs", "price": 7.0},
            ],
        )
        self.assertEqual(res["action"], "LINKED_TO_EXISTING")
        self.assertEqual(res["txn_id"], "sms_zepto_1")
        self.assertEqual(db.query(Transaction).count(), 2)  # No duplicate created!

        # Verify Dashboard total is NOT double-counted (217 + 80 = 297, NOT 297 + 217)
        dash = AnalyticsService(db).get_dashboard_summary("2026-11")
        self.assertEqual(dash["total_spent"], 297.0)

        # Verify uncertain match returns NEEDS_CONFIRMATION when create_if_unmatched=False
        uncertain = rcpt_svc.ingest_receipt_payload(
            merchant="Zepto",
            category="Groceries",
            bill_total=225.0,
            receipt_date="2026-11-15",
            auto_link=True,
            create_if_unmatched=False,
            items=[{"name": "Milk 1L", "category": "Dairy", "qty": 1, "unit": "L", "price": 60.0}],
        )
        self.assertEqual(uncertain["action"], "NEEDS_CONFIRMATION")
        self.assertGreaterEqual(len(uncertain["candidates"]), 1)
        db.close()

    def test_02_monthly_analytics_merchant_comparison_and_user_correction_reuse(self):
        db = self.Session()
        prod_svc = ProductService(db)

        # Seed 3 approved grocery purchases across Sept, Oct, Nov and 3 merchants
        txns = [
            ("t_sep", "2026-09-10", "2026-09", "Zepto", 110.0),
            ("t_oct", "2026-10-12", "2026-10", "Local Store", 110.0),
            ("t_nov", "2026-11-15", "2026-11", "BigBasket", 436.0),
        ]
        for tid, dt, mk, merch, amt in txns:
            db.add(Transaction(
                txn_id=tid,
                transaction_date=dt,
                merchant=merch,
                category="Groceries",
                sms_amount=amt,
                final_amount=amt,
                status="APPROVED",
                is_spend=1,
                source="receipt_upload",
                month_key=mk,
            ))
        db.commit()

        prod_svc.save_transaction_items("t_sep", [
            {"name": "MILK 2 LTR", "category": "Dairy", "qty": 2, "unit": "L", "price": 110.0},
        ])
        prod_svc.save_transaction_items("t_oct", [
            {"name": "Milk 2L", "category": "Dairy", "qty": 2, "unit": "L", "price": 110.0},
        ])
        prod_svc.save_transaction_items("t_nov", [
            {"name": "MILK 1 LTR", "category": "Dairy", "qty": 1, "unit": "L", "price": 58.0},
            {"name": "Toned Milk 1L", "category": "Dairy", "qty": 1, "unit": "L", "price": 56.0},
            {"name": "FRESH CHICKEN 1KG", "category": "Meat & Seafood", "qty": 1, "unit": "kg", "price": 260.0},
            {"name": "MYSORE PAK SPECIAL", "category": "Misc", "qty": 1, "unit": "pcs", "price": 62.0},
        ])

        analytics = ProductAnalyticsService(db).get_analytics()
        # Milk (standard) and Toned Milk MUST remain distinct
        prod_names = {p["product_name"] for p in analytics["products"]}
        self.assertIn("Milk", prod_names)
        self.assertIn("Toned Milk", prod_names)
        self.assertIn("Chicken", prod_names)

        # Milk total qty = 2L + 2L + 1L = 5L, total spent = 110 + 110 + 58 = 278
        milk_row = next(p for p in analytics["products"] if p["product_name"] == "Milk")
        self.assertEqual(milk_row["total_quantity"], 5.0)
        self.assertEqual(milk_row["unit"], "L")
        self.assertEqual(milk_row["total_spent"], 278.0)
        self.assertEqual(milk_row["purchase_count"], 3)

        # Monthly comparison
        milk_monthly = next(m for m in analytics["monthly_comparison"]["products"] if m["product_name"] == "Milk")
        self.assertEqual(milk_monthly["monthly_spend"]["2026-09"], 110.0)
        self.assertEqual(milk_monthly["monthly_spend"]["2026-10"], 110.0)
        self.assertEqual(milk_monthly["monthly_spend"]["2026-11"], 58.0)

        # Merchant comparison on Milk (1L unit) compares Local Store (55/L), Zepto (55/L), BigBasket (58/L)
        milk_cmp = [c for c in analytics["merchant_comparison"] if c["product_name"] == "Milk"]
        self.assertEqual(len(milk_cmp), 3)
        bb_cmp = next(c for c in milk_cmp if c["merchant"] == "BigBasket")
        self.assertEqual(bb_cmp["avg_unit_price"], 58.0)

        # Product history check
        hist = prod_svc.get_product_history(milk_row["product_id"])
        self.assertEqual(len(hist["purchases"]), 3)
        self.assertEqual(hist["stats"]["latest_unit_price"], 58.0)

        # User correction on 'MYSORE PAK SPECIAL' -> Snacks / 'Mysore Pak' is learned for future receipts!
        mysore_item = db.query(BillItem).filter(BillItem.original_description == "MYSORE PAK SPECIAL").first()
        self.assertIsNotNone(mysore_item)
        prod_svc.update_receipt_item(mysore_item.item_id, {
            "normalized_name": "Mysore Pak",
            "micro_category": "Snacks",
            "verified_by_user": True,
        }, save_alias=True)

        # Future receipt with same noisy description reuses user correction!
        db.add(Transaction(
            txn_id="t_nov2",
            transaction_date="2026-11-20",
            merchant="Sweet Shop",
            category="Food",
            sms_amount=65.0,
            final_amount=65.0,
            status="APPROVED",
            is_spend=1,
            source="receipt_upload",
            month_key="2026-11",
        ))
        db.commit()
        prod_svc.save_transaction_items("t_nov2", [
            {"name": "MYSORE PAK SPECIAL", "category": "Misc", "qty": 1, "unit": "pcs", "price": 65.0},
        ])
        new_item = db.query(BillItem).filter(BillItem.txn_id == "t_nov2").first()
        self.assertEqual(new_item.normalized_name, "Mysore Pak")
        self.assertEqual(new_item.micro_category, "Snacks")

        # Filtering by micro_category='Meat & Seafood' returns only Chicken
        meat_only = ProductAnalyticsService(db).get_analytics(micro_category="Meat & Seafood")
        self.assertEqual(len(meat_only["products"]), 1)
        self.assertEqual(meat_only["products"][0]["product_name"], "Chicken")

        db.close()

    def test_03_merge_products_and_google_sheets_sync(self):
        db = self.Session()
        prod_svc = ProductService(db)
        db.add(Transaction(
            txn_id="tx_sheet_1",
            transaction_date="2026-11-21",
            merchant="Zepto",
            category="Groceries",
            sms_amount=180.0,
            final_amount=180.0,
            status="PENDING_APPROVAL",
            is_spend=1,
            source="receipt_upload",
            month_key="2026-11",
        ))
        db.commit()
        prod_svc.save_transaction_items("tx_sheet_1", [
            {"name": "Farm Milk A", "category": "Dairy", "qty": 1, "unit": "L", "price": 60.0},
            {"name": "Milk", "category": "Dairy", "qty": 2, "unit": "L", "price": 120.0},
        ])

        p_a = db.query(Product).filter(Product.canonical_name == "A").first() or db.query(Product).filter(Product.canonical_name.ilike("%Milk A%")).first()
        p_milk = db.query(Product).filter(Product.canonical_name == "Milk").first()
        self.assertIsNotNone(p_a)
        self.assertIsNotNone(p_milk)

        merge_res = prod_svc.merge_products([p_a.product_id], p_milk.product_id)
        self.assertEqual(merge_res["moved_items"], 1)

        # Approval + Google Sheets Receipt Items & Product Summary export (mocked worksheets)
        inbox_rows = [
            INBOX_HEADERS,
            ["tx_sheet_1", "2026-11-21T10:00:00+05:30", "SMS", "UPI", "180", "", "", "", "", "Zepto", "180", "Groceries", "", "TRUE", "OK", "PENDING_APPROVAL", "", "", ""],
        ]
        approved_rows = [list(APPROVED_HEADERS)]
        receipt_item_rows = [list(RECEIPT_ITEMS_HEADERS)]
        prod_summary_rows = [list(PRODUCT_SUMMARY_HEADERS)]

        mock_inbox = MagicMock()
        mock_inbox.get_all_values.side_effect = lambda: list(inbox_rows)
        mock_approved = MagicMock()
        mock_approved.get_all_values.side_effect = lambda: list(approved_rows)
        mock_approved.append_row.side_effect = lambda r: approved_rows.append(r)
        mock_rcpt_items = MagicMock()
        mock_rcpt_items.get_all_values.side_effect = lambda: list(receipt_item_rows)
        mock_rcpt_items.append_row.side_effect = lambda r: receipt_item_rows.append(r)
        mock_prod_summary = MagicMock()

        mock_sheets_svc = MagicMock()
        mock_sheets_svc.get_spreadsheet.return_value = MagicMock()
        mock_sheets_svc.get_inbox_sheet.return_value = mock_inbox
        mock_sheets_svc.get_approved_sheet.return_value = mock_approved
        mock_sheets_svc.get_receipt_items_sheet.return_value = mock_rcpt_items
        mock_sheets_svc.get_product_summary_sheet.return_value = mock_prod_summary

        app_svc = ApprovalService(db)
        with patch("backend.services.approval_service.settings.SHEET_ID", "mock_sheet"), \
             patch("os.path.exists", return_value=True), \
             patch("services.google_sheets_service.GoogleSheetsService", return_value=mock_sheets_svc):
            app_svc.approve_transaction("tx_sheet_1", category="Groceries", merchant="Zepto", final_amount=180.0)

        # Approved sheet has 1 transaction row (₹180), Receipt Items has 2 item rows (no duplicate transaction total!)
        self.assertEqual(len(approved_rows), 2)
        self.assertEqual(len(receipt_item_rows), 3)

        # SyncService product summary export
        sync_svc = SyncService(self.db_path)
        sync_svc.sheets_svc = mock_sheets_svc
        cnt_summary = sync_svc.sync_product_summary_to_sheet(MagicMock())
        sync_svc.close()
        self.assertEqual(cnt_summary, 1)
        mock_prod_summary.update.assert_called_once()
        db.close()


if __name__ == "__main__":
    unittest.main()
