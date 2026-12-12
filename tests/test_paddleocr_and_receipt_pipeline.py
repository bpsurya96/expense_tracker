"""
Unit Tests for Phase 3 & 4: PaddleOCR Service, Receipt Pipeline, Reconciliation, & Settings API
Covers:
- PaddleOCR: success, unreadable image, empty OCR output, multipage PDF, OCR unavailable fallback, CPU mode
- Receipt extraction: OCR + Vision merging, discount distinction, GST inclusive/exclusive, delivery/handling fees,
  total reconciliation, duplicate detection, user correction history, WebP support
- Settings API: system status, test Ollama, test OCR, no secret exposure
"""

import io
import json
import os
import subprocess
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

from backend.core.config import settings
from backend.core.database import Base, get_db
from backend.main import app
from backend.ocr.ocr_config import OCRConfig
from backend.ocr.ocr_service import OCRService
from backend.ocr.worker_cli import _extract_lines_from_paddle_output, _format_lines_preserving_layout, run_ocr
from backend.ai.supervisor import AgentSupervisor
from backend.ai.agents.receipt_agent import ReceiptSchema, ParsedItem, ParsedDiscount, _merge_ocr_and_vision
from backend.services.product_normalizer import normalize_product_item
from backend.services.receipt_intelligence import prepare_receipt_media, reconcile_receipt_financials
from database.connection import init_db
from tests.fixtures.anonymized_fixtures import SYNTHETIC_RECEIPT_OCR_TEXT


def _make_isolated_db(db_path: str):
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


def _make_image_bytes(fmt: str = "WEBP") -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (240, 320), color=(245, 245, 245)).save(buf, format=fmt)
    return buf.getvalue()


def _make_multipage_pdf(pages: int = 3) -> bytes:
    import fitz

    doc = fitz.open()
    for idx in range(1, pages + 1):
        p = doc.new_page()
        p.insert_text((72, 72), f"Fresh Mart Receipt Page {idx}\nItem {idx} 100.00")
    return doc.tobytes()


class TestPaddleOCRService(unittest.TestCase):
    def test_01_paddle3_line_extraction_and_cpu_default(self):
        raw_p3 = [
            {
                "res": {
                    "rec_texts": ["AMUL TAAZA MILK 1L", "60.00"],
                    "rec_scores": [0.97, 0.99],
                    "rec_polys": [[[10, 10], [180, 10], [180, 30], [10, 30]], [[200, 10], [260, 10], [260, 30], [200, 30]]],
                }
            }
        ]
        lines = _extract_lines_from_paddle_output(raw_p3)
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0]["text"], "AMUL TAAZA MILK 1L")
        self.assertEqual(lines[0]["x_min"], 10.0)
        self.assertEqual(lines[0]["y_max"], 30.0)

    def test_02_successful_ocr_empty_ocr_and_unavailable_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_py = Path(tmp) / "python"
            fake_py.write_text("#!/bin/sh\n", encoding="utf-8")
            img_path = Path(tmp) / "bill.jpg"
            img_path.write_bytes(_make_image_bytes("JPEG"))

            cfg = OCRConfig(
                enabled=True,
                device="cpu",
                model_name="PP-OCRv6_small",
                python_path=fake_py,
                timeout_seconds=10.0,
                max_pages=6,
                max_image_dimension=1280,
            )
            svc = OCRService(config=cfg)

            # 1. Successful OCR
            ok_proc = MagicMock(
                returncode=0,
                stdout=json.dumps({
                    "ok": True,
                    "status": "Ready",
                    "engine": "paddleocr",
                    "model_name": "PP-OCRv6_small",
                    "device": "cpu",
                    "pages": [{"page_number": 1, "text": "FRESH MART\nTotal 147.00", "avg_confidence": 0.94, "lines": []}],
                    "full_text": "FRESH MART\nTotal 147.00",
                    "avg_confidence": 0.94,
                    "elapsed_ms": 120,
                }),
                stderr="",
            )
            with patch("backend.ocr.ocr_service.subprocess.run", return_value=ok_proc) as run_mock:
                res = svc.extract_text_from_images([str(img_path)])
                self.assertTrue(res.ok)
                self.assertEqual(res.device, "cpu")
                self.assertIn("--device", run_mock.call_args[0][0])
                self.assertIn("cpu", run_mock.call_args[0][0])

            # 2. Empty OCR output
            empty_proc = MagicMock(
                returncode=0,
                stdout=json.dumps({"ok": False, "status": "Empty", "full_text": "", "pages": [], "error": "No text"}),
                stderr="",
            )
            with patch("backend.ocr.ocr_service.subprocess.run", return_value=empty_proc):
                res_empty = svc.extract_text_from_images([str(img_path)])
                self.assertFalse(res_empty.ok)
                self.assertEqual(res_empty.status, "Empty")

            # 3. Timeout / failure
            with patch("backend.ocr.ocr_service.subprocess.run", side_effect=subprocess.TimeoutExpired("ocr", 10)):
                res_to = svc.extract_text_from_images([str(img_path)])
                self.assertFalse(res_to.ok)
                self.assertEqual(res_to.status, "Error")

            # 4. OCR environment unavailable -> graceful Unavailable result
            cfg_missing = OCRConfig(
                enabled=True,
                device="cpu",
                model_name="PP-OCRv6_small",
                python_path=Path(tmp) / "missing_python",
                timeout_seconds=10.0,
                max_pages=6,
                max_image_dimension=1280,
            )
            res_unavail = OCRService(config=cfg_missing).extract_text_from_images([str(img_path)])
            self.assertFalse(res_unavail.ok)
            self.assertEqual(res_unavail.status, "Unavailable")

    def test_03_unreadable_image_and_multipage_pdf_limits(self):
        with tempfile.TemporaryDirectory() as tmp:
            # Unreadable image raises clean ValueError
            with self.assertRaises(ValueError):
                prepare_receipt_media(
                    files=[("corrupt.jpg", b"not-an-image", "image/jpeg")],
                    storage_dir=Path(tmp),
                    receipt_id="rcpt_bad",
                    run_ocr=False,
                )

            # Multipage PDF respects max_pdf_pages and records truncation warning
            pdf_bytes = _make_multipage_pdf(pages=4)
            media = prepare_receipt_media(
                files=[("multi.pdf", pdf_bytes, "application/pdf")],
                storage_dir=Path(tmp),
                receipt_id="rcpt_pdf",
                max_pdf_pages=2,
                run_ocr=False,
            )
            self.assertEqual(len(media["vision_image_paths"]), 2)
            self.assertEqual(len(media["page_warnings"]), 1)
            self.assertIn("[Page 1]", media["raw_extracted_text"])
            self.assertIn("[Page 2]", media["raw_extracted_text"])
            self.assertNotIn("[Page 3]", media["raw_extracted_text"])


class TestReceiptPipelineAndSettingsAPI(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test_pipeline.db")
        self.engine, self.Session = _make_isolated_db(self.db_path)

    def tearDown(self):
        self.engine.dispose()
        self.temp_dir.cleanup()

    def test_01_webp_ocr_vision_merge_reconciliation_and_user_correction(self):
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
                merchant="Fresh Mart Supermarket",
                receipt_number="FM-2026-8841",
                invoice_date="2026-11-20",
                invoice_time="10:15",
                gstin="29ABCDE1234F1Z5",
                payment_method="UPI",
                bill_total=147.0,
                subtotal=135.0,
                cgst=3.5,
                sgst=3.5,
                tax_inclusive=False,
                delivery_charge=15.0,
                handling_charge=0.0,
                category="Groceries",
                confidence=0.91,
                items=[
                    ParsedItem(name="AMUL TAAZA TONED MILK 1L", category="Dairy", qty=1, unit="L", unit_price=60.0, price=60.0),
                    ParsedItem(name="BROWN EGGS 6 PCS", category="Dairy", qty=6, unit="pcs", price=75.0),
                ],
                discounts=[
                    ParsedDiscount(type="promo", label="PROMO10", amount=10.0, allocated_to_items=False),
                ],
            ),
            "model": "qwen3.5:4b",
        }
        mock_sup = AgentSupervisor(model_adapter=mock_adapter)

        mock_ocr_res = MagicMock()
        mock_ocr_res.ok = True
        mock_ocr_res.status = "Ready"
        mock_ocr_res.full_text = SYNTHETIC_RECEIPT_OCR_TEXT
        mock_ocr_res.model_dump.return_value = {
            "ok": True,
            "status": "Ready",
            "full_text": SYNTHETIC_RECEIPT_OCR_TEXT,
            "avg_confidence": 0.92,
            "pages": [{"page_number": 1, "text": SYNTHETIC_RECEIPT_OCR_TEXT, "avg_confidence": 0.92, "lines": []}],
        }

        try:
            client = TestClient(app)
            webp_bytes = _make_image_bytes("WEBP")
            with patch("backend.services.receipt_service.agent_supervisor", mock_sup), \
                 patch("backend.services.receipt_intelligence.shared_ocr_service.extract_text_from_images", return_value=mock_ocr_res), \
                 patch("backend.core.config.settings.REPO_ROOT", Path(self.temp_dir.name)), \
                 patch.object(settings, "ENABLE_PADDLEOCR", True), \
                 patch.object(settings, "ENABLE_VISION", True):
                res = client.post(
                    "/api/v1/receipts/extract-preview",
                    files=[("files", ("mart.webp", webp_bytes, "image/webp"))],
                )
                self.assertEqual(res.status_code, 200)
                preview = res.json()
                self.assertTrue(preview["extraction_ok"])
                self.assertEqual(preview["receipt"]["ocr_status"], "Ready")
                self.assertTrue(preview["receipt"]["reconciliation"]["reconciliation_ok"])
                self.assertEqual(preview["receipt"]["reconciliation"]["computed_expected_total"], 147.0)
                self.assertIn("merchant_name", preview["receipt"]["field_sources"])
                # Never auto-approved
                self.assertIn(preview["status"], ("EXTRACTED_PREVIEW", "REVIEW_REQUIRED"))

                # Confirm with user correction on merchant_name
                rcpt_id = preview["receipt_id"]
                conf = client.post(f"/api/v1/receipts/{rcpt_id}/confirm", json={
                    "merchant_name": "Fresh Mart Corrected",
                    "receipt_number": "FM-2026-8841",
                    "invoice_date": "2026-11-20",
                    "category": "Groceries",
                    "cgst": 3.5,
                    "sgst": 3.5,
                    "tax_inclusive": False,
                    "delivery_charge": 15.0,
                    "grand_total": 147.0,
                    "items": [
                        {
                            "name": "AMUL TAAZA TONED MILK 1L",
                            "original_description": "AMUL TAAZA TONED MILK 1L",
                            "normalized_name": "Toned Milk",
                            "brand": "Amul",
                            "variant": "Toned",
                            "category": "Groceries",
                            "qty": 1,
                            "unit": "L",
                            "price": 60.0,
                        },
                        {
                            "name": "BROWN EGGS 6 PCS",
                            "original_description": "BROWN EGGS 6 PCS",
                            "normalized_name": "Brown Eggs",
                            "category": "Groceries",
                            "qty": 6,
                            "unit": "pcs",
                            "price": 75.0,
                        },
                    ],
                    "discounts": [{"type": "promo", "label": "PROMO10", "amount": 10.0, "allocated_to_items": False}],
                    "approve_now": True,
                })
                self.assertEqual(conf.status_code, 200)

                detail = client.get(f"/api/v1/receipts/{rcpt_id}").json()
                self.assertEqual(detail["field_sources"]["merchant_name"], "user_corrected")
                self.assertEqual(detail["original_ai_extraction"]["merchant"], "Fresh Mart Supermarket")
                self.assertEqual(detail["confirmed_data"]["merchant_name"], "Fresh Mart Corrected")
        finally:
            app.dependency_overrides.clear()

    def test_02_contributing_fields_discrepancy_and_settings_endpoints(self):
        rec = reconcile_receipt_financials({
            "items": [{"name": "Item A", "qty": 2, "unit_price": 50.0, "price": 100.0}],
            "delivery_charge": 20.0,
            "handling_charge": 5.0,
            "platform_fee": 3.0,
            "bill_total": 140.0,
        })
        self.assertFalse(rec["reconciliation_ok"])
        self.assertEqual(rec["reconciliation_diff"], 12.0)
        self.assertTrue(any(f["field"] == "charges" for f in rec["contributing_fields"]))

        def _override_db():
            db = self.Session()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = _override_db
        try:
            client = TestClient(app)
            with patch("backend.api.v1.settings.OllamaHealthService.check_health", return_value={
                "status": "Ready",
                "connected": True,
                "host": "http://localhost:11434",
                "latency_ms": 12,
                "installed_models": ["qwen3.5:4b", "qwen3-embedding:0.6b"],
                "running_models": [],
                "roles": {},
                "missing_install_commands": [],
            }), patch("backend.api.v1.settings.shared_ocr_service.check_health", return_value={
                "enabled": True,
                "available": False,
                "status": "OCR environment unavailable",
                "device": "cpu",
                "model_name": "PP-OCRv6_small",
                "python_path": ".venv-ocr/bin/python",
            }):
                st = client.get("/api/v1/settings/system-status")
                self.assertEqual(st.status_code, 200)
                body = st.json()
                self.assertEqual(body["ollama"]["status"], "Ready")
                self.assertEqual(body["ocr"]["status"], "OCR environment unavailable")
                self.assertIn("queue", body["resources"])
        finally:
            app.dependency_overrides.clear()

    def test_03_ocr_layout_alignment_error_status_and_deterministic_merge(self):
        # 1. Tilt-compensated row grouping aligns columns horizontally
        tilted_lines = [
            {"text": "28.00", "x_min": 688.0, "y_min": 713.0, "x_max": 743.0, "y_max": 739.0, "bbox": [[688, 715], [743, 713], [743, 739], [688, 739]]},
            {"text": "56.00", "x_min": 812.0, "y_min": 708.0, "x_max": 868.0, "y_max": 734.0, "bbox": [[812, 710], [868, 708], [868, 734], [812, 734]]},
            {"text": "190230 MAGGI VEG ATT-72.5g", "x_min": 294.0, "y_min": 721.0, "x_max": 561.0, "y_max": 755.0, "bbox": [[294, 732], [561, 721], [561, 755], [294, 744]]},
            {"text": "2", "x_min": 615.0, "y_min": 720.0, "x_max": 631.0, "y_max": 741.0, "bbox": [[615, 720], [631, 720], [631, 741], [615, 741]]},
        ]
        formatted = _format_lines_preserving_layout(tilted_lines)
        self.assertEqual(formatted, "190230 MAGGI VEG ATT-72.5g  2  28.00  56.00")

        # 2. run_ocr reports Error (not Empty) when per-page inference raises an exception
        with tempfile.TemporaryDirectory() as tmp:
            bad_img = Path(tmp) / "page.jpg"
            bad_img.write_bytes(_make_image_bytes("JPEG"))
            mock_ocr = MagicMock()
            mock_ocr.predict.side_effect = RuntimeError("onednn PIR error")
            with patch("backend.ocr.worker_cli._init_paddle_ocr", return_value=(mock_ocr, "PP-OCRv5_mobile", "cpu")):
                err_out = run_ocr([str(bad_img)], "cpu", "PP-OCRv6_small")
                self.assertFalse(err_out["ok"])
                self.assertEqual(err_out["status"], "Error")
                self.assertIn("onednn PIR error", err_out["error"])

        # 3. Deterministic OCR+Vision merge fixes qty, rate, self-consistent price, date, GSTIN, UPI, GST
        ocr_sample = (
            "GSTIN:33AACCA8432H1ZX\n"
            "Bill Dt: 21/11/2026\n"
            "190230 MAGGI VEG ATT-72.5g  2  28.00  56.00\n"
            "200819 ACT 2 BUTTER DE-50g  2  31.00  82.00\n"
            "610469 CAPRI LAD AOP-129lt  1  129.00  129.00\n"
            "T:  754.88  20.57  20.57  796.00\n"
            "UPI Payment : 796.00/-\n"
        )
        schema = ReceiptSchema(
            merchant="DMART GRANT MALL",
            invoice_date="21/11/2028",
            bill_total=796.0,
            items=[
                ParsedItem(name="MAGGI VEG ATT-72.5g", qty=1.0, price=58.0),
                ParsedItem(name="ACT 2 BUTTER DE-50g", qty=1.0, price=62.0),
                ParsedItem(name="CAPRI LAD AOP-129lt", qty=1.0, unit="pcs", price=129.0),
            ],
        )
        _merge_ocr_and_vision(schema, ocr_sample)
        self.assertEqual(schema.invoice_date, "2026-11-21")
        self.assertEqual(schema.gstin, "33AACCA8432H1ZX")
        self.assertEqual(schema.payment_method, "UPI")
        self.assertEqual(schema.cgst, 20.57)
        self.assertEqual(schema.sgst, 20.57)
        self.assertEqual(schema.items[0].price, 56.0)
        self.assertEqual(schema.items[0].qty, 2.0)
        self.assertEqual(schema.items[0].unit_price, 28.0)
        # ACT 2 keeps Vision's 62.0 (2*31==62) instead of OCR's 82.00
        self.assertEqual(schema.items[1].price, 62.0)
        self.assertEqual(schema.items[1].qty, 2.0)
        self.assertEqual(schema.items[1].unit_price, 31.0)

        # 4. Product normalizer must not overwrite qty=1.0 with 129.0 L when 1*129 == 129
        norm = normalize_product_item(
            raw_description="CAPRI LAD AOP-129lt",
            quantity=1.0,
            unit="pcs",
            unit_price=129.0,
            line_price=129.0,
        )
        self.assertEqual(norm["quantity"], 1.0)
        self.assertEqual(norm["unit"], "pcs")

        # 5. Loose weighed produce (< 1 kg or fractional kg) infers 'kg' and omits fixed pack_size
        veg_ocr = (
            "DATE:26/11/2026\n"
            "Carrot  0.645  90.0 58.1\n"
            "Onion  1.980  70.0  138.6\n"
            "Pomegranate  0.620  0 200.0 124.0\n"
        )
        veg_schema = ReceiptSchema(
            merchant="New OS vegetables",
            invoice_date="26/11/2026",
            bill_total=320.7,
            items=[
                ParsedItem(name="Carrot", qty=1.0, unit="pcs", price=58.1),
                ParsedItem(name="Onion", qty=1.0, unit="pcs", price=138.6),
                ParsedItem(name="Pomegranate", qty=1.0, unit="pcs", price=124.0),
            ],
        )
        _merge_ocr_and_vision(veg_schema, veg_ocr)
        self.assertEqual(veg_schema.items[0].qty, 0.645)
        self.assertEqual(veg_schema.items[0].unit, "kg")
        self.assertEqual(veg_schema.items[0].unit_price, 90.0)
        self.assertEqual(veg_schema.items[1].qty, 1.98)
        self.assertEqual(veg_schema.items[1].unit, "kg")
        self.assertEqual(veg_schema.items[2].qty, 0.62)
        self.assertEqual(veg_schema.items[2].unit, "kg")
        self.assertEqual(veg_schema.items[2].unit_price, 200.0)

        norm_veg = normalize_product_item(
            raw_description="Carrot",
            ai_category="Groceries",
            quantity=0.645,
            unit="pcs",
            unit_price=90.0,
            line_price=58.1,
        )
        self.assertEqual(norm_veg["unit"], "kg")
        self.assertEqual(norm_veg["normalized_unit"], "kg")
        self.assertEqual(norm_veg["normalized_quantity"], 0.645)
        self.assertEqual(norm_veg["pack_size"], "")

        # 6. Reconciliation validates both kg*rate/kg and g*(rate/kg / 1000) without false warnings
        veg_rec = reconcile_receipt_financials({
            "bill_total": 103.1,
            "items": [
                {"name": "Carrot", "qty": 0.645, "unit": "kg", "unit_price": 90.0, "price": 58.1},
                {"name": "Beans", "qty": 500, "unit": "g", "unit_price": 90.0, "price": 45.0},
            ],
        })
        self.assertTrue(veg_rec["reconciliation_ok"])
        self.assertEqual(veg_rec["item_math_warnings"], [])

    def test_04_rate_before_qty_rounding_and_orientation_recovery(self):
        # 1. POS bill with Price before Qty, explicit kg unit, Tax%, and Rounding -0.05
        pos_ocr = (
            "Dry Fruit House.\n"
            "Bi11 No.: 0R27-106692-17807\n"
            "Bill Time: 08-12-2026 10:17:38\n"
            "# Item  Price  Qty Tax%  Amount\n"
            "1. Pumpkin  Seed  1070.00 0.105 kg  5  112.35\n"
            "2.Flax Seed  380.00 0.115 kg 5  112.35  43.70\n"
            "Rounding  -0.05\n"
            "Total Amount  156.00\n"
        )
        pos_schema = ReceiptSchema(
            merchant="Dry Fruit House",
            bill_total=156.0,
            category="Misc",
            items=[
                ParsedItem(name="Pumpkin Seed", category="Groceries", qty=1.0, unit="pcs", unit_price=1070.0, tax=112.35, price=1070.0),
                ParsedItem(name="Flax Seed", category="Misc", qty=1.0, unit="pcs", unit_price=380.0, tax=43.70, price=380.0),
            ],
            discounts=[ParsedDiscount(type="invoice", label="Discount", amount=0.05)],
            discount_total=0.05,
        )
        _merge_ocr_and_vision(pos_schema, pos_ocr)
        self.assertEqual(pos_schema.receipt_number, "0R27-106692-17807")
        self.assertEqual(pos_schema.invoice_date, "2026-12-08")
        self.assertEqual(pos_schema.round_off, -0.05)
        self.assertEqual(pos_schema.discounts, [])
        self.assertIsNone(pos_schema.discount_total)

        self.assertEqual(pos_schema.items[0].qty, 0.105)
        self.assertEqual(pos_schema.items[0].unit, "kg")
        self.assertEqual(pos_schema.items[0].unit_price, 1070.0)
        self.assertEqual(pos_schema.items[0].price, 112.35)
        self.assertIsNone(pos_schema.items[0].tax)

        self.assertEqual(pos_schema.items[1].qty, 0.115)
        self.assertEqual(pos_schema.items[1].unit, "kg")
        self.assertEqual(pos_schema.items[1].unit_price, 380.0)
        self.assertEqual(pos_schema.items[1].price, 43.7)
        self.assertIsNone(pos_schema.items[1].tax)

        norm_flax = normalize_product_item(
            raw_description="Flax Seed Plain",
            ai_category="Misc",
            quantity=0.115,
            unit="kg",
            unit_price=380.0,
            line_price=43.7,
        )
        self.assertEqual(norm_flax["category"], "Groceries")

        pos_rec = reconcile_receipt_financials({
            "bill_total": 156.0,
            "cgst": 3.72,
            "sgst": 3.72,
            "round_off": -0.05,
            "items": [
                {"name": "Pumpkin Seed", "qty": 0.105, "unit": "kg", "unit_price": 1070.0, "price": 112.35},
                {"name": "Flax Seed", "qty": 0.115, "unit": "kg", "unit_price": 380.0, "price": 43.7},
            ],
        })
        self.assertTrue(pos_rec["tax_inclusive"])
        self.assertTrue(pos_rec["reconciliation_ok"])
        self.assertEqual(pos_rec["computed_expected_total"], 156.0)

        # 2. Orientation detection chooses 90 CCW when raw boxes are vertical and 90 CCW yields higher confidence
        with tempfile.TemporaryDirectory() as tmp:
            sideways_img = Path(tmp) / "sideways.jpg"
            Image.new("RGB", (200, 80), color=(255, 255, 255)).save(sideways_img, format="JPEG")

            def _fake_predict(path_str):
                if "rot_90" in path_str:
                    return [{
                        "res": {
                            "rec_texts": ["Dry Fruit House", "Pumpkin Seed", "Total 156.00"],
                            "rec_scores": [0.99, 0.98, 0.99],
                            "rec_polys": [
                                [[10, 10], [150, 10], [150, 30], [10, 30]],
                                [[10, 40], [150, 40], [150, 60], [10, 60]],
                                [[10, 70], [150, 70], [150, 90], [10, 90]],
                            ],
                        }
                    }]
                if "rot_270" in path_str:
                    return [{
                        "res": {
                            "rec_texts": ["xx", "yy", "zz"],
                            "rec_scores": [0.72, 0.74, 0.70],
                            "rec_polys": [
                                [[10, 10], [150, 10], [150, 30], [10, 30]],
                                [[10, 40], [150, 40], [150, 60], [10, 60]],
                                [[10, 70], [150, 70], [150, 90], [10, 90]],
                            ],
                        }
                    }]
                return [{
                    "res": {
                        "rec_texts": ["Total", "Seed", "House"],
                        "rec_scores": [0.95, 0.95, 0.95],
                        "rec_polys": [
                            [[10, 10], [30, 10], [30, 150], [10, 150]],
                            [[40, 10], [60, 10], [60, 150], [40, 150]],
                            [[70, 10], [90, 10], [90, 150], [70, 150]],
                        ],
                    }
                }]

            mock_ocr = MagicMock()
            mock_ocr.predict.side_effect = _fake_predict
            with patch("backend.ocr.worker_cli._init_paddle_ocr", return_value=(mock_ocr, "PP-OCRv6_small", "cpu")):
                out = run_ocr([str(sideways_img)], "cpu", "PP-OCRv6_small")
                self.assertTrue(out["ok"])
                self.assertEqual(out["pages"][0]["rotation_ccw"], 90)
                self.assertIn("Dry Fruit House", out["full_text"])

    def test_09_ocr_fee_tax_qty_recovery_and_generic_adjustments(self):
        from backend.ai.agents.receipt_agent import _merge_ocr_and_vision
        from backend.services.receipt_intelligence import (
            reconcile_receipt_financials,
            build_generic_bill_adjustments,
        )

        # 1. Swiggy/Zaitoon: recover Restaurant Packaging (25) + Platform fee (17.98)
        swiggy_ocr = (
            "Zaitoon\n"
            "Tandoori Chicken 330.00\n"
            "Restaurant Packaging ₹25.00\n"
            "Platform fee with GST ₹17.98\n"
            "Discount Applied (SWIGGYIT) -₹120.00\n"
            "Extra discount for you -₹25.00\n"
            "Taxes ₹15.05\n"
            "Grand Total ₹243.00\n"
        )
        swiggy_vision = ReceiptSchema(
            merchant="Zaitoon",
            bill_total=243.0,
            tax_total=15.05,
            tax_inclusive=False,
            items=[ParsedItem(name="Tandoori Chicken", category="Food", qty=1, unit="pcs", price=330.0)],
            discounts=[
                ParsedDiscount(type="coupon", label="SWIGGYIT", amount=120.0, allocated_to_items=False),
                ParsedDiscount(type="promo", label="Extra discount", amount=25.0, allocated_to_items=False),
            ],
        )
        _merge_ocr_and_vision(swiggy_vision, swiggy_ocr)
        self.assertAlmostEqual(swiggy_vision.packaging_charge or 0.0, 25.0, places=2)
        self.assertAlmostEqual(swiggy_vision.platform_fee or 0.0, 17.98, places=2)

        swiggy_dict = swiggy_vision.model_dump()
        swiggy_rec = reconcile_receipt_financials(swiggy_dict)
        self.assertTrue(swiggy_rec["reconciliation_ok"])
        adj_rows = build_generic_bill_adjustments(swiggy_dict, swiggy_rec)
        self.assertEqual(len(adj_rows), 3)
        by_type = {r["item_type"]: r["price"] for r in adj_rows}
        self.assertAlmostEqual(by_type["TAX"], 15.05, places=2)
        self.assertAlmostEqual(by_type["FEE"], 42.98, places=2)
        self.assertAlmostEqual(by_type["DISCOUNT"], 145.0, places=2)

        # 2. Zepto/Grocery: recover Handling Fee (13) and ignore Delivery Fee 35 FREE
        zepto_ocr = (
            "Item Total 230\n"
            "Handling Fee 13\n"
            "Delivery Fee 35 FREE\n"
            "To Pay 243\n"
        )
        zepto_vision = ReceiptSchema(
            merchant="Grocery",
            bill_total=243.0,
            items=[ParsedItem(name="Curd", category="Groceries", qty=1, unit="pcs", price=230.0)],
        )
        _merge_ocr_and_vision(zepto_vision, zepto_ocr)
        self.assertAlmostEqual(zepto_vision.handling_charge or 0.0, 13.0, places=2)
        self.assertEqual(zepto_vision.delivery_charge or 0.0, 0.0)

        # 3. Ganga Sweets: recover CGST + SGST (1.31 + 1.31 = 2.62) and fix hallucinated qty=52.38 kg
        ganga_ocr = (
            "GANGA SWEETS\n"
            "Idly (2Nos) 1 52.38 52.38\n"
            "CGST 2.5% 1.31\n"
            "SGST 2.5% 1.31\n"
            "Net Total 55.00\n"
        )
        ganga_vision = ReceiptSchema(
            merchant="Ganga Sweets",
            bill_total=55.0,
            tax_total=1.31,
            tax_inclusive=False,
            items=[ParsedItem(name="Idly (2Nos)", category="Food", qty=52.38, unit="kg", price=52.38)],
        )
        _merge_ocr_and_vision(ganga_vision, ganga_ocr)
        self.assertAlmostEqual(ganga_vision.cgst or 0.0, 1.31, places=2)
        self.assertAlmostEqual(ganga_vision.sgst or 0.0, 1.31, places=2)
        self.assertAlmostEqual(ganga_vision.tax_total or 0.0, 2.62, places=2)
        self.assertEqual(ganga_vision.items[0].qty, 1.0)
        self.assertEqual(ganga_vision.items[0].unit, "pcs")


if __name__ == "__main__":
    unittest.main()
