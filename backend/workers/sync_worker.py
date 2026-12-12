"""
Expense Tracker — Modernized Sync & AI Processing Worker
Wraps Google Sheets polling, Google Drive receipt filing, and delegates
AI extraction to the modular Multi-Agent AI Supervisor.

Maintains 100% backward compatibility with Android MacroDroid SMS webhook,
Telegram inline keyboard callbacks, and Two-Tab Google Sheets.
"""

import io
import os
import sys
import time
import tempfile
from datetime import datetime, timezone
from typing import List, Dict, Any
from pathlib import Path

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import gspread
import requests
from PIL import Image, ImageOps
from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload

from config import (
    SERVICE_ACCOUNT_FILE,
    BILLS_ROOT_FOLDER_ID,
    APPS_SCRIPT_URL,
    SMS_SECRET,
    POLL_INTERVAL_SECONDS,
    DB_PATH
)
from backend.core.config import settings, sync_settings_from_db
from database.connection import get_db_connection, init_db
from database.repositories.transaction_repository import TransactionRepository
from database.repositories.bill_item_repository import BillItemRepository
from database.repositories.extraction_repository import ExtractionRepository
from database.repositories.audit_repository import AuditRepository
from services.google_sheets_service import GoogleSheetsService, APPROVED_HEADERS
from services.sync_service import SyncService, parse_iso
from backend.ai.supervisor import agent_supervisor
from backend.core.categories import resolve_ai_category
from backend.ocr.ocr_service import shared_ocr_service
from backend.ocr.pdf_processor import rotate_image_in_place
from backend.services.receipt_intelligence import (
    build_generic_bill_adjustments,
    reconcile_receipt_financials,
)
from backend.services.sms_parser import parse_bank_sms

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]


class SyncWorker:
    """
    Background worker orchestrating:
    1. Ingestion of raw transactions from Google Sheets 'Inbox Queue' into SQLite
    2. Multi-Agent AI extraction (CategorisationAgent or ReceiptProcessingAgent via AgentSupervisor)
    3. Receipt image download, resize, and filing into Drive hierarchy: Bills/YYYY/MM-Month/Week_WW/
    4. Line items parsing into SQLite 'bill_items'
    5. Sync back to Google Sheets & Telegram alerts via Apps Script relay
    """

    def __init__(self, db_path: str = DB_PATH):
        self.db_path = db_path
        self.supervisor = agent_supervisor

    def get_clients(self):
        """Return (gspread Workbook, Drive v3 service) using authoritative active sheet."""
        creds = Credentials.from_service_account_file(SERVICE_ACCOUNT_FILE, scopes=SCOPES)
        gc = gspread.authorize(creds)
        drive = build("drive", "v3", credentials=creds)
        sheets_svc = GoogleSheetsService(SERVICE_ACCOUNT_FILE)
        wb = sheets_svc.get_spreadsheet()
        return wb, drive

    def load_rules_from_db(self, conn) -> List[Dict[str, Any]]:
        """Load keyword -> category mapping from SQLite category_rules table."""
        audit_repo = AuditRepository(conn)
        rules = audit_repo.get_category_rules(enabled_only=True)
        formatted = []
        for r in rules:
            kw = str(r.get("keyword_or_vpa", "")).strip().lower()
            if kw:
                resolved_cat, _ = resolve_ai_category(r.get("default_category", "Misc"), db_or_conn=conn)
                formatted.append({
                    "kw": kw,
                    "category": resolved_cat,
                    "auto_ignore": bool(r.get("auto_ignore", False)),
                })
        return formatted

    def download_and_resize_bill(self, drive, file_id: str) -> str:
        """Download bill image from Drive, validate size/format, and resize to fit VRAM budget."""
        max_bytes = 20 * 1024 * 1024  # 20 MB guard
        req = drive.files().get_media(fileId=file_id)
        buf = io.BytesIO()
        downloader = MediaIoBaseDownload(buf, req)
        done = False
        while not done:
            _, done = downloader.next_chunk()
            if buf.tell() > max_bytes:
                raise ValueError("Receipt image exceeds maximum allowed size (20 MB).")
        buf.seek(0)

        with Image.open(buf) as raw_img:
            img = ImageOps.exif_transpose(raw_img).convert("RGB")
            img.thumbnail((1280, 1280))
            tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".jpg")
            try:
                img.save(tmp.name, format="JPEG", quality=88)
            finally:
                tmp.close()
        return tmp.name

    def get_or_create_subfolder(self, drive, parent_id: str, folder_name: str) -> str:
        """Find or create a subfolder inside parent_id."""
        q = (
            f"name='{folder_name}' and '{parent_id}' in parents "
            f"and mimeType='application/vnd.google-apps.folder' and trashed=false"
        )
        res = drive.files().list(q=q, fields="files(id)").execute().get("files", [])
        if res:
            return res[0]["id"]
        meta = {
            "name": folder_name,
            "mimeType": "application/vnd.google-apps.folder",
            "parents": [parent_id],
        }
        return drive.files().create(body=meta, fields="id").execute()["id"]

    def archive_bill_in_drive(self, drive, file_id: str, date_str: str, amount: float, merchant: str):
        """
        Move bill from Inbox into hierarchical Google Drive folders:
        Bills / YYYY / MM-Month / Week_WW / YYYY-MM-DD_Amount_Merchant.jpg
        """
        dt = parse_iso(date_str) or datetime.now()
        year_str = dt.strftime("%Y")
        month_str = dt.strftime("%m-%b")
        week_str = f"Week_{dt.isocalendar()[1]:02d}"

        try:
            year_folder_id = self.get_or_create_subfolder(drive, BILLS_ROOT_FOLDER_ID, year_str)
            month_folder_id = self.get_or_create_subfolder(drive, year_folder_id, month_str)
            week_folder_id = self.get_or_create_subfolder(drive, month_folder_id, week_str)

            safe_merch = "".join(c if c.isalnum() else "_" for c in merchant)[:25].strip("_")
            new_name = f"{dt.strftime('%Y-%m-%d')}_{int(round(amount))}_{safe_merch}.jpg"

            file_meta = drive.files().get(fileId=file_id, fields="parents").execute()
            prev_parents = ",".join(file_meta.get("parents", []))
            drive.files().update(
                fileId=file_id,
                addParents=week_folder_id,
                removeParents=prev_parents,
                body={"name": new_name},
                fields="id, parents",
            ).execute()
            print(f"[{datetime.now().strftime('%H:%M:%S')}] Filed receipt to Drive: Bills/{year_str}/{month_str}/{week_str}/{new_name}")
        except Exception as drive_err:
            print(f"[{datetime.now().strftime('%H:%M:%S')}] Drive archive note: {drive_err}")

    def ensure_approved_columns(self, workbook):
        """Ensure Approved worksheet has standard headers."""
        sheets_svc = GoogleSheetsService(SERVICE_ACCOUNT_FILE)
        ws = sheets_svc.get_approved_sheet(workbook)
        all_vals = ws.get_all_values()
        if not all_vals:
            ws.append_row(APPROVED_HEADERS)

    def process_queue_once(self):
        """Execute one processing cycle."""
        init_db(self.db_path)
        sync_settings_from_db(self.db_path)
        conn = get_db_connection(self.db_path)
        try:
            self._process_queue_internal(conn)
        finally:
            conn.close()

    def _process_queue_internal(self, conn):
        txn_repo = TransactionRepository(conn)
        item_repo = BillItemRepository(conn)
        ext_repo = ExtractionRepository(conn)
        audit_repo = AuditRepository(conn)
        sync_svc = SyncService(self.db_path)
        sheets_svc = GoogleSheetsService(SERVICE_ACCOUNT_FILE)

        try:
            wb, drive = self.get_clients()
            ws = sheets_svc.get_inbox_sheet(wb)
        except Exception as auth_err:
            err_msg = str(auth_err).strip() or repr(auth_err) or "Permission Denied / Inaccessible Sheet"
            print(f"[{datetime.now().strftime('%H:%M:%S')}] Google API authentication error ({type(auth_err).__name__}): {err_msg}")
            return

        rules = self.load_rules_from_db(conn)

        # 1. Sync Inbox from Sheet into SQLite
        try:
            target_items = sync_svc.sync_inbox_from_sheet(wb)
        except Exception as sync_err:
            print(f"[{datetime.now().strftime('%H:%M:%S')}] Sync Inbox error: {sync_err}")
            return

        if not target_items:
            return

        # 2. Ping Telegram if batch > 1
        total_count = len(target_items)
        if total_count > 1:
            print(f"[{datetime.now().strftime('%H:%M:%S')}] 🚀 Batch of {total_count} transactions detected. Notifying Telegram...")
            try:
                requests.post(
                    APPS_SCRIPT_URL,
                    json={
                        "source": "pc_worker",
                        "action": "batch_start",
                        "total": total_count,
                        "secret": SMS_SECRET,
                    },
                    timeout=10,
                )
            except Exception as e:
                print(f"Batch start notification failed: {e}")

        processed_count = 0
        now = datetime.now(timezone.utc)

        # 3. Process items sequentially
        for seq, (sheet_row, row) in enumerate(target_items, 1):
            txn_id = row.get("txn_id")
            raw_sms = row.get("raw_sms", "")
            sms_amount = float(row.get("sms_amount") or 0)
            user_note = row.get("user_note", "")
            bill_file_id = row.get("bill_file_id", "")
            tmp_img = None

            # Never accidentally overwrite already reviewed/approved/ignored transactions
            existing_txn = txn_repo.get_by_id(txn_id)
            if existing_txn and existing_txn.get("status") in ("APPROVED", "IGNORED"):
                print(
                    f"[{datetime.now().strftime('%H:%M:%S')}] Skipping already "
                    f"{existing_txn.get('status')} transaction {txn_id}."
                )
                continue

            # Lock row
            sync_svc.lock_row_for_processing(ws, sheet_row)
            txn_repo.update_status(txn_id, "PROCESSING")

            try:
                # Check deterministic rule match from SQLite
                matched_rule = None
                haystack = f"{raw_sms} {user_note}".lower()
                for r in rules:
                    if r["kw"] in haystack:
                        matched_rule = r
                        break

                t0 = time.time()

                # Always extract bank / card / account metadata from raw_sms regardless of receipt/rule branch
                sms_meta: Dict[str, Any] = {}
                if raw_sms and str(raw_sms).strip():
                    parsed_sms_meta = parse_bank_sms(raw_sms, fallback_amount=sms_amount or None)
                    sms_meta = {
                        "bank_name": parsed_sms_meta.get("bank_name"),
                        "masked_account": parsed_sms_meta.get("masked_account"),
                        "sms_txn_type": parsed_sms_meta.get("transaction_type"),
                        "sms_txn_time": parsed_sms_meta.get("transaction_time"),
                        "payment_mode": parsed_sms_meta.get("payment_mode"),
                    }

                if matched_rule and not bill_file_id and not user_note:
                    merchant = matched_rule["kw"].title()
                    bill_total = None
                    category = matched_rule["category"]
                    summary = f"Matched rule: {matched_rule['kw']}"
                    is_spend = not matched_rule["auto_ignore"]
                    line_items = []
                    raw_response = f"Matched rule: {matched_rule['kw']}"
                    elapsed_ms = int((time.time() - t0) * 1000)
                    model_used = "rule_engine"
                    extraction_ok = True

                    ext_repo.log_extraction(
                        txn_id=txn_id,
                        model_name=model_used,
                        execution_status="SUCCESS",
                        raw_response=raw_response,
                        structured_output={
                            "merchant": merchant,
                            "bill_total": bill_total,
                            "category": category,
                            "summary": summary,
                            "is_spend": is_spend,
                            "items": []
                        },
                        confidence_score=1.0,
                        execution_time_ms=elapsed_ms
                    )
                else:
                    if bill_file_id:
                        tmp_img = self.download_and_resize_bill(drive, bill_file_id)
                        ocr_text_hint = None
                        ocr_result_dict = None
                        if settings.ENABLE_PADDLEOCR:
                            try:
                                ocr_res = shared_ocr_service.extract_text_from_images([tmp_img])
                                ocr_result_dict = ocr_res.model_dump()
                                if ocr_res.ok:
                                    for page in getattr(ocr_res, "pages", None) or []:
                                        rot = int(getattr(page, "rotation_ccw", 0) or 0)
                                        if rot in (90, 180, 270):
                                            rotate_image_in_place(Path(tmp_img), rot)
                                            break
                                    ocr_text_hint = ocr_res.full_text or None
                            except Exception as ocr_err:
                                print(f"[{datetime.now().strftime('%H:%M:%S')}] OCR note for {txn_id}: {ocr_err}")
                        ai_res = self.supervisor.process_receipt(
                            image_path=tmp_img,
                            raw_text_hint=ocr_text_hint,
                            ocr_result=ocr_result_dict,
                            user_note=user_note,
                            sms_amount=sms_amount,
                            filename="receipt.jpg"
                        )
                    else:
                        parsed_sms = parse_bank_sms(raw_sms, fallback_amount=sms_amount or None)
                        if parsed_sms["parsed_ok"] and not parsed_sms["needs_ai_fallback"] and not user_note:
                            det_merch = parsed_sms["merchant"] or ("Bank Credit / Transfer" if not parsed_sms["is_spend"] else "Unknown")
                            ai_res = {
                                "ok": True,
                                "model_used": "deterministic_sms_parser",
                                "confidence": float(parsed_sms["confidence"]),
                                "data": {
                                    "merchant": det_merch,
                                    "bill_total": None,
                                    "category": parsed_sms["category_hint"],
                                    "summary": f"{parsed_sms['bank_name'] or 'Bank'} {parsed_sms['transaction_type']} to {det_merch}".strip(),
                                    "is_spend": parsed_sms["is_spend"],
                                    "items": [],
                                    "sms_metadata": {
                                        "bank_name": parsed_sms["bank_name"],
                                        "masked_account": parsed_sms["masked_account"],
                                        "sms_txn_type": parsed_sms["transaction_type"],
                                        "sms_txn_time": parsed_sms["transaction_time"],
                                    },
                                },
                            }
                        else:
                            ai_res = self.supervisor.categorize_sms(
                                sms_text=raw_sms,
                                amount=sms_amount,
                                user_note=user_note
                            )

                    elapsed_ms = int((time.time() - t0) * 1000)
                    default_role = "vision" if bill_file_id else "fast_classifier"
                    model_used = ai_res.get("model_used") or self.supervisor.model_adapter.resolve_model(default_role)
                    extraction_ok = bool(ai_res.get("ok"))
                    confidence = float(ai_res.get("confidence") or (0.95 if extraction_ok else 0.0))

                    if extraction_ok and isinstance(ai_res.get("data"), dict):
                        data = ai_res["data"]
                        merchant = data.get("merchant") or "Unknown"
                        bill_total = data.get("bill_total")
                        category, _ = resolve_ai_category(data.get("category") or "Misc", db_or_conn=conn)
                        summary = data.get("summary") or user_note or raw_sms[:100]
                        is_spend = bool(data.get("is_spend", True))
                        line_items = data.get("items") or []
                        if not bill_file_id and not line_items and user_note:
                            from backend.services.product_normalizer import parse_items_from_user_note
                            line_items = parse_items_from_user_note(
                                user_note,
                                total_amount=float(sms_amount or 0.0),
                            )
                        if bill_file_id:
                            rec_fin = reconcile_receipt_financials(data)
                            if (
                                bill_total is not None
                                and sms_amount > 0
                                and abs(float(bill_total) - float(sms_amount)) > 1.0
                                and rec_fin["receipt_discounts_total"] > 0
                                and abs((float(bill_total) - rec_fin["receipt_discounts_total"]) - float(sms_amount)) <= 1.0
                            ):
                                # Printed bill showed pre-discount gross amount; net paid matches SMS debit
                                bill_total = round(float(bill_total) - rec_fin["receipt_discounts_total"], 2)
                            if not line_items and bill_total is not None and rec_fin["receipt_discounts_total"] > 0:
                                gross_amt = round(float(bill_total) + rec_fin["receipt_discounts_total"], 2)
                                line_items = [{
                                    "name": f"{merchant} Booking / Order",
                                    "original_description": f"{merchant} Booking / Order",
                                    "normalized_name": f"{merchant} Booking / Order",
                                    "category": category,
                                    "qty": 1.0,
                                    "unit": "pcs",
                                    "unit_price": gross_amt,
                                    "price": gross_amt,
                                    "item_type": "PRODUCT",
                                    "extraction_source": "ocr+ai",
                                }]
                            adj_items = build_generic_bill_adjustments(
                                {**data, "category": category, "items": line_items},
                                reconcile=rec_fin,
                            )
                            if adj_items:
                                line_items = list(line_items) + adj_items
                            # Adjustments are now persisted as explicit TAX/FEE/DISCOUNT BillItems
                            fees_total = None
                            tax_total = None
                            discount_total = None
                            round_off = rec_fin["round_off"]
                        else:
                            fees_total = data.get("fees_total")
                            tax_total = data.get("tax_total")
                            discount_total = data.get("discount_total")
                            round_off = data.get("round_off")
                        sms_meta = data.get("sms_metadata") or sms_meta
                        raw_response = str(ai_res)
                    else:
                        merchant = "Unreadable Receipt" if bill_file_id else "Unknown Payee"
                        bill_total = None
                        category = "Misc"
                        summary = user_note or raw_sms[:100] or "Extraction requires manual review"
                        is_spend = True
                        line_items = []
                        fees_total = None
                        tax_total = None
                        discount_total = None
                        round_off = None
                        sms_meta = sms_meta
                        raw_response = ai_res.get("error") or "AI Extraction failed"

                    ext_repo.log_extraction(
                        txn_id=txn_id,
                        model_name=model_used,
                        execution_status="SUCCESS" if extraction_ok else "FAILED",
                        raw_response=raw_response,
                        structured_output={
                            "merchant": merchant,
                            "bill_total": bill_total,
                            "category": category,
                            "summary": summary,
                            "is_spend": is_spend,
                            "items": line_items
                        },
                        confidence_score=confidence,
                        error_message=None if extraction_ok else (ai_res.get("error") or "AI Extraction failed"),
                        execution_time_ms=elapsed_ms
                    )

                # Verification of amounts & extraction health
                if not extraction_ok:
                    parse_check = "UNREADABLE_RECEIPT" if bill_file_id else "EXTRACTION_FAILED"
                elif bill_total is not None:
                    diff = abs(float(bill_total) - float(sms_amount))
                    parse_check = "OK" if diff <= 1.0 else "MISMATCH"
                elif user_note:
                    parse_check = "OK (From Note)"
                else:
                    parse_check = "OK (SMS Only)"

                # Archive bill image in Drive hierarchy
                if bill_file_id:
                    sms_ts = row.get("sms_timestamp", "")
                    self.archive_bill_in_drive(drive, bill_file_id, sms_ts, sms_amount, merchant)

                # Upsert SQLite transactions table BEFORE saving normalized line items (FK integrity)
                sms_meta_map = locals().get("sms_meta") or {}
                txn_repo.upsert({
                    "txn_id": txn_id,
                    "merchant": merchant,
                    "bill_amount": bill_total,
                    "category": category,
                    "description": summary,
                    "is_spend": 1 if is_spend else 0,
                    "parse_check": parse_check,
                    "bank_name": sms_meta_map.get("bank_name"),
                    "masked_account": sms_meta_map.get("masked_account"),
                    "sms_txn_type": sms_meta_map.get("sms_txn_type"),
                    "sms_txn_time": sms_meta_map.get("sms_txn_time"),
                    "status": "PENDING_APPROVAL"
                })

                # Save parsed & normalized line items into SQLite via ProductService
                if line_items:
                    bill_drive_url = row.get("bill_drive_url", "")
                    saved_items_count = 0
                    try:
                        from sqlalchemy import create_engine
                        from sqlalchemy.orm import sessionmaker
                        from backend.core.database import Base
                        from backend.services.product_service import ProductService

                        w_engine = create_engine(
                            f"sqlite:///{Path(self.db_path).resolve().as_posix()}",
                            connect_args={"check_same_thread": False},
                        )
                        Base.metadata.create_all(bind=w_engine)
                        WSession = sessionmaker(autocommit=False, autoflush=False, bind=w_engine)
                        w_db = WSession()
                        try:
                            prod_svc = ProductService(w_db)
                            res_items = prod_svc.save_transaction_items(
                                txn_id=txn_id,
                                raw_items=line_items,
                                bill_link=bill_drive_url or "",
                                printed_bill_total=bill_total,
                                fees_total=locals().get("fees_total"),
                                tax_total=locals().get("tax_total"),
                                discount_total=locals().get("discount_total"),
                                round_off=locals().get("round_off"),
                                replace_existing=True,
                            )
                            saved_items_count = len(res_items.get("items", []))
                        finally:
                            w_db.close()
                            w_engine.dispose()
                    except Exception:
                        # Fallback to direct sqlite repository if needed
                        db_items = []
                        for itm_i, itm in enumerate(line_items, 1):
                            item_cat, _ = resolve_ai_category(itm.get("category") or "Misc", db_or_conn=conn)
                            db_items.append({
                                "item_id": f"{txn_id}_i{itm_i}",
                                "txn_id": txn_id,
                                "item_name": itm.get("normalized_name") or itm.get("name") or itm.get("item_name") or "Item",
                                "original_description": itm.get("original_description") or itm.get("name") or "Item",
                                "normalized_name": itm.get("normalized_name") or itm.get("name") or "Item",
                                "category": item_cat,
                                "quantity": float(itm.get("qty") or itm.get("quantity") or 1.0),
                                "unit": itm.get("unit") or "pcs",
                                "line_price": float(itm.get("price") or itm.get("line_price") or 0.0),
                                "bill_link": bill_drive_url or "",
                                "created_at": now.isoformat()
                            })
                        if db_items:
                            saved_items_count = item_repo.insert_batch(db_items)

                    if saved_items_count:
                        print(f"[{datetime.now().strftime('%H:%M:%S')}] 🛒 Saved {saved_items_count} line items to SQLite 'bill_items'.")

                # Write results back to Google Sheet
                sync_svc.write_ai_results_to_sheet(
                    ws, sheet_row,
                    merchant=merchant,
                    bill_amount=bill_total,
                    category=category,
                    summary=summary,
                    is_spend=is_spend,
                    parse_check=parse_check
                )

                # Log sync
                audit_repo.log_sync(
                    operation="AI_EXTRACTION_COMPLETE",
                    direction="SQLITE_TO_SHEETS",
                    status="SUCCESS",
                    txn_id=txn_id
                )

                processed_count += 1
                print(
                    f"[{datetime.now().strftime('%H:%M:%S')}] "
                    f"[{seq}/{total_count}] Parsed ₹{sms_amount} -> {merchant} ({category})"
                )

            except Exception as exc:
                print(f"Error on row {sheet_row} [{seq}/{total_count}]: {exc}")
                err_role = "vision" if bill_file_id else "fast_classifier"
                ext_repo.log_extraction(
                    txn_id=txn_id,
                    model_name=self.supervisor.model_adapter.resolve_model(err_role),
                    execution_status="FAILED",
                    error_message=str(exc)
                )
                ws.update(range_name=f"P{sheet_row}:Q{sheet_row}", values=[["READY_FOR_AI", ""]])
                txn_repo.update_status(txn_id, "READY_FOR_AI")
                audit_repo.log_sync(
                    operation="AI_EXTRACTION_ERROR",
                    direction="SQLITE_TO_SHEETS",
                    status="ERROR",
                    txn_id=txn_id,
                    error_message=str(exc)
                )
            finally:
                if tmp_img and os.path.exists(tmp_img):
                    try:
                        os.remove(tmp_img)
                    except Exception:
                        pass

        # Trigger Telegram digest if backlog drained
        if processed_count > 0:
            print(f"[{datetime.now().strftime('%H:%M:%S')}] Drained backlog of {processed_count} items. Sending digest to Telegram...")
            try:
                requests.post(
                    APPS_SCRIPT_URL,
                    json={
                        "source": "pc_worker",
                        "action": "trigger_checklist",
                        "secret": SMS_SECRET,
                    },
                    timeout=15,
                )
            except Exception as exc:
                print(f"Checklist ping failed (will still fire at 11 PM): {exc}")

    def run_forever(self):
        """Continuous background execution loop."""
        print(f"[{datetime.now().strftime('%H:%M:%S')}] Initializing database and Google Sheets structure...")
        try:
            init_db(self.db_path)
            init_wb, _ = self.get_clients()
            self.ensure_approved_columns(init_wb)
            print(f"[{datetime.now().strftime('%H:%M:%S')}] ✅ SQLite Database & Two-Tab Sheets initialized.")
        except Exception as init_err:
            err_msg = str(init_err).strip() or repr(init_err) or "Initialization error"
            print(f"Setup note ({type(init_err).__name__}): {err_msg}")

        sync_settings_from_db(self.db_path)
        print(
            f"Sync Worker active using AgentSupervisor "
            f"(fast={self.supervisor.model_adapter.resolve_model('fast_classifier')}, "
            f"vision={self.supervisor.model_adapter.resolve_model('vision')}). "
            f"Polling every {POLL_INTERVAL_SECONDS}s..."
        )
        while True:
            try:
                self.process_queue_once()
            except Exception as e:
                print(f"Loop error (will retry): {e}")
            time.sleep(POLL_INTERVAL_SECONDS)
