"""
Tests for Section 14: AI-Powered Bill Photo / PDF Upload & Complete Receipt Intelligence
Covers:
- JPG/PNG/PDF & multi-page receipt preprocessing and original file preservation
- Complete 14.2 receipt-level fields (nullable when unavailable)
- Item-level vs receipt-level discounts without double-counting (14.4 example)
- Inclusive vs exclusive tax reconciliation & mismatch/confidence flagging
- Two-step Extract Preview -> User Correction -> Confirm/Reject with immutable original_ai_json
- Duplicate receipt detection & non-merging of unrelated transactions
- Product analytics with final discounted item amounts, min/max price, and savings totals
"""

import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from PIL import Image
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from database.connection import init_db
from backend.core.database import Base, get_db
from backend.main import app
from backend.models.models import Transaction, BillItem, ReceiptRecord
from backend.ai.supervisor import AgentSupervisor
from backend.ai.agents.receipt_agent import ReceiptSchema, ParsedItem, ParsedDiscount
from backend.services.receipt_intelligence import reconcile_receipt_financials
from backend.services.receipt_service import ReceiptService
from backend.services.product_analytics_service import ProductAnalyticsService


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


def _make_fake_png_bytes(color=(240, 240, 240)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (200, 300), color=color).save(buf, format="PNG")
    return buf.getvalue()


def _make_fake_pdf_bytes(text: str = "Zepto Invoice #INV-101\nMilk 2L 120.00\nGrand Total 120.00") -> bytes:
    import fitz

    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    return doc.tobytes()


class TestReceiptIntelligenceReconciliation(unittest.TestCase):
    def test_01_item_vs_receipt_discounts_and_exclusive_tax(self):
        # Section 14.4 example:
        # Milk: 140 -> 120 (item discount 20)
        # Eggs: 100 -> 90 (item discount 10)
        # Coupon: 20, Delivery: 10, Tax: 5 => Expected payable = 120 + 90 - 20 + 10 + 5 = 205
        rec = reconcile_receipt_financials({
            "items": [
                {"name": "Milk 2L", "original_price": 140.0, "discount": 20.0, "price": 120.0, "item_type": "PRODUCT"},
                {"name": "Eggs 12 PCS", "original_price": 100.0, "discount": 10.0, "price": 90.0, "item_type": "PRODUCT"},
            ],
            "discounts": [
                {"type": "coupon", "label": "SAVE20", "amount": 20.0, "allocated_to_items": False},
            ],
            "delivery_charge": 10.0,
            "cgst": 2.5,
            "sgst": 2.5,
            "tax_inclusive": False,
            "bill_total": 205.0,
            "confidence": 0.95,
        })
        self.assertEqual(rec["item_discounts_total"], 30.0)
        self.assertEqual(rec["receipt_discounts_total"], 20.0)
        self.assertEqual(rec["total_savings"], 50.0)
        self.assertEqual(rec["computed_expected_total"], 205.0)
        self.assertTrue(rec["reconciliation_ok"])
        self.assertFalse(rec["review_required"])

    def test_02_inclusive_tax_not_double_counted_and_mismatch_flagged(self):
        # Restaurant MRP/menu items total ₹500 already inclusive of ₹23.81 GST
        rec_inc = reconcile_receipt_financials({
            "items": [{"name": "Thali", "price": 500.0, "item_type": "PRODUCT"}],
            "cgst": 11.90,
            "sgst": 11.91,
            "bill_total": 500.0,
            "confidence": 0.92,
        })
        self.assertTrue(rec_inc["tax_inclusive"])
        self.assertEqual(rec_inc["computed_expected_total"], 500.0)
        self.assertTrue(rec_inc["reconciliation_ok"])

        # Mismatch & uncertain item flagged as review_required
        rec_bad = reconcile_receipt_financials({
            "items": [{"name": "Blurry Item", "price": 100.0, "item_type": "PRODUCT", "uncertain": True}],
            "bill_total": 160.0,
            "confidence": 0.55,
        })
        self.assertFalse(rec_bad["reconciliation_ok"])
        self.assertEqual(rec_bad["reconciliation_diff"], 60.0)
        self.assertTrue(rec_bad["review_required"])
        self.assertGreaterEqual(len(rec_bad["flags"]), 3)


class TestReceiptUploadReviewAndAuditWorkflow(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test_rcpt_intel.db")
        self.engine, self.Session = _make_isolated_db(self.db_path)

    def tearDown(self):
        self.engine.dispose()
        self.temp_dir.cleanup()

    def test_01_pdf_and_multipage_preview_confirm_immutable_audit_and_analytics(self):
        def _override_db():
            db = self.Session()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = _override_db
        mock_adapter = MagicMock()
        mock_adapter.chat_structured.return_value = {
            "ok": True,
            "structured": ReceiptSchema(
                merchant="Zepto",
                merchant_address="Bengaluru",
                receipt_number="ZEP-9001",
                invoice_date="2026-11-20",
                invoice_time="09:15",
                gstin="29AAACZ1234F1Z5",
                payment_method="UPI",
                linked_account_or_card="Axis UPI",
                bill_total=205.0,
                subtotal=240.0,
                cgst=2.5,
                sgst=2.5,
                tax_inclusive=False,
                delivery_charge=10.0,
                category="Groceries",
                confidence=0.93,
                items=[
                    ParsedItem(
                        name="AMUL MILK 2 LTR",
                        category="Dairy",
                        qty=2,
                        unit="L",
                        original_price=140.0,
                        discount=20.0,
                        price=120.0,
                    ),
                    ParsedItem(
                        name="EGGS 12 PCS",
                        category="Dairy",
                        qty=12,
                        unit="pcs",
                        original_price=100.0,
                        discount=10.0,
                        price=90.0,
                    ),
                ],
                discounts=[
                    ParsedDiscount(type="coupon", label="SAVE20", amount=20.0, allocated_to_items=False),
                ],
            ),
            "model": "qwen3.5:4b",
        }
        mock_sup = AgentSupervisor(model_adapter=mock_adapter)

        try:
            client = TestClient(app)
            pdf_bytes = _make_fake_pdf_bytes()
            with patch("backend.services.receipt_service.agent_supervisor", mock_sup), \
                 patch("backend.core.config.settings.REPO_ROOT", Path(self.temp_dir.name)):
                # 1. Extract Preview from PDF
                res = client.post(
                    "/api/v1/receipts/extract-preview",
                    files=[("files", ("zepto_bill.pdf", pdf_bytes, "application/pdf"))],
                    data={"user_note": "Morning groceries"},
                )
                self.assertEqual(res.status_code, 200)
                preview = res.json()
                self.assertTrue(preview["extraction_ok"])
                receipt_id = preview["receipt_id"]
                self.assertEqual(preview["receipt"]["receipt_number"], "ZEP-9001")
                self.assertEqual(preview["receipt"]["gstin"], "29AAACZ1234F1Z5")
                self.assertEqual(preview["receipt"]["reconciliation"]["computed_expected_total"], 205.0)
                self.assertEqual(preview["receipt"]["reconciliation"]["total_savings"], 50.0)
                self.assertIn("Zepto Invoice #INV-101", preview["receipt"]["raw_extracted_text"])

                # 2. Confirm receipt with user edit (rename AMUL MILK -> Milk, keep original_ai_json intact)
                confirm_payload = {
                    "merchant_name": "Zepto",
                    "merchant_address": "Bengaluru",
                    "receipt_number": "ZEP-9001",
                    "invoice_date": "2026-11-20",
                    "invoice_time": "09:15",
                    "gstin": "29AAACZ1234F1Z5",
                    "payment_method": "UPI",
                    "linked_account_or_card": "Axis UPI",
                    "category": "Groceries",
                    "cgst": 2.5,
                    "sgst": 2.5,
                    "tax_inclusive": False,
                    "delivery_charge": 10.0,
                    "grand_total": 205.0,
                    "amount_paid": 205.0,
                    "items": [
                        {
                            "name": "AMUL MILK 2 LTR",
                            "original_description": "AMUL MILK 2 LTR",
                            "normalized_name": "Milk",
                            "micro_category": "Dairy",
                            "qty": 2,
                            "unit": "L",
                            "original_price": 140.0,
                            "discount": 20.0,
                            "price": 120.0,
                        },
                        {
                            "name": "EGGS 12 PCS",
                            "original_description": "EGGS 12 PCS",
                            "normalized_name": "Eggs",
                            "micro_category": "Dairy",
                            "qty": 12,
                            "unit": "pcs",
                            "original_price": 100.0,
                            "discount": 10.0,
                            "price": 90.0,
                        },
                    ],
                    "discounts": [
                        {"type": "coupon", "label": "SAVE20", "amount": 20.0, "allocated_to_items": False}
                    ],
                    "approve_now": True,
                }
                c_res = client.post(f"/api/v1/receipts/{receipt_id}/confirm", json=confirm_payload)
                self.assertEqual(c_res.status_code, 200)
                confirmed = c_res.json()
                self.assertEqual(confirmed["status"], "APPROVED")
                self.assertEqual(confirmed["items_saved"], 2)

                # 3. Reopen original receipt file & audit detail
                f_res = client.get(f"/api/v1/receipts/{receipt_id}/file")
                self.assertEqual(f_res.status_code, 200)
                self.assertEqual(f_res.content, pdf_bytes)

                detail_res = client.get(f"/api/v1/receipts/{receipt_id}")
                self.assertEqual(detail_res.status_code, 200)
                detail = detail_res.json()
                self.assertIsNotNone(detail["original_ai_extraction"])
                self.assertIsNotNone(detail["confirmed_data"])

                # 4. Duplicate upload detection warns!
                dup_res = client.post(
                    "/api/v1/receipts/extract-preview",
                    files=[("files", ("zepto_bill_copy.pdf", pdf_bytes, "application/pdf"))],
                )
                self.assertEqual(dup_res.status_code, 200)
                self.assertGreaterEqual(len(dup_res.json()["duplicates"]), 1)

                # 5. Reject second upload without affecting ledger
                dup_id = dup_res.json()["receipt_id"]
                rej_res = client.post(f"/api/v1/receipts/{dup_id}/reject")
                self.assertEqual(rej_res.status_code, 200)
                self.assertEqual(rej_res.json()["status"], "REJECTED")

                # 6. Product analytics uses discounted final item price (120 + 90 = 210) & tracks savings separately (50)
                an_res = client.get("/api/v1/products/analytics")
                self.assertEqual(an_res.status_code, 200)
                an = an_res.json()
                self.assertEqual(an["summary"]["total_product_spend"], 210.0)
                self.assertEqual(an["summary"]["total_item_discounts"], 30.0)
                self.assertEqual(an["summary"]["total_receipt_discounts"], 20.0)
                self.assertEqual(an["summary"]["total_savings"], 50.0)
        finally:
            app.dependency_overrides.clear()

    def test_02_multipage_images_upload_and_pending_inbox_workflow(self):
        db = self.Session()
        mock_adapter = MagicMock()
        mock_adapter.chat_structured.return_value = {
            "ok": True,
            "structured": ReceiptSchema(
                merchant="DMart",
                receipt_number="DM-55",
                invoice_date="2026-11-22",
                bill_total=260.0,
                category="Groceries",
                confidence=0.88,
                items=[
                    ParsedItem(name="FRESH CHICKEN 1KG", category="Meat & Seafood", qty=1, unit="kg", price=260.0)
                ],
            ),
            "model": "qwen3.5:4b",
        }
        sup = AgentSupervisor(model_adapter=mock_adapter)
        svc = ReceiptService(db)
        svc.receipts_dir = Path(self.temp_dir.name) / "receipts"

        p1 = _make_fake_png_bytes((255, 255, 255))
        p2 = _make_fake_png_bytes((220, 220, 220))
        prev = svc.extract_and_create_preview(
            files=[("page1.png", p1, "image/png"), ("page2.png", p2, "image/png")],
            supervisor=sup,
        )
        self.assertEqual(prev["receipt"]["file_count"], 2)
        # Confirm into PENDING_APPROVAL (inbox approval workflow)
        conf = svc.confirm_receipt(
            prev["receipt_id"],
            {
                "merchant_name": "DMart",
                "receipt_number": "DM-55",
                "invoice_date": "2026-11-22",
                "category": "Groceries",
                "grand_total": 260.0,
                "items": [
                    {
                        "name": "FRESH CHICKEN 1KG",
                        "normalized_name": "Chicken",
                        "micro_category": "Meat & Seafood",
                        "qty": 1,
                        "unit": "kg",
                        "price": 260.0,
                    }
                ],
            },
            approve_now=False,
        )
        self.assertEqual(conf["status"], "PENDING_APPROVAL")
        txn = db.query(Transaction).filter(Transaction.txn_id == conf["txn_id"]).first()
        self.assertEqual(txn.receipt_number, "DM-55")
        db.close()


if __name__ == "__main__":
    unittest.main()
