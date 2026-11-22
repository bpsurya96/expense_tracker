#!/usr/bin/env python3
"""
Expense Tracker — Local Ollama Worker (Two-Tab & SQLite Architecture)
Polls 'Inbox Queue' Google Sheet for READY_FOR_AI rows, persists state in SQLite,
runs local AI inference via Ollama, logs extraction history, saves line items into SQLite,
writes results back to Google Sheets, and triggers Telegram notifications.

Runs locally (WSL + RTX 4050).
"""

import io
import os
import sys
import time
import tempfile
from datetime import datetime, timezone, timedelta
from typing import Literal, Optional, List, Dict, Any

import gspread
import ollama
import requests
from PIL import Image
from pydantic import BaseModel, Field
from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload

from config import (
    SERVICE_ACCOUNT_FILE,
    SHEET_ID,
    BILLS_ROOT_FOLDER_ID,
    APPS_SCRIPT_URL,
    SMS_SECRET,
    OLLAMA_MODEL,
    POLL_INTERVAL_SECONDS,
    AUTO_TIMEOUT_HOURS,
    STUCK_LOCK_MINUTES,
    INBOX_SHEET_NAME,
    APPROVED_SHEET_NAME,
    DB_PATH
)
from database.connection import get_db_connection, init_db
from database.repositories.transaction_repository import TransactionRepository
from database.repositories.bill_item_repository import BillItemRepository
from database.repositories.extraction_repository import ExtractionRepository
from database.repositories.audit_repository import AuditRepository
from services.google_sheets_service import GoogleSheetsService
from services.sync_service import SyncService, parse_iso

# ── Column indices (1-based, matching Inbox Queue headers) ──────────────────
class COL:
    TXN_ID       = 1
    TIMESTAMP    = 2
    RAW_SMS      = 3
    MODE         = 4
    SMS_AMT      = 5
    TG_MSG_ID    = 6
    USER_NOTE    = 7
    BILL_FILE_ID = 8
    BILL_URL     = 9
    MERCHANT     = 10
    BILL_AMT     = 11
    CATEGORY     = 12
    SUMMARY      = 13
    IS_SPEND     = 14
    PARSE_CHECK  = 15
    STATUS       = 16
    LOCKED_AT    = 17
    CREATED_AT   = 18
    UPDATED_AT   = 19

# ── Pydantic schema for structured Ollama output ────────────────────────────
CATEGORIES = Literal[
    "Food", "Groceries", "Travel", "Utilities", "Shopping",
    "Health", "Entertainment", "Bills & Subscriptions",
    "Personal / Family", "Misc", "Not a Spend / Transfer"
]

class BillItem(BaseModel):
    name: str = Field(description="Exact or clean item name, e.g. 'Amul Taaza Milk 500ml', 'Zepto Delivery Fee'")
    category: str = Field(description="Micro category: Dairy, Fruits & Veg, Snacks, Pantry, Bakery, Personal Care, Dining, Delivery Fee, Misc")
    qty: float = Field(default=1.0, description="Quantity or count purchased")
    unit: str = Field(default="pcs", description="Unit if mentioned: kg, g, L, ml, pcs, pack, etc.")
    price: float = Field(description="Total price in INR for this line item")

class ExpenseExtraction(BaseModel):
    merchant: str = Field(description="Clean merchant or payee name")
    bill_total: Optional[float] = Field(
        default=None,
        description="Grand total printed on bill image, or null if no bill"
    )
    category: CATEGORIES
    summary: str = Field(
        description="Concise 1-line summary of what was bought or paid for"
    )
    is_spend: bool = Field(
        description="False if credit card bill payment, self-transfer, or refund"
    )
    items: list[BillItem] = Field(
        default_factory=list,
        description="List of individual items parsed from receipt image. Empty list if no bill image is attached."
    )

# ── Google API Auth ─────────────────────────────────────────────────────────
SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

def get_clients():
    """Return (gspread Workbook, Drive v3 service) using authoritative active sheet."""
    creds = Credentials.from_service_account_file(SERVICE_ACCOUNT_FILE, scopes=SCOPES)
    gc = gspread.authorize(creds)
    drive = build("drive", "v3", credentials=creds)
    sheets_svc = GoogleSheetsService(SERVICE_ACCOUNT_FILE)
    wb = sheets_svc.get_spreadsheet()
    return wb, drive

# ── Category Rules (Loaded from SQLite) ────────────────────────────────────
def load_rules_from_db(conn) -> List[Dict[str, Any]]:
    """Load keyword -> category mapping from SQLite category_rules table."""
    audit_repo = AuditRepository(conn)
    rules = audit_repo.get_category_rules(enabled_only=True)
    formatted = []
    for r in rules:
        kw = str(r.get("keyword_or_vpa", "")).strip().lower()
        if kw:
            formatted.append({
                "kw": kw,
                "category": r.get("default_category", "Misc"),
                "auto_ignore": bool(r.get("auto_ignore", False)),
            })
    return formatted

# ── Bill Image Handling ─────────────────────────────────────────────────────
def download_and_resize_bill(drive, file_id: str) -> str:
    """Download bill image from Drive and resize to fit 6GB VRAM budget."""
    req = drive.files().get_media(fileId=file_id)
    buf = io.BytesIO()
    downloader = MediaIoBaseDownload(buf, req)
    done = False
    while not done:
        _, done = downloader.next_chunk()
    buf.seek(0)

    # Resize large phone photos to keep vision token footprint small
    img = Image.open(buf).convert("RGB")
    img.thumbnail((1280, 1280))
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".jpg")
    img.save(tmp.name, format="JPEG", quality=88)
    tmp.close()
    return tmp.name

def get_or_create_subfolder(drive, parent_id: str, folder_name: str) -> str:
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

def archive_bill_in_drive(drive, file_id: str, date_str: str, amount: float, merchant: str):
    """
    Move bill from Inbox into hierarchical Google Drive folders:
    Bills / YYYY / MM-Month / Week_WW / YYYY-MM-DD_Amount_Merchant.jpg
    """
    dt = parse_iso(date_str) or datetime.now()
    year_str = dt.strftime("%Y")
    month_str = dt.strftime("%m-%b")
    week_str = f"Week_{dt.isocalendar()[1]:02d}"

    try:
        # Build or find hierarchy: Root -> Year -> Month -> Week
        year_folder_id = get_or_create_subfolder(drive, BILLS_ROOT_FOLDER_ID, year_str)
        month_folder_id = get_or_create_subfolder(drive, year_folder_id, month_str)
        week_folder_id = get_or_create_subfolder(drive, month_folder_id, week_str)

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

# ── Ollama AI Inference ─────────────────────────────────────────────────────
def analyze_with_ollama(
    raw_sms: str,
    sms_amount: float,
    user_note: str,
    image_path: Optional[str],
) -> tuple[ExpenseExtraction, str, int]:
    """
    Send SMS + optional bill image to local Ollama for structured extraction.
    Returns (extracted_model, raw_response_text, execution_time_ms).
    """
    prompt = (
        "Extract Indian UPI/Card expense details into JSON matching the schema.\n"
        f"Bank SMS: {raw_sms}\n"
        f"SMS Debited Amount (INR): {sms_amount}\n"
        f"User Note: {user_note or 'None'}\n"
        "Rules:\n"
        "- If a bill image is attached, read the exact printed grand total into bill_total.\n"
        "- If a bill image is attached, extract ALL individual line items into the 'items' list "
        "with their clean item name, micro category (e.g. Dairy, Fruits & Veg, Snacks, Pantry, Bakery, Dining, Delivery Fee), quantity, unit, and item line price.\n"
        "- If no bill image is attached, set bill_total to null and items to an empty list [].\n"
        "- Mark is_spend=false for credit card bill payments, own-account transfers, or investment/broker transfers."
    )

    msg = {"role": "user", "content": prompt}
    if image_path:
        msg["images"] = [image_path]

    t0 = time.time()
    response = ollama.chat(
        model=OLLAMA_MODEL,
        messages=[msg],
        format=ExpenseExtraction.model_json_schema(),
        think=False,
        options={"temperature": 0},
    )
    elapsed_ms = int((time.time() - t0) * 1000)
    raw_content = response.message.content
    extracted = ExpenseExtraction.model_validate_json(raw_content)
    return extracted, raw_content, elapsed_ms

# ── Ensure Approved Tab Headers ─────────────────────────────────────────────
def ensure_approved_columns(workbook):
    """Ensure Approved worksheet has standard headers."""
    sheets_svc = GoogleSheetsService(SERVICE_ACCOUNT_FILE)
    ws = sheets_svc.get_approved_sheet(workbook)
    all_vals = ws.get_all_values()
    if not all_vals:
        from services.google_sheets_service import APPROVED_HEADERS
        ws.append_row(APPROVED_HEADERS)

# ── Main Processing Pass ────────────────────────────────────────────────────
def process_queue_once():
    """One pass over Inbox Queue: ingest into SQLite, run AI for pending items, write results."""
    init_db(DB_PATH)
    conn = get_db_connection(DB_PATH)
    try:
        _process_queue_internal(conn)
    finally:
        conn.close()

def _process_queue_internal(conn):
    txn_repo = TransactionRepository(conn)
    item_repo = BillItemRepository(conn)
    ext_repo = ExtractionRepository(conn)
    audit_repo = AuditRepository(conn)
    sync_svc = SyncService(DB_PATH)
    sheets_svc = GoogleSheetsService(SERVICE_ACCOUNT_FILE)

    wb, drive = get_clients()
    ws = sheets_svc.get_inbox_sheet(wb)
    rules = load_rules_from_db(conn)

    # 1. Synchronize Inbox from Sheet into SQLite & detect rows needing AI
    target_items = sync_svc.sync_inbox_from_sheet(wb)

    if not target_items:
        return

    # 2. If processing a backlog (> 1 item), ping Telegram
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

    # 3. Process each item sequentially
    for seq, (sheet_row, row) in enumerate(target_items, 1):
        txn_id = row.get("txn_id")
        raw_sms = row.get("raw_sms", "")
        sms_amount = float(row.get("sms_amount") or 0)
        user_note = row.get("user_note", "")
        bill_file_id = row.get("bill_file_id", "")
        tmp_img = None

        # Lock row in Google Sheet and SQLite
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
            if matched_rule and not bill_file_id and not user_note:
                extracted = ExpenseExtraction(
                    merchant=matched_rule["kw"].title(),
                    bill_total=None,
                    category=matched_rule["category"],
                    summary=f"Matched rule: {matched_rule['kw']}",
                    is_spend=not matched_rule["auto_ignore"],
                )
                raw_response = f"Matched rule: {matched_rule['kw']}"
                elapsed_ms = int((time.time() - t0) * 1000)
                model_used = "rule_engine"

                # Log rule-based extraction in ai_extraction_logs
                ext_repo.log_extraction(
                    txn_id=txn_id,
                    model_name=model_used,
                    execution_status="SUCCESS",
                    raw_response=raw_response,
                    structured_output=extracted.model_dump(),
                    confidence_score=1.0,
                    execution_time_ms=elapsed_ms
                )
            else:
                if bill_file_id:
                    tmp_img = download_and_resize_bill(drive, bill_file_id)
                extracted, raw_response, elapsed_ms = analyze_with_ollama(
                    raw_sms, sms_amount, user_note, tmp_img
                )
                model_used = OLLAMA_MODEL

                # Log AI model extraction in ai_extraction_logs
                ext_repo.log_extraction(
                    txn_id=txn_id,
                    model_name=model_used,
                    execution_status="SUCCESS",
                    raw_response=raw_response,
                    structured_output=extracted.model_dump(),
                    confidence_score=0.95,
                    execution_time_ms=elapsed_ms
                )

            # Verification of amounts
            if extracted.bill_total is not None:
                diff = abs(extracted.bill_total - sms_amount)
                parse_check = "OK" if diff <= 1.0 else "MISMATCH"
            elif user_note:
                parse_check = "OK (From Note)"
            else:
                parse_check = "OK (SMS Only)"

            # Archive bill image in Drive
            if bill_file_id:
                sms_ts = row.get("sms_timestamp", "")
                archive_bill_in_drive(drive, bill_file_id, sms_ts, sms_amount, extracted.merchant)

            # Save parsed line items into SQLite bill_items table
            if bill_file_id and extracted.items:
                bill_drive_url = row.get("bill_drive_url", "")
                date_val = str(row.get("sms_timestamp", ""))[:10]
                db_items = []
                for itm_i, itm in enumerate(extracted.items, 1):
                    db_items.append({
                        "item_id": f"{txn_id}_i{itm_i}",
                        "txn_id": txn_id,
                        "item_name": itm.name,
                        "micro_category": itm.category,
                        "quantity": itm.qty,
                        "unit": itm.unit,
                        "line_price": itm.price,
                        "bill_link": bill_drive_url or "",
                        "created_at": now.isoformat()
                    })
                if db_items:
                    item_repo.insert_batch(db_items)
                    print(f"[{datetime.now().strftime('%H:%M:%S')}] 🛒 Saved {len(db_items)} line items to SQLite 'bill_items'.")

            # Update SQLite transactions table
            txn_repo.upsert({
                "txn_id": txn_id,
                "merchant": extracted.merchant,
                "bill_amount": extracted.bill_total,
                "category": extracted.category,
                "description": extracted.summary,
                "is_spend": 1 if extracted.is_spend else 0,
                "parse_check": parse_check,
                "status": "PENDING_APPROVAL"
            })

            # Write results back to Google Sheet
            sync_svc.write_ai_results_to_sheet(
                ws, sheet_row,
                merchant=extracted.merchant,
                bill_amount=extracted.bill_total,
                category=extracted.category,
                summary=extracted.summary,
                is_spend=extracted.is_spend,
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
                f"[{seq}/{total_count}] Parsed ₹{sms_amount} -> {extracted.merchant} ({extracted.category})"
            )

        except Exception as exc:
            print(f"Error on row {sheet_row} [{seq}/{total_count}]: {exc}")
            ext_repo.log_extraction(
                txn_id=txn_id,
                model_name=OLLAMA_MODEL,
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
                os.remove(tmp_img)

    # If the PC drained a backlog, trigger Telegram digest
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

# ── Entry Point ─────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print(f"[{datetime.now().strftime('%H:%M:%S')}] Initializing database and Google Sheets structure...")
    try:
        init_db(DB_PATH)
        init_wb, _ = get_clients()
        ensure_approved_columns(init_wb)
        print(f"[{datetime.now().strftime('%H:%M:%S')}] ✅ SQLite Database & Two-Tab Sheets initialized.")
    except Exception as init_err:
        print(f"Setup note: {init_err}")

    print(
        f"Expense Worker started using Ollama ({OLLAMA_MODEL}). "
        f"Polling every {POLL_INTERVAL_SECONDS}s..."
    )
    while True:
        try:
            process_queue_once()
        except Exception as e:
            print(f"Loop error (will retry): {e}")
        time.sleep(POLL_INTERVAL_SECONDS)
