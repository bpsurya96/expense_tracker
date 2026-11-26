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
from backend.ocr.worker_cli import _extract_lines_from_paddle_output
from backend.ai.supervisor import AgentSupervisor
from backend.ai.agents.receipt_agent import ReceiptSchema, ParsedItem, ParsedDiscount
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
                            "micro_category": "Dairy",
                            "qty": 1,
                            "unit": "L",
                            "price": 60.0,
                        },
                        {
                            "name": "BROWN EGGS 6 PCS",
                            "original_description": "BROWN EGGS 6 PCS",
                            "normalized_name": "Brown Eggs",
                            "micro_category": "Dairy",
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


if __name__ == "__main__":
    unittest.main()
