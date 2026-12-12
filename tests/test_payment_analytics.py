"""
Tests for Payment Analytics (Cards, UPI, Savings, GST/Fees) and Transaction Account Filters.
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from database.connection import init_db
from backend.core.database import Base, get_db
from backend.main import app
from backend.models.models import Transaction, BillItem
from backend.services.product_service import ProductService
from backend.services.sms_parser import normalize_masked_account, resolve_payment_account


class TestPaymentAnalyticsAndFilters(unittest.TestCase):
    def setUp(self):
        from sqlalchemy import create_engine, event
        from sqlalchemy.orm import sessionmaker

        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test_pay_analytics.db")
        init_db(self.db_path)

        self.engine = create_engine(
            f"sqlite:///{Path(self.db_path).resolve().as_posix()}",
            connect_args={"check_same_thread": False},
        )

        @event.listens_for(self.engine, "connect")
        def _pragmas(dbapi_con, _):
            cur = dbapi_con.cursor()
            cur.execute("PRAGMA foreign_keys = ON;")
            cur.close()

        Base.metadata.create_all(bind=self.engine)
        self.Session = sessionmaker(autocommit=False, autoflush=False, bind=self.engine, expire_on_commit=False)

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
            # 1. HDFC Card 4725: ₹243 Swiggy with GST 15.05, Fees 42.98, Bill Discount 145 (mirrored 120 in item_discount -> no double count)
            t1 = Transaction(
                txn_id="tx_hdfc_1",
                sms_timestamp="2026-12-10T20:51:00Z",
                transaction_date="2026-12-10",
                month_key="2026-12",
                sms_amount=243.0,
                bill_amount=243.0,
                final_amount=243.0,
                merchant="Zaitoon",
                category="Food",
                payment_mode="Card",
                bank_name="HDFC Bank",
                masked_account="XX4725",
                is_spend=1,
                status="APPROVED",
            )
            # 2. HDFC Card 4725: ₹243 Zepto with Handling Fee 13 and MRP item_discount 66 (bill_discount=0)
            t2 = Transaction(
                txn_id="tx_hdfc_2",
                sms_timestamp="2026-12-10T13:00:00Z",
                transaction_date="2026-12-10",
                month_key="2026-12",
                sms_amount=243.0,
                bill_amount=243.0,
                final_amount=243.0,
                merchant="Grocery",
                category="Groceries",
                payment_mode="Card",
                bank_name="HDFC Bank",
                masked_account="XX4725",
                is_spend=1,
                status="APPROVED",
            )
            # 3. Axis Card 7785: ₹3035.40 redBus with Discount 319.60
            t3 = Transaction(
                txn_id="tx_axis_1",
                sms_timestamp="2026-12-11T12:07:00Z",
                transaction_date="2026-12-11",
                month_key="2026-12",
                sms_amount=3035.40,
                bill_amount=3035.40,
                final_amount=3035.40,
                merchant="redBus",
                category="Travel",
                payment_mode="Card",
                bank_name="Axis Bank",
                masked_account="XX7785",
                is_spend=1,
                status="APPROVED",
            )
            # 4. ICICI UPI 749: ₹120 parking
            t4 = Transaction(
                txn_id="tx_icici_upi",
                sms_timestamp="2026-11-28T10:00:00Z",
                transaction_date="2026-11-28",
                month_key="2026-11",
                sms_amount=120.0,
                final_amount=120.0,
                merchant="BSR MALL",
                category="Travel",
                payment_mode="UPI",
                bank_name="ICICI Bank",
                masked_account="XX749",
                is_spend=1,
                status="APPROVED",
            )
            db.add_all([t1, t2, t3, t4])
            db.commit()

            ps = ProductService(db)
            ps.save_transaction_items(
                "tx_hdfc_1",
                [
                    {"name": "Tandoori Chicken", "category": "Food", "qty": 1, "unit": "pcs", "price": 330.0, "discount": 120.0},
                    {"name": "GST / Taxes", "category": "Food", "qty": 1, "unit": "pcs", "price": 15.05, "item_type": "TAX"},
                    {"name": "Fees & Charges", "category": "Food", "qty": 1, "unit": "pcs", "price": 42.98, "item_type": "FEE"},
                    {"name": "Discounts / Offers", "category": "Food", "qty": 1, "unit": "pcs", "price": 145.0, "item_type": "DISCOUNT"},
                ],
                printed_bill_total=243.0,
            )
            ps.save_transaction_items(
                "tx_hdfc_2",
                [
                    {"name": "Curd", "category": "Groceries", "qty": 1, "unit": "pcs", "price": 230.0, "discount": 66.0},
                    {"name": "Fees & Charges", "category": "Groceries", "qty": 1, "unit": "pcs", "price": 13.0, "item_type": "FEE"},
                ],
                printed_bill_total=243.0,
            )
            ps.save_transaction_items(
                "tx_axis_1",
                [
                    {"name": "redBus Booking", "category": "Travel", "qty": 1, "unit": "pcs", "price": 3355.0},
                    {"name": "Discounts / Offers", "category": "Travel", "qty": 1, "unit": "pcs", "price": 319.60, "item_type": "DISCOUNT"},
                ],
                printed_bill_total=3035.40,
            )
        finally:
            db.close()

    def tearDown(self):
        app.dependency_overrides.clear()
        self.engine.dispose()
        self.temp_dir.cleanup()

    def test_payment_account_normalization_and_analytics_without_double_counting(self):
        self.assertEqual(normalize_masked_account("XXXXXXXX6705"), "XX6705")
        self.assertEqual(normalize_masked_account("4725"), "XX4725")
        key, label, mode = resolve_payment_account("Card", "HDFC Bank", "4725")
        self.assertEqual(key, "Card|HDFC Bank|XX4725")
        self.assertEqual(label, "HDFC Bank ••4725")
        self.assertEqual(mode, "Card")

        res = self.client.get("/api/v1/payment-analytics")
        self.assertEqual(res.status_code, 200)
        body = res.json()

        # Total spent = 243 + 243 + 3035.4 + 120 = 3641.40
        self.assertAlmostEqual(body["summary"]["total_spent"], 3641.40, places=2)
        # Discounts = (145 on Zaitoon, NO double-count of 120) + (66 MRP on Zepto) + (319.60 on redBus) = 530.60
        self.assertAlmostEqual(body["summary"]["bill_discounts"], 464.60, places=2)
        self.assertAlmostEqual(body["summary"]["item_discounts"], 66.00, places=2)
        self.assertAlmostEqual(body["summary"]["total_saved"], 530.60, places=2)
        self.assertAlmostEqual(body["summary"]["gst_total"], 15.05, places=2)
        self.assertAlmostEqual(body["summary"]["fees_total"], 55.98, places=2)
        self.assertEqual(body["summary"]["top_account"]["label"], "Axis Bank ••7785")
        self.assertEqual(body["summary"]["top_saving_account"]["label"], "Axis Bank ••7785")

        # Filter by HDFC Bank XX4725
        hdfc_res = self.client.get("/api/v1/payment-analytics", params={"account": "Card|HDFC Bank|XX4725"})
        self.assertEqual(hdfc_res.status_code, 200)
        hb = hdfc_res.json()
        self.assertAlmostEqual(hb["summary"]["total_spent"], 486.0, places=2)
        self.assertAlmostEqual(hb["summary"]["total_saved"], 211.0, places=2)  # 145 + 66
        self.assertAlmostEqual(hb["summary"]["gst_total"], 15.05, places=2)
        self.assertAlmostEqual(hb["summary"]["fees_total"], 55.98, places=2)

        # Transactions endpoint supports payment_mode & account filters and returns account_label
        txns_res = self.client.get("/api/v1/transactions", params={"payment_mode": "UPI"})
        self.assertEqual(txns_res.status_code, 200)
        self.assertEqual(txns_res.json()["total"], 1)
        self.assertEqual(txns_res.json()["items"][0]["account_label"], "ICICI Bank ••749")

        hdfc_txns = self.client.get("/api/v1/transactions", params={"account": "Card|HDFC Bank|XX4725"})
        self.assertEqual(hdfc_txns.status_code, 200)
        self.assertEqual(hdfc_txns.json()["total"], 2)


if __name__ == "__main__":
    unittest.main()
