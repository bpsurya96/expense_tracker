"""
Tests for per-item approval, micro-category correction, and optional/ignored
overall bill category during Inbox and Receipt approval workflows.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.core.database import Base, get_db
from backend.main import app
from backend.models.models import BillItem, ReceiptRecord, Transaction
from backend.services.product_service import ProductService
from database.connection import init_db


class TestItemLevelAndBillApproval(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "item_approval.db")
        init_db(self.db_path)
        self.engine = create_engine(
            f"sqlite:///{Path(self.db_path).as_posix()}",
            connect_args={"check_same_thread": False},
        )
        Base.metadata.create_all(bind=self.engine)
        self.Session = sessionmaker(bind=self.engine)

        def _override_db():
            db = self.Session()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = _override_db
        self.client = TestClient(app)

        db = self.Session()
        try:
            txn = Transaction(
                txn_id="tx_bill_1",
                transaction_date="2026-12-05",
                sms_timestamp="2026-12-05T08:00:00+05:30",
                sms_amount=220.0,
                bill_amount=220.0,
                merchant="Blinkit",
                category="Misc",
                payment_mode="UPI",
                status="PENDING_APPROVAL",
                is_spend=1,
                month_key="2026-12",
                created_at="2026-12-05T08:00:00Z",
                updated_at="2026-12-05T08:00:00Z",
            )
            db.add(txn)
            db.flush()

            prod_svc = ProductService(db)
            prod_svc.save_transaction_items(
                txn_id="tx_bill_1",
                raw_items=[
                    {
                        "name": "Amul Taaza Milk 1L",
                        "category": "Misc",  # wrong AI micro-category
                        "qty": 1.0,
                        "unit": "L",
                        "price": 70.0,
                        "verified_by_user": False,
                    },
                    {
                        "name": "Wrong Item Name",
                        "category": "Snacks",
                        "qty": 1.0,
                        "unit": "pcs",
                        "price": 150.0,
                        "verified_by_user": False,
                    },
                ],
                printed_bill_total=220.0,
                replace_existing=True,
            )
        finally:
            db.close()

    def tearDown(self):
        app.dependency_overrides.clear()
        self.engine.dispose()
        self.tmp.cleanup()

    def test_inbox_shows_items_allows_individual_approve_and_ignores_overall_category(self):
        inbox_res = self.client.get("/api/v1/inbox")
        self.assertEqual(inbox_res.status_code, 200)
        bills = inbox_res.json()["items"]
        self.assertEqual(len(bills), 1)
        bill = bills[0]
        self.assertEqual(bill["txn_id"], "tx_bill_1")
        self.assertEqual(len(bill["line_items"]), 2)
        self.assertFalse(bill["line_items"][0]["verified_by_user"])

        item1_id = bill["line_items"][0]["item_id"]
        item2_id = bill["line_items"][1]["item_id"]

        # 1. Fix wrong micro-category on item 1 and individually approve it
        upd_res = self.client.put(
            f"/api/v1/receipts/items/{item1_id}",
            json={
                "normalized_name": "Amul Taaza Milk",
                "micro_category": "Dairy",
                "verified_by_user": True,
                "save_alias": True,
            },
        )
        self.assertEqual(upd_res.status_code, 200)
        self.assertEqual(upd_res.json()["item"]["micro_category"], "Dairy")
        self.assertTrue(upd_res.json()["item"]["verified_by_user"])

        # Bill is still pending until overall approval; item 1 is approved, item 2 still pending
        inbox_mid = self.client.get("/api/v1/inbox").json()["items"][0]["line_items"]
        by_id = {x["item_id"]: x for x in inbox_mid}
        self.assertTrue(by_id[item1_id]["verified_by_user"])
        self.assertEqual(by_id[item1_id]["micro_category"], "Dairy")
        self.assertFalse(by_id[item2_id]["verified_by_user"])

        # 2. Fix wrong item name + micro-category on item 2 and batch-approve remaining items
        upd2_res = self.client.put(
            f"/api/v1/receipts/items/{item2_id}",
            json={
                "normalized_name": "Fresh Banana",
                "micro_category": "Fruits & Veg",
                "verified_by_user": False,
                "save_alias": True,
            },
        )
        self.assertEqual(upd2_res.status_code, 200)

        approve_all = self.client.post("/api/v1/inbox/tx_bill_1/items/approve-all")
        self.assertEqual(approve_all.status_code, 200)
        self.assertEqual(approve_all.json()["approved_items_count"], 2)

        # 3. Approve overall bill while ignoring overall bill category (empty / omitted)
        approve_bill = self.client.post(
            "/api/v1/inbox/tx_bill_1/approve",
            json={"merchant": "Blinkit", "category": "", "final_amount": 220.0},
        )
        self.assertEqual(approve_bill.status_code, 200)
        self.assertEqual(approve_bill.json()["transaction"]["status"], "APPROVED")

        db = self.Session()
        try:
            saved_items = db.query(BillItem).filter(BillItem.txn_id == "tx_bill_1").all()
            self.assertEqual(len(saved_items), 2)
            self.assertTrue(all(bool(it.verified_by_user) for it in saved_items))
            self.assertEqual({it.micro_category for it in saved_items}, {"Dairy", "Fruits & Veg"})
        finally:
            db.close()

    def test_receipt_confirm_allows_ignoring_overall_category_and_per_item_verified_flag(self):
        db = self.Session()
        try:
            rec = ReceiptRecord(
                receipt_id="rcpt_test_1",
                status="EXTRACTED_PREVIEW",
                created_at="2026-12-05T08:00:00Z",
                updated_at="2026-12-05T08:00:00Z",
            )
            db.add(rec)
            db.commit()
        finally:
            db.close()

        confirm_res = self.client.post(
            "/api/v1/receipts/rcpt_test_1/confirm",
            json={
                "merchant_name": "Zepto",
                "category": "",  # ignored overall bill category
                "grand_total": 120.0,
                "approve_now": False,
                "items": [
                    {
                        "name": "Brown Bread",
                        "micro_category": "Bakery",
                        "qty": 1,
                        "unit": "pack",
                        "price": 50.0,
                        "verified_by_user": True,
                    },
                    {
                        "name": "Eggs 6pcs",
                        "micro_category": "Meat & Seafood",
                        "qty": 1,
                        "unit": "pack",
                        "price": 70.0,
                        "verified_by_user": False,
                    },
                ],
            },
        )
        self.assertEqual(confirm_res.status_code, 200)
        txn_id = confirm_res.json()["txn_id"]

        inbox_items = self.client.get("/api/v1/inbox").json()["items"]
        matched = [b for b in inbox_items if b["txn_id"] == txn_id][0]
        self.assertEqual(matched["category"], "Misc")
        verified_map = {li["original_description"]: li["verified_by_user"] for li in matched["line_items"]}
        self.assertTrue(verified_map["Brown Bread"])
        self.assertFalse(verified_map["Eggs 6pcs"])

    def test_parse_user_note_items_endpoint_and_agent_extraction(self):
        from backend.services.product_normalizer import parse_items_from_user_note

        multi = parse_items_from_user_note(
            "Bottle guard\nBrinjal\nCauliflower \nOnion\nTomato\nRadish \nCucumber",
            total_amount=220.0,
        )
        self.assertEqual(len(multi), 7)
        self.assertEqual(multi[0]["normalized_name"], "Bottle Guard")
        self.assertEqual(multi[0]["micro_category"], "Fruits & Veg")
        self.assertEqual(multi[1]["micro_category"], "Fruits & Veg")
        self.assertTrue(all(x["price"] == 0.0 for x in multi))

        single = parse_items_from_user_note("Batter 1KG", total_amount=45.0)
        self.assertEqual(len(single), 1)
        self.assertEqual(single[0]["qty"], 1.0)
        self.assertEqual(single[0]["unit"], "kg")
        self.assertEqual(single[0]["micro_category"], "Pantry")
        self.assertEqual(single[0]["price"], 45.0)

        self.assertEqual(parse_items_from_user_note("self transfer", total_amount=100.0), [])

        # Insert pending note transaction with 0 items and trigger /items/parse-note
        db = self.Session()
        try:
            txn = Transaction(
                txn_id="tx_note_1",
                sms_timestamp="2026-12-05T04:10:00Z",
                sms_amount=220.0,
                merchant="New D*S Veg",
                category="Groceries",
                user_note="Bottle guard\nBrinjal\nTomato",
                payment_mode="Card",
                is_spend=1,
                status="PENDING_APPROVAL",
                approval_status="PENDING_APPROVAL",
                parse_check="OK (From Note)",
            )
            db.add(txn)
            db.commit()
        finally:
            db.close()

        parse_res = self.client.post("/api/v1/inbox/tx_note_1/items/parse-note")
        self.assertEqual(parse_res.status_code, 200)
        self.assertEqual(parse_res.json()["created_count"], 3)

        # Idempotent repeat call creates 0 duplicates
        repeat_res = self.client.post("/api/v1/inbox/tx_note_1/items/parse-note")
        self.assertEqual(repeat_res.status_code, 200)
        self.assertTrue(repeat_res.json()["already_had_items"])

        inbox_items = self.client.get("/api/v1/inbox").json()["items"]
        note_bill = [b for b in inbox_items if b["txn_id"] == "tx_note_1"][0]
        self.assertEqual(note_bill["line_items_count"], 3)
        self.assertTrue(all(li["verified_by_user"] is False for li in note_bill["line_items"]))
        self.assertEqual(
            [li["micro_category"] for li in note_bill["line_items"]],
            ["Fruits & Veg", "Fruits & Veg", "Fruits & Veg"],
        )

    def test_index_html_response_sets_no_store_cache_header(self):
        res = self.client.get("/")
        if res.status_code == 200:
            self.assertIn("no-store", res.headers.get("cache-control", ""))


if __name__ == "__main__":
    unittest.main()
