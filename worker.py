#!/usr/bin/env python3
"""
Expense Tracker — Local Ollama Worker
Polls Google Sheets for READY_FOR_AI rows, runs local AI inference via Ollama,
writes results back, and optionally triggers a Telegram checklist.

Runs entirely on your local machine (WSL + RTX 4050).
"""

import io
import os
import sys
import time
import tempfile
from datetime import datetime, timezone, timedelta
from typing import Literal, Optional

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
)

# ── Column indices (1-based, matching Inbox_Queue headers) ──────────────────
class COL:
    TXN_ID      = 1
    TIMESTAMP   = 2
    RAW_SMS     = 3
    MODE        = 4
    SMS_AMT     = 5
    TG_MSG_ID   = 6
    USER_NOTE   = 7
    BILL_FILE_ID = 8
    BILL_URL    = 9
    MERCHANT    = 10
    BILL_AMT    = 11
    CATEGORY    = 12
    SUMMARY     = 13
    IS_SPEND    = 14
    PARSE_CHECK = 15
    STATUS      = 16
    LOCKED_AT   = 17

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
    """Return (gspread Workbook, Drive v3 service)."""
    creds = Credentials.from_service_account_file(SERVICE_ACCOUNT_FILE, scopes=SCOPES)
    gc = gspread.authorize(creds)
    drive = build("drive", "v3", credentials=creds)
    return gc.open_by_key(SHEET_ID), drive

# ── Category Rules ──────────────────────────────────────────────────────────
def load_rules(workbook):
    """Load keyword → category mapping from Category_Rules sheet."""
    ws = workbook.worksheet("Category_Rules")
    rules = []
    for r in ws.get_all_records():
        kw = str(r.get("keyword_or_vpa", "")).strip().lower()
        if kw:
            rules.append({
                "kw": kw,
                "category": r.get("default_category", "Misc"),
                "auto_ignore": str(r.get("auto_ignore", "")).upper() == "TRUE",
            })
    return rules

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

# ── Ollama AI Inference ─────────────────────────────────────────────────────
def analyze_with_ollama(
    raw_sms: str,
    sms_amount: float,
    user_note: str,
    image_path: Optional[str],
) -> ExpenseExtraction:
    """Send SMS + optional bill image to local Ollama for structured extraction."""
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

    # think=False keeps reasoning models from routing output away from JSON content
    response = ollama.chat(
        model=OLLAMA_MODEL,
        messages=[msg],
        format=ExpenseExtraction.model_json_schema(),
        think=False,
        options={"temperature": 0},
    )
    return ExpenseExtraction.model_validate_json(response.message.content)

# ── Sheet Hierarchy & Dashboard Helpers ─────────────────────────────────────
BILL_ITEMS_HEADERS = [
    "item_id", "txn_id", "date", "merchant", "item_name",
    "micro_category", "quantity", "unit", "line_price", "bill_link", "created_at"
]

def ensure_bill_items_sheet(workbook):
    """Ensure the Bill_Items worksheet exists for micro-item tracking."""
    try:
        return workbook.worksheet("Bill_Items")
    except gspread.WorksheetNotFound:
        ws = workbook.add_worksheet(title="Bill_Items", rows=1500, cols=12)
        ws.append_row(BILL_ITEMS_HEADERS)
        print(f"[{datetime.now().strftime('%H:%M:%S')}] Created 'Bill_Items' tab in Google Sheets.")
        return ws


def ensure_dashboard_sheet(workbook):
    """Ensure the visual Dashboard worksheet exists and has dynamic KPI & query cards."""
    try:
        return workbook.worksheet("Dashboard")
    except gspread.WorksheetNotFound:
        pass

    ws = workbook.add_worksheet(title="Dashboard", rows=60, cols=10)
    print(f"[{datetime.now().strftime('%H:%M:%S')}] Creating 'Dashboard' tab with live analytics...")

    updates = [
        {"range": "A1:H1", "values": [["📊 EXPENSE ANALYTICS & SPEND DASHBOARD", "", "", "", "", "", "", ""]]},
        {"range": "A3:H3", "values": [["📅 ACTIVE MONTH", "", "💰 THIS MONTH'S SPEND", "", "🗓️ THIS WEEK'S SPEND", "", "📈 TOTAL ALL-TIME SPEND", ""]]},
        {"range": "A4:H4", "values": [[
            '=TEXT(TODAY(), "YYYY-MM")',
            "",
            '=IFERROR(SUMIFS(Approved_Expenses!C2:C, Approved_Expenses!K2:K, A4), 0)',
            "",
            '=IFERROR(SUMIFS(Approved_Expenses!C2:C, Approved_Expenses!L2:L, "W"&TEXT(WEEKNUM(TODAY()),"00")&"-"&YEAR(TODAY())), 0)',
            "",
            '=IFERROR(SUM(Approved_Expenses!C2:C), 0)',
            ""
        ]]},
        {"range": "A6:H6", "values": [["📊 SPEND BY CATEGORY (This Month)", "", "", "", "🏬 TOP MERCHANTS (This Month)", "", "", ""]]},
        {"range": "A7", "values": [[
            '=IFERROR(QUERY(Approved_Expenses!A2:M, "SELECT F, SUM(C), COUNT(C) WHERE K = \'"&A4&"\' GROUP BY F ORDER BY SUM(C) DESC LABEL F \'Category\', SUM(C) \'Total Spent (₹)\', COUNT(C) \'Transactions\'"), "No data for this month yet")'
        ]]},
        {"range": "E7", "values": [[
            '=IFERROR(QUERY(Approved_Expenses!A2:M, "SELECT E, SUM(C), COUNT(C) WHERE K = \'"&A4&"\' GROUP BY E ORDER BY SUM(C) DESC LIMIT 10 LABEL E \'Merchant\', SUM(C) \'Total Spent (₹)\', COUNT(C) \'Transactions\'"), "No data yet")'
        ]]},
        {"range": "A20:H20", "values": [["📈 WEEK-OVER-WEEK SPEND TREND", "", "", "", "🛒 MOST ORDERED ITEMS (from Bills)", "", "", ""]]},
        {"range": "A21", "values": [[
            '=IFERROR(QUERY(Approved_Expenses!A2:M, "SELECT L, SUM(C), COUNT(C) WHERE C IS NOT NULL GROUP BY L ORDER BY L DESC LIMIT 8 LABEL L \'Week\', SUM(C) \'Total (₹)\', COUNT(C) \'Transactions\'"), "No weekly data yet")'
        ]]},
        {"range": "E21", "values": [[
            '=IFERROR(QUERY(Bill_Items!A2:K, "SELECT E, F, COUNT(A), SUM(I) WHERE E IS NOT NULL GROUP BY E, F ORDER BY COUNT(A) DESC LIMIT 10 LABEL E \'Item Name\', F \'Micro-Category\', COUNT(A) \'Times Ordered\', SUM(I) \'Total (₹)\'"), "Upload bill photos to track line items")'
        ]]},
    ]

    for item in updates:
        ws.update(range_name=item["range"], values=item["values"], value_input_option="USER_ENTERED")

    return ws


def ensure_approved_columns(workbook):
    """Ensure Approved_Expenses has year, month, week, day_of_week headers in cols J-M."""
    try:
        ws = workbook.worksheet("Approved_Expenses")
        all_vals = ws.get_all_values()
        if not all_vals:
            return
        row1 = all_vals[0]
        time_headers = ["year", "month", "week", "day_of_week"]
        if len(row1) < 13:
            ws.update(range_name="J1:M1", values=[time_headers])
            if len(all_vals) > 1:
                backfill = []
                for r_idx in range(2, len(all_vals) + 1):
                    backfill.append([
                        f'=YEAR(B{r_idx})',
                        f'=TEXT(B{r_idx}, "YYYY-MM")',
                        f'="W"&TEXT(WEEKNUM(B{r_idx}), "00")&"-"&YEAR(B{r_idx})',
                        f'=TEXT(B{r_idx}, "dddd")'
                    ])
                ws.update(range_name=f"J2:M{len(all_vals)}", values=backfill, value_input_option="USER_ENTERED")
                print(f"[{datetime.now().strftime('%H:%M:%S')}] Enhanced Approved_Expenses with dynamic Year, Month, Week tags.")
    except Exception as e:
        print(f"Note on Approved_Expenses setup: {e}")

# ── Timestamp Helpers ───────────────────────────────────────────────────────
def parse_iso(ts_str: str) -> Optional[datetime]:
    if not ts_str:
        return None
    try:
        dt = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None

# ── Main Processing Loop ───────────────────────────────────────────────────
def process_queue_once():
    """One pass over Inbox_Queue: pick up ready rows, run AI, write results."""
    wb, drive = get_clients()
    ws = wb.worksheet("Inbox_Queue")
    rules = load_rules(wb)
    rows = ws.get_all_values()
    now = datetime.now(timezone.utc)
    processed_count = 0

    # 1. Gather all rows that need processing
    target_items = []
    for idx in range(1, len(rows)):
        row = rows[idx]
        if len(row) < 17:
            row += [""] * (17 - len(row))

        status = row[15]            # COL.STATUS - 1
        locked_at = parse_iso(row[16])  # COL.LOCKED_AT - 1
        sms_dt = parse_iso(row[1])      # COL.TIMESTAMP - 1

        should_process = False
        if status == "READY_FOR_AI":
            should_process = True
        elif (
            status == "WAITING_INPUT"
            and sms_dt
            and (now - sms_dt) > timedelta(hours=AUTO_TIMEOUT_HOURS)
        ):
            should_process = True
        elif status == "PROCESSING" and (
            not locked_at
            or (now - locked_at) > timedelta(minutes=STUCK_LOCK_MINUTES)
        ):
            should_process = True

        if should_process:
            target_items.append((idx, row))

    if not target_items:
        return

    # 2. If processing a backlog (> 1 item), ping Telegram immediately for user visibility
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

    # 3. Process each item sequentially with clear progress output
    for seq, (idx, row) in enumerate(target_items, 1):
        sheet_row = idx + 1

        # Lock row before inference so a crash can recover
        ws.update(range_name=f"P{sheet_row}:Q{sheet_row}", values=[["PROCESSING", now.isoformat()]])

        raw_sms = row[2]
        sms_amount = float(row[4] or 0)
        user_note = row[6]
        bill_file_id = row[7]
        tmp_img = None

        try:
            # Fast deterministic rule check (no AI needed if keyword matches & no bill/note)
            matched_rule = None
            haystack = f"{raw_sms} {user_note}".lower()
            for r in rules:
                if r["kw"] in haystack:
                    matched_rule = r
                    break

            if matched_rule and not bill_file_id and not user_note:
                extracted = ExpenseExtraction(
                    merchant=matched_rule["kw"].title(),
                    bill_total=None,
                    category=matched_rule["category"],
                    summary=f"Matched rule: {matched_rule['kw']}",
                    is_spend=not matched_rule["auto_ignore"],
                )
            else:
                if bill_file_id:
                    tmp_img = download_and_resize_bill(drive, bill_file_id)
                extracted = analyze_with_ollama(raw_sms, sms_amount, user_note, tmp_img)

            # Amount verification
            if extracted.bill_total is not None:
                diff = abs(extracted.bill_total - sms_amount)
                parse_check = "OK" if diff <= 1.0 else "MISMATCH"
            elif user_note:
                parse_check = "OK (From Note)"
            else:
                parse_check = "OK (SMS Only)"

            # Archive bill image into Bills/YYYY/MM-Month/Week_WW/
            if bill_file_id:
                archive_bill_in_drive(
                    drive, bill_file_id, row[1], sms_amount, extracted.merchant
                )

            # If bill was uploaded and line items were extracted, save to Bill_Items tab
            if bill_file_id and extracted.items:
                try:
                    items_ws = ensure_bill_items_sheet(wb)
                    bill_drive_url = row[8]
                    date_val = str(row[1])[:10]
                    item_rows = []
                    for itm_i, itm in enumerate(extracted.items, 1):
                        item_rows.append([
                            f"{row[0]}_i{itm_i}",
                            row[0],
                            date_val,
                            extracted.merchant,
                            itm.name,
                            itm.category,
                            itm.qty,
                            itm.unit,
                            itm.price,
                            bill_drive_url or "",
                            now.isoformat()
                        ])
                    if item_rows:
                        items_ws.append_rows(item_rows, value_input_option="USER_ENTERED")
                        print(f"[{datetime.now().strftime('%H:%M:%S')}] 🛒 Saved {len(item_rows)} line items to 'Bill_Items' tab.")
                except Exception as itm_err:
                    print(f"Warning: Failed to save bill items: {itm_err}")

            ws.update(
                range_name=f"J{sheet_row}:Q{sheet_row}",
                values=[[
                    extracted.merchant,
                    extracted.bill_total if extracted.bill_total is not None else "",
                    extracted.category,
                    extracted.summary,
                    "TRUE" if extracted.is_spend else "FALSE",
                    parse_check,
                    "PENDING_APPROVAL",
                    "",
                ]],
            )
            processed_count += 1
            print(
                f"[{datetime.now().strftime('%H:%M:%S')}] "
                f"[{seq}/{total_count}] Parsed ₹{sms_amount} -> {extracted.merchant} ({extracted.category})"
            )

        except Exception as exc:
            print(f"Error on row {sheet_row} [{seq}/{total_count}]: {exc}")
            ws.update(range_name=f"P{sheet_row}:Q{sheet_row}", values=[["READY_FOR_AI", ""]])
        finally:
            if tmp_img and os.path.exists(tmp_img):
                os.remove(tmp_img)

    # If the PC just drained an offline backlog, ping Telegram for immediate review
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
    print(f"[{datetime.now().strftime('%H:%M:%S')}] Verifying Google Sheets structure (Dashboard, Bill_Items, Time tags)...")
    try:
        init_wb, _ = get_clients()
        ensure_approved_columns(init_wb)
        ensure_bill_items_sheet(init_wb)
        ensure_dashboard_sheet(init_wb)
        print(f"[{datetime.now().strftime('%H:%M:%S')}] ✅ Sheets & Dashboard initialized.")
    except Exception as init_err:
        print(f"Sheet setup note: {init_err}")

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

