"""
Comprehensive Stabilisation & Regression Test Suite
Covers Phases 1 through 7:
- AI Agent Contracts & SyncWorker pipeline (SMS, Receipt, Fallbacks, Mismatch, Line Items, Cleanup)
- Backup Safety, Multi-Table Verification, Missing Receipts, & Honest Status
- Idempotent Approvals/Rejections & SQLite-Sheets Monotonic Reconciliation
- Database Config Consistency (EXPENSE_DB_PATH <-> DATABASE_URL)
- CSV Export (>100 rows, escaping, formula injection protection), Line-Item Search & Pagination
- Persistent Settings & Secret Redaction
- Security (Read-only SQL authorizer, CORS, Loopback default, API token auth, URL validation)
"""

import csv
import io
import os
import sys
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from config import resolve_database_config
from database.connection import get_db_connection, init_db
from database.repositories.transaction_repository import TransactionRepository as LegacyTxnRepo
from backend.core.database import Base, engine, SessionLocal
from backend.core.config import settings
from backend.models.models import Transaction, BillItem, MonthlyBudget, AppSetting, SyncLog
from backend.ai.supervisor import AgentSupervisor
from backend.ai.agents.categorisation_agent import CategorisationSchema
from backend.ai.agents.receipt_agent import ReceiptSchema, ParsedItem
from backend.ai.tools.readonly_sql_tool import ReadOnlySQLTool
from backend.services.approval_service import ApprovalService
from backend.services.transaction_service import TransactionService
from backend.services.backup_service import BackupDomainService
from backend.workers.sync_worker import SyncWorker
from services.monthly_backup_service import MonthlyBackupService
from services.sync_service import SyncService
from services.google_sheets_service import INBOX_HEADERS, APPROVED_HEADERS
from backend.main import app


def _make_isolated_session(db_path: str):
    """Create an isolated SQLAlchemy engine/session bound to a temporary SQLite file."""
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


class TestAIIntegrationContracts(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test_ai_contracts.db")
        init_db(self.db_path)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_01_sms_categorisation_contract_with_mocked_adapter(self):
        mock_adapter = MagicMock()
        mock_adapter.chat_structured.return_value = {
            "ok": True,
            "structured": CategorisationSchema(
                merchant="Zepto Pvt Ltd",
                category="Groceries",
                is_spend=True,
                summary="Grocery delivery via UPI",
                confidence=0.94,
            ),
            "model": "qwen3.5:4b",
        }
        supervisor = AgentSupervisor(model_adapter=mock_adapter)
        res = supervisor.categorize_sms(
            sms_text="Rs 450 debited via UPI to ZEPTO",
            amount=450.0,
            user_note="milk and bread",
        )

        self.assertTrue(res["ok"])
        self.assertIsNone(res["error"])
        self.assertEqual(res["model_used"], "qwen3.5:4b")
        self.assertAlmostEqual(res["confidence"], 0.94)
        self.assertEqual(res["data"]["merchant"], "Zepto")
        self.assertEqual(res["data"]["category"], "Groceries")
        self.assertTrue(res["data"]["is_spend"])
        self.assertIsNone(res["data"]["bill_total"])
        self.assertEqual(res["data"]["items"], [])

        # Confirm prompt actually received SMS text, amount, and user note
        sent_prompt = mock_adapter.chat_structured.call_args.kwargs["messages"][0]["content"]
        self.assertIn("Rs 450 debited via UPI to ZEPTO", sent_prompt)
        self.assertIn("450.0", sent_prompt)
        self.assertIn("milk and bread", sent_prompt)

    def test_02_receipt_processing_with_image_path_and_temp_bytes_cleanup(self):
        mock_adapter = MagicMock()
        mock_adapter.chat_structured.return_value = {
            "ok": True,
            "structured": ReceiptSchema(
                merchant="Blinkit",
                bill_total=320.0,
                category="Groceries",
                summary="Milk and veggies",
                is_spend=True,
                confidence=0.91,
                items=[
                    ParsedItem(name="Amul Milk 500ml", category="Dairy", qty=2, unit="pack", price=56.0),
                    ParsedItem(name="Tomatoes 1kg", category="Fruits & Veg", qty=1, unit="kg", price=60.0),
                ],
            ),
            "model": "qwen3.5:4b",
        }
        supervisor = AgentSupervisor(model_adapter=mock_adapter)

        # Case A: Direct image path
        img_file = Path(self.temp_dir.name) / "bill.jpg"
        img_file.write_bytes(b"\xff\xd8\xff\xe0fakejpeg")
        res = supervisor.process_receipt(image_path=str(img_file), user_note="evening groceries", sms_amount=320.0)
        self.assertTrue(res["ok"])
        self.assertEqual(res["data"]["merchant"], "Blinkit")
        self.assertEqual(res["data"]["bill_total"], 320.0)
        self.assertEqual(len(res["data"]["items"]), 2)
        self.assertEqual(mock_adapter.chat_structured.call_args.kwargs["images"], [str(img_file)])

        # Case B: Raw image_bytes -> temp file created, passed as path, and cleaned up
        captured_paths = []

        def capture_call(**kwargs):
            p = kwargs["images"][0]
            captured_paths.append(p)
            self.assertTrue(os.path.exists(p))
            return mock_adapter.chat_structured.return_value

        mock_adapter.chat_structured.side_effect = capture_call
        res_bytes = supervisor.process_receipt(image_bytes=b"fake_bytes", filename="r.png")
        self.assertTrue(res_bytes["ok"])
        self.assertEqual(len(captured_paths), 1)
        self.assertFalse(os.path.exists(captured_paths[0]), "Temporary receipt image must be deleted after execution")

    def test_03_unreadable_receipt_failure_does_not_fabricate_amount(self):
        mock_adapter = MagicMock()
        mock_adapter.chat_structured.return_value = {
            "ok": False,
            "error": "Vision model timeout",
            "model": "qwen3.5:4b",
        }
        supervisor = AgentSupervisor(model_adapter=mock_adapter)
        img_file = Path(self.temp_dir.name) / "blurry.jpg"
        img_file.write_bytes(b"blurry")

        res = supervisor.process_receipt(image_path=str(img_file), sms_amount=999.0)
        self.assertFalse(res["ok"])
        self.assertIsNone(res["data"])
        self.assertIn("timeout", res["error"].lower())

    def test_04_sync_worker_end_to_end_sms_receipt_mismatch_rules_and_protection(self):
        conn = get_db_connection(self.db_path)
        conn.execute(
            "INSERT INTO category_rules (keyword_or_vpa, default_category, auto_ignore, enabled, created_at, updated_at) "
            "VALUES ('metro', 'Travel', 0, 1, '2026-11-01T00:00:00Z', '2026-11-01T00:00:00Z')"
        )
        # Pre-seed an already APPROVED transaction that must NOT be overwritten
        repo = LegacyTxnRepo(conn)
        repo.upsert({
            "txn_id": "tx_already_ok",
            "sms_timestamp": "2026-11-10T10:00:00+05:30",
            "transaction_date": "2026-11-10",
            "sms_amount": 500.0,
            "final_amount": 480.0,
            "merchant": "User Edited Merchant",
            "category": "Food",
            "status": "APPROVED",
            "is_spend": 1,
            "month_key": "2026-11",
        })
        conn.commit()
        conn.close()

        worker = SyncWorker(self.db_path)
        mock_adapter = MagicMock()
        mock_adapter.chat_structured.return_value = {
            "ok": True,
            "structured": ReceiptSchema(
                merchant="Zepto",
                bill_total=520.0,  # Mismatch vs SMS 500.0
                category="Groceries",
                summary="Zepto grocery order",
                is_spend=True,
                confidence=0.92,
                items=[ParsedItem(name="Paneer 200g", category="Dairy", qty=1, unit="pack", price=95.0)],
            ),
            "model": "qwen3.5:4b",
        }
        worker.supervisor = AgentSupervisor(model_adapter=mock_adapter)

        # Mock Sheet & Drive
        mock_wb = MagicMock()
        mock_wb.id = "sheet_1"
        mock_ws = MagicMock()
        mock_ws.get_all_values.return_value = [
            INBOX_HEADERS,
            ["tx_already_ok", "2026-11-10T10:00:00+05:30", "SMS", "UPI", "500", "", "", "", "", "", "", "", "", "", "", "READY_FOR_AI", "", "", ""],
            ["tx_rule", "2026-11-11T10:00:00+05:30", "Paid Rs 40 to Delhi Metro", "UPI", "40", "", "", "", "", "", "", "", "", "", "", "READY_FOR_AI", "", "", ""],
            ["tx_bill", "2026-11-12T10:00:00+05:30", "Paid Rs 500 to Zepto", "UPI", "500", "", "", "drive_f1", "https://drive.google.com/file/d/drive_f1", "", "", "", "", "", "", "READY_FOR_AI", "", "", ""],
        ]
        mock_drive = MagicMock()

        tmp_downloaded = Path(self.temp_dir.name) / "dl_bill.jpg"
        tmp_downloaded.write_bytes(b"imgdata")

        with patch.object(worker, "get_clients", return_value=(mock_wb, mock_drive)), \
             patch.object(worker, "download_and_resize_bill", return_value=str(tmp_downloaded)), \
             patch.object(worker, "archive_bill_in_drive"), \
             patch("services.google_sheets_service.GoogleSheetsService.get_inbox_sheet", return_value=mock_ws), \
             patch("requests.post"):
            worker.process_queue_once()

        # Verify temp file cleaned up by SyncWorker finally block
        self.assertFalse(tmp_downloaded.exists())

        conn2 = get_db_connection(self.db_path)
        repo2 = LegacyTxnRepo(conn2)

        # 1. Approved txn must remain untouched
        t_ok = repo2.get_by_id("tx_already_ok")
        self.assertEqual(t_ok["status"], "APPROVED")
        self.assertEqual(t_ok["merchant"], "User Edited Merchant")
        self.assertEqual(t_ok["final_amount"], 480.0)

        # 2. Rule engine worked without Ollama
        t_rule = repo2.get_by_id("tx_rule")
        self.assertEqual(t_rule["category"], "Travel")
        self.assertEqual(t_rule["status"], "PENDING_APPROVAL")

        # 3. Receipt mismatch detected & bill_items persisted
        t_bill = repo2.get_by_id("tx_bill")
        self.assertEqual(t_bill["merchant"], "Zepto")
        self.assertEqual(t_bill["bill_amount"], 520.0)
        self.assertEqual(t_bill["parse_check"], "MISMATCH")
        cur = conn2.cursor()
        cur.execute("SELECT item_name, line_price FROM bill_items WHERE txn_id = 'tx_bill'")
        items = cur.fetchall()
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["item_name"], "Paneer 200g")
        self.assertEqual(items[0]["line_price"], 95.0)
        conn2.close()


class TestBackupSafeguards(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test_backup_safe.db")
        init_db(self.db_path)
        conn = get_db_connection(self.db_path)
        repo = LegacyTxnRepo(conn)
        repo.upsert({
            "txn_id": "tx_b1",
            "transaction_date": "2026-11-10",
            "sms_amount": 300.0,
            "final_amount": 300.0,
            "merchant": "Swiggy",
            "category": "Food",
            "bill_file_id": "missing_drive_file_1",
            "status": "APPROVED",
            "is_spend": 1,
            "month_key": "2026-11",
        })
        conn.close()

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_01_create_monthly_backup_safe_never_clears_sheets_and_reports_partial_on_missing_cloud(self):
        svc = MonthlyBackupService(db_path=self.db_path, service_account_file="nonexistent_sa.json")
        svc.backups_dir = Path(self.temp_dir.name) / "backups"
        svc.backups_dir.mkdir(parents=True, exist_ok=True)
        svc.lock_file = Path(self.temp_dir.name) / "backup.lock"
        svc.clear_operational_sheets = MagicMock()

        res = svc.create_monthly_backup_safe("2026-11", upload_drive=True)
        svc.close()

        # Never clears operational sheets
        svc.clear_operational_sheets.assert_not_called()
        # Local SQLite backup & integrity succeeded
        self.assertTrue(res["local_backup_ok"])
        self.assertTrue(res["db_integrity_verified"])
        self.assertTrue(res["sqlite_backup"]["table_counts_match"])
        self.assertTrue(res["sqlite_backup"]["checksum_verified"])
        # Cloud & missing receipt reported honestly as PARTIAL
        self.assertFalse(res["ok"])
        self.assertEqual(res["status"], "PARTIAL")
        self.assertFalse(res["drive_backup_ok"])
        self.assertEqual(res["missing_receipts_count"], 1)

    def test_02_missing_receipt_prevents_sheet_clearing_even_when_clear_requested(self):
        svc = MonthlyBackupService(db_path=self.db_path, service_account_file="nonexistent_sa.json")
        svc.backups_dir = Path(self.temp_dir.name) / "backups"
        svc.backups_dir.mkdir(parents=True, exist_ok=True)
        svc.lock_file = Path(self.temp_dir.name) / "backup.lock"
        svc.backup_spreadsheet = MagicMock(return_value={
            "ok": True,
            "drive_ok": True,
            "approved_rows_copied": 2,
            "inbox_rows_copied": 2,
        })
        svc.clear_operational_sheets = MagicMock()

        res = svc.run_full_monthly_backup("2026-11", clear_sheets=True, upload_to_drive=False)
        svc.close()

        self.assertFalse(res["ok"])
        self.assertEqual(res["missing_receipts_count"], 1)
        svc.clear_operational_sheets.assert_not_called()

    def test_03_backup_domain_status_is_honest_not_hardcoded(self):
        domain = BackupDomainService(db_path=self.db_path, service_account_file="nonexistent_sa.json")
        domain.backups_dir = Path(self.temp_dir.name) / "backups"

        initial_status = domain.get_backup_status()
        self.assertEqual(initial_status["status"], "Pending First Backup")
        self.assertEqual(initial_status["last_execution_status"], "NEVER")

        # Run a safe backup with missing drive credentials -> status must reflect Partial Backup
        svc = MonthlyBackupService(db_path=self.db_path, service_account_file="nonexistent_sa.json")
        svc.backups_dir = domain.backups_dir
        svc.lock_file = Path(self.temp_dir.name) / "backup.lock"
        svc.create_monthly_backup_safe("2026-11", upload_drive=True)
        svc.close()

        after_status = domain.get_backup_status()
        self.assertEqual(after_status["last_execution_status"], "PARTIAL")
        self.assertEqual(after_status["status"], "Partial Backup")
        self.assertEqual(after_status["local_backup_status"], "Completed")
        self.assertEqual(after_status["db_integrity_status"], "Verified")
        self.assertEqual(after_status["drive_backup_status"], "Incomplete / Failed")
        self.assertEqual(after_status["missing_receipts_count"], 1)

    def test_04_apps_script_relay_uploads_db_and_zip_using_user_quota(self):
        svc = MonthlyBackupService(db_path=self.db_path, service_account_file="nonexistent_sa.json")
        svc.backups_dir = Path(self.temp_dir.name) / "backups"
        svc.backups_dir.mkdir(parents=True, exist_ok=True)
        svc.lock_file = Path(self.temp_dir.name) / "backup.lock"

        # Remove bill_file_id so bills zip has 0 missing bills
        conn = get_db_connection(self.db_path)
        conn.execute("UPDATE transactions SET bill_file_id = NULL")
        conn.commit()
        conn.close()

        mock_resp = MagicMock()
        mock_resp.json.return_value = {
            "ok": True,
            "file_id": "relay_file_id_1",
            "web_view_link": "https://drive.google.com/file/d/relay_file_id_1/view",
            "verified": True,
        }

        with patch("services.monthly_backup_service.APPS_SCRIPT_URL", "https://script.google.com/macros/s/mock/exec"), \
             patch("services.monthly_backup_service.SMS_SECRET", "mock_secret"), \
             patch("services.monthly_backup_service.requests.post", return_value=mock_resp) as mock_post:
            db_res = svc.backup_sqlite_database("2026-11", upload_to_drive=True)
            zip_res = svc.backup_monthly_bills("2026-11", upload_to_drive=True)

        svc.close()
        self.assertTrue(db_res["ok"])
        self.assertTrue(db_res["drive_ok"])
        self.assertEqual(db_res["drive_file_id"], "relay_file_id_1")
        self.assertTrue(zip_res["ok"])
        self.assertTrue(zip_res["drive_ok"])
        self.assertEqual(zip_res["drive_file_id"], "relay_file_id_1")
        self.assertEqual(mock_post.call_count, 2)
        for call in mock_post.call_args_list:
            self.assertEqual(call.kwargs["json"]["action"], "upload_backup_file")


class TestApprovalAndSyncConsistency(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test_sync_consistency.db")
        self.engine, self.Session = _make_isolated_session(self.db_path)

    def tearDown(self):
        self.engine.dispose()
        self.temp_dir.cleanup()

    def _seed_pending(self, txn_id: str, amt: float = 250.0):
        db = self.Session()
        db.add(Transaction(
            txn_id=txn_id,
            sms_timestamp="2026-11-20T10:00:00+05:30",
            transaction_date="2026-11-20",
            sms_amount=amt,
            merchant="Swiggy",
            category="Food",
            payment_mode="UPI",
            status="PENDING_APPROVAL",
            is_spend=1,
            month_key="2026-11",
        ))
        db.commit()
        db.close()

    def test_01_idempotent_approval_updates_inbox_and_avoids_duplicate_approved_rows(self):
        self._seed_pending("tx_app_1", 350.0)

        mock_inbox_ws = MagicMock()
        mock_inbox_ws.get_all_values.return_value = [
            INBOX_HEADERS,
            ["tx_app_1", "2026-11-20T10:00:00+05:30", "SMS", "UPI", "350", "", "", "", "", "Swiggy", "", "Food", "", "TRUE", "OK", "PENDING_APPROVAL", "", "", ""],
        ]
        approved_rows = [list(APPROVED_HEADERS)]
        mock_approved_ws = MagicMock()
        mock_approved_ws.get_all_values.side_effect = lambda: list(approved_rows)
        mock_approved_ws.append_row.side_effect = lambda row: approved_rows.append(row)

        mock_sheets_svc = MagicMock()
        mock_sheets_svc.get_spreadsheet.return_value = MagicMock()
        mock_sheets_svc.get_inbox_sheet.return_value = mock_inbox_ws
        mock_sheets_svc.get_approved_sheet.return_value = mock_approved_ws

        db = self.Session()
        svc = ApprovalService(db)
        with patch("backend.services.approval_service.settings.SHEET_ID", "mock_sheet"), \
             patch("os.path.exists", return_value=True), \
             patch("services.google_sheets_service.GoogleSheetsService", return_value=mock_sheets_svc):
            res1 = svc.approve_transaction("tx_app_1", category="Food", merchant="Swiggy", final_amount=350.0)
            res2 = svc.approve_transaction("tx_app_1", category="Food", merchant="Swiggy", final_amount=350.0)
        db.close()

        self.assertFalse(res1["already_approved"])
        self.assertTrue(res2["already_approved"])
        # Approved sheet must only have header + 1 data row (NO duplicate!)
        self.assertEqual(len(approved_rows), 2)
        mock_inbox_ws.update.assert_called()

    def test_02_rejection_updates_sqlite_and_sheets_and_survives_stale_sheet_sync(self):
        self._seed_pending("tx_ign_1", 1000.0)
        mock_inbox_ws = MagicMock()
        mock_inbox_ws.get_all_values.return_value = [
            INBOX_HEADERS,
            ["tx_ign_1", "2026-11-20T10:00:00+05:30", "CC Bill", "UPI", "1000", "", "", "", "", "HDFC", "", "Misc", "", "TRUE", "OK", "PENDING_APPROVAL", "", "", ""],
        ]
        mock_sheets_svc = MagicMock()
        mock_sheets_svc.get_spreadsheet.return_value = MagicMock()
        mock_sheets_svc.get_inbox_sheet.return_value = mock_inbox_ws

        db = self.Session()
        svc = ApprovalService(db)
        with patch("backend.services.approval_service.settings.SHEET_ID", "mock_sheet"), \
             patch("os.path.exists", return_value=True), \
             patch("services.google_sheets_service.GoogleSheetsService", return_value=mock_sheets_svc):
            rej1 = svc.reject_transaction("tx_ign_1", "Credit card payment")
            rej2 = svc.reject_transaction("tx_ign_1", "Credit card payment")
        db.close()

        self.assertEqual(rej1["status"], "IGNORED")
        self.assertTrue(rej2["already_ignored"])
        mock_inbox_ws.update.assert_called()

        # Simulate stale Google Sheet still saying PENDING_APPROVAL during later sync
        stale_wb = MagicMock()
        stale_wb.id = "mock_sheet"
        stale_ws = MagicMock()
        stale_ws.get_all_values.return_value = [
            INBOX_HEADERS,
            ["tx_ign_1", "2026-11-20T10:00:00+05:30", "CC Bill", "UPI", "1000", "", "", "", "", "HDFC", "", "Misc", "", "TRUE", "OK", "PENDING_APPROVAL", "", "", ""],
        ]

        sync_svc = SyncService(self.db_path)
        sync_svc.sheets_svc = MagicMock()
        sync_svc.sheets_svc.get_inbox_sheet.return_value = stale_ws
        items_needing_ai = sync_svc.sync_inbox_from_sheet(stale_wb)
        sync_svc.close()

        self.assertEqual(items_needing_ai, [])
        conn = get_db_connection(self.db_path)
        row = LegacyTxnRepo(conn).get_by_id("tx_ign_1")
        conn.close()
        self.assertEqual(row["status"], "IGNORED")
        self.assertEqual(row["is_spend"], 0)

    def test_03_google_api_failure_retains_sqlite_approval_and_logs_retryable_sync_failure(self):
        self._seed_pending("tx_fail_sync", 210.0)
        mock_sheets_svc = MagicMock()
        mock_sheets_svc.get_spreadsheet.side_effect = RuntimeError("Google 503 unavailable")

        db = self.Session()
        svc = ApprovalService(db)
        with patch("backend.services.approval_service.settings.SHEET_ID", "mock_sheet"), \
             patch("os.path.exists", return_value=True), \
             patch("services.google_sheets_service.GoogleSheetsService", return_value=mock_sheets_svc):
            res = svc.approve_transaction("tx_fail_sync")

        txn = db.query(Transaction).filter(Transaction.txn_id == "tx_fail_sync").first()
        sync_log = db.query(SyncLog).filter(SyncLog.txn_id == "tx_fail_sync").first()
        db.close()

        self.assertEqual(txn.status, "APPROVED")
        self.assertEqual(res["sync_status"], "FAILED")
        self.assertIsNotNone(sync_log)
        self.assertEqual(sync_log.status, "FAILED")
        self.assertIn("503", sync_log.error_message)


class TestDatabaseConfigConsistency(unittest.TestCase):
    def test_01_custom_expense_db_path_propagates_to_database_url(self):
        custom_path = "/tmp/custom_expense_dir/my_finances.db"
        db_path, db_url = resolve_database_config(
            REPO_ROOT,
            environ={"EXPENSE_DB_PATH": custom_path},
        )
        self.assertEqual(db_path, custom_path)
        self.assertEqual(db_url, f"sqlite:///{Path(custom_path).resolve().as_posix()}")

    def test_02_explicit_database_url_is_respected_and_derives_db_path(self):
        explicit_url = "sqlite:////tmp/explicit_override/ledger.db"
        db_path, db_url = resolve_database_config(
            REPO_ROOT,
            environ={"DATABASE_URL": explicit_url},
        )
        self.assertEqual(db_url, explicit_url)
        self.assertEqual(db_path, "/tmp/explicit_override/ledger.db")

    def test_03_default_resolution_matches_between_layers_and_enables_wal(self):
        self.assertEqual(
            Path(settings.DB_PATH).resolve(),
            Path(resolve_database_config(REPO_ROOT, environ={})[0]).resolve(),
        )
        conn = get_db_connection(settings.DB_PATH)
        mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
        fk = conn.execute("PRAGMA foreign_keys;").fetchone()[0]
        conn.close()
        self.assertEqual(mode.lower(), "wal")
        self.assertEqual(fk, 1)


class TestAPIsAndSecurity(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test_api_sec.db")
        self.engine, self.Session = _make_isolated_session(self.db_path)

        def override_get_db():
            db = self.Session()
            try:
                yield db
            finally:
                db.close()

        self.prev_overrides = dict(app.dependency_overrides)
        from backend.core.database import get_db
        app.dependency_overrides[get_db] = override_get_db
        self.client = TestClient(app)

    def tearDown(self):
        app.dependency_overrides = self.prev_overrides
        self.engine.dispose()
        self.temp_dir.cleanup()

    def test_01_csv_export_handles_over_100_rows_escaping_and_formula_injection(self):
        db = self.Session()
        for i in range(125):
            db.add(Transaction(
                txn_id=f"tx_csv_{i:03d}",
                transaction_date="2026-11-15",
                sms_amount=10.0 + i,
                final_amount=10.0 + i,
                merchant='=HYPERLINK("http://evil")' if i == 0 else ('Cafe, "Central"\nLine2' if i == 1 else f"Merchant {i}"),
                category="Food",
                payment_mode="UPI",
                description="+cmd|' /C calc'!A0" if i == 2 else "Normal note",
                status="APPROVED",
                is_spend=1,
                month_key="2026-11",
                created_at=f"2026-11-15T10:00:{i%60:02d}Z",
            ))
        # Pending & ignored must NOT appear in default APPROVED export
        db.add(Transaction(
            txn_id="tx_pending_excluded",
            transaction_date="2026-11-15",
            sms_amount=999.0,
            final_amount=999.0,
            merchant="PendingShop",
            category="Misc",
            status="PENDING_APPROVAL",
            is_spend=1,
            month_key="2026-11",
        ))
        db.commit()
        db.close()

        resp = self.client.get("/api/v1/transactions/export?month=2026-11")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("text/csv", resp.headers.get("content-type", ""))

        rows = list(csv.reader(io.StringIO(resp.text)))
        # Header + 125 approved rows (no 100 cap, no pending row, no duplicates)
        self.assertEqual(len(rows), 126)
        ids = [r[0] for r in rows[1:]]
        self.assertEqual(len(set(ids)), 125)
        self.assertNotIn("tx_pending_excluded", ids)

        by_id = {r[0]: r for r in rows[1:]}
        self.assertTrue(by_id["tx_csv_000"][3].startswith("'="))
        self.assertEqual(by_id["tx_csv_001"][3], 'Cafe, "Central"\nLine2')
        self.assertTrue(by_id["tx_csv_002"][7].startswith("'+"))

    def test_02_expenses_default_approved_and_support_line_item_search(self):
        db = self.Session()
        db.add(Transaction(
            txn_id="tx_exp_app",
            transaction_date="2026-11-14",
            sms_amount=120.0,
            final_amount=120.0,
            merchant="Zepto",
            category="Groceries",
            status="APPROVED",
            is_spend=1,
            month_key="2026-11",
        ))
        db.add(Transaction(
            txn_id="tx_exp_pend",
            transaction_date="2026-11-14",
            sms_amount=500.0,
            final_amount=500.0,
            merchant="PendingStore",
            category="Shopping",
            status="PENDING_APPROVAL",
            is_spend=1,
            month_key="2026-11",
        ))
        db.add(BillItem(
            item_id="itm_milk_1",
            txn_id="tx_exp_app",
            item_name="Amul Taaza Milk 500ml",
            category="Groceries",
            quantity=2,
            unit="pack",
            line_price=56.0,
        ))
        db.commit()
        db.close()

        # Default list only returns APPROVED
        res_default = self.client.get("/api/v1/transactions").json()
        self.assertEqual(res_default["total"], 1)
        self.assertEqual(res_default["items"][0]["txn_id"], "tx_exp_app")
        self.assertEqual(res_default["total_amount"], 120.0)

        # Search by receipt line-item name ("Taaza Milk") finds parent transaction
        res_search = self.client.get("/api/v1/transactions?search=Taaza%20Milk").json()
        self.assertEqual(res_search["total"], 1)
        self.assertEqual(res_search["items"][0]["txn_id"], "tx_exp_app")

    def test_03_settings_persistence_and_no_secret_exposure(self):
        put_res = self.client.put("/api/v1/settings", json={"currency": "$", "ollama_model": "qwen2.5:7b"})
        self.assertEqual(put_res.status_code, 200)
        self.assertEqual(put_res.json()["settings"]["currency"], "$")
        self.assertEqual(put_res.json()["settings"]["ollama_model"], "qwen2.5:7b")

        get_res = self.client.get("/api/v1/settings")
        self.assertEqual(get_res.status_code, 200)
        body_text = get_res.text
        data = get_res.json()
        self.assertEqual(data["currency"], "$")
        self.assertEqual(data["ollama_model"], "qwen2.5:7b")

        # Must never expose secrets
        for forbidden_key in ("sms_secret", "telegram_bot_token", "service_account", "apps_script_url"):
            self.assertNotIn(forbidden_key, body_text.lower())

        # Restore currency to ₹
        self.client.put("/api/v1/settings", json={"currency": "₹", "ollama_model": "qwen3.5:4b"})

    def test_04_security_cors_readonly_sql_url_validation_and_token_auth(self):
        # 1. No wildcard CORS
        self.assertNotIn("*", settings.CORS_ORIGINS)
        self.assertEqual(settings.APP_HOST, "127.0.0.1")

        # 2. ReadOnlySQLTool blocks mutations and unauthorized tables (including app_settings)
        sql_tool = ReadOnlySQLTool(db_path=self.db_path)
        self.assertFalse(sql_tool.execute("SELECT * FROM app_settings")["ok"])
        self.assertFalse(sql_tool.execute("WITH x AS (SELECT 1) DELETE FROM transactions")["ok"])

        # 3. Rejects javascript: XSS bill_link
        bad_txn = self.client.post("/api/v1/transactions", json={
            "merchant": "Test",
            "amount": 50.0,
            "bill_link": "javascript:alert(1)",
        })
        self.assertEqual(bad_txn.status_code, 422)

        # 4. Token authentication enforced when APP_API_TOKEN is configured
        with patch.object(settings, "APP_API_TOKEN", "top-secret-token"):
            unauth = self.client.get("/api/v1/transactions")
            self.assertEqual(unauth.status_code, 401)
            health = self.client.get("/api/health")
            self.assertEqual(health.status_code, 200)
            authed = self.client.get(
                "/api/v1/transactions",
                headers={"Authorization": "Bearer top-secret-token"},
            )
            self.assertEqual(authed.status_code, 200)


if __name__ == "__main__":
    unittest.main()
