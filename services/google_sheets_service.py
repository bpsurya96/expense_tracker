"""
Google Sheets Service
Provides resilient, authenticated access to Google Spreadsheets and Drive,
handling two-tab structures, backups, and monthly rollovers.
"""

import time
from typing import Optional, Tuple, List, Dict, Any
import gspread
from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build

from config import (
    SERVICE_ACCOUNT_FILE,
    SHEET_ID,
    INBOX_SHEET_NAME,
    APPROVED_SHEET_NAME,
    LEGACY_INBOX_SHEET_NAME,
    LEGACY_APPROVED_SHEET_NAME,
    BILLS_ROOT_FOLDER_ID
)

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive"
]

INBOX_HEADERS = [
    "txn_id", "sms_timestamp", "raw_sms", "payment_mode", "sms_amount",
    "telegram_msg_id", "user_note", "bill_file_id", "bill_drive_url",
    "ai_merchant", "ai_bill_amount", "ai_category", "ai_summary",
    "ai_is_spend", "parse_check", "status", "locked_at", "created_at", "updated_at"
]

APPROVED_HEADERS = [
    "txn_id", "date", "amount", "payment_mode", "merchant",
    "category", "description", "bill_link", "approved_at",
    "year", "month", "week", "day_of_week"
]

RECEIPT_ITEMS_SHEET_NAME = "Receipt Items"
PRODUCT_SUMMARY_SHEET_NAME = "Product Summary"

RECEIPT_ITEMS_HEADERS = [
    "item_id", "txn_id", "date", "merchant", "transaction_category",
    "original_description", "normalized_product", "brand", "variant",
    "micro_category", "quantity", "unit", "unit_price", "line_price",
    "item_type", "verified"
]

PRODUCT_SUMMARY_HEADERS = [
    "product_id", "product_name", "variant", "brand", "micro_category",
    "default_unit", "total_quantity", "total_spent", "purchase_count",
    "avg_purchase_price", "last_purchased_at"
]

class GoogleSheetsService:
    def __init__(self, service_account_file: str = SERVICE_ACCOUNT_FILE):
        self.creds = Credentials.from_service_account_file(service_account_file, scopes=SCOPES)
        self.gc = gspread.authorize(self.creds)
        self.drive = build("drive", "v3", credentials=self.creds)

    def get_spreadsheet(self, sheet_id: Optional[str] = None) -> gspread.Spreadsheet:
        if not sheet_id:
            try:
                from services.active_sheet_manager import ActiveSpreadsheetManager
                sid = ActiveSpreadsheetManager().get_active_sheet_id()
            except Exception:
                sid = SHEET_ID
        else:
            sid = sheet_id

        try:
            return self.gc.open_by_key(sid)
        except Exception as exc:
            # If dynamic active sheet is inaccessible (e.g. 403 or deleted), fallback to config SHEET_ID
            if sid != SHEET_ID and SHEET_ID:
                print(f"[{datetime.now().strftime('%H:%M:%S')}] ⚠️ Sheet '{sid}' inaccessible ({type(exc).__name__}). Falling back to config SHEET_ID '{SHEET_ID}'")
                return self.gc.open_by_key(SHEET_ID)
            raise

    def get_inbox_sheet(self, wb: gspread.Spreadsheet) -> gspread.Worksheet:
        """Returns the Inbox Queue worksheet, checking target name then legacy name."""
        try:
            return wb.worksheet(INBOX_SHEET_NAME)
        except gspread.WorksheetNotFound:
            try:
                return wb.worksheet(LEGACY_INBOX_SHEET_NAME)
            except gspread.WorksheetNotFound:
                ws = wb.add_worksheet(title=INBOX_SHEET_NAME, rows=500, cols=len(INBOX_HEADERS) + 2)
                ws.append_row(INBOX_HEADERS)
                return ws

    def get_approved_sheet(self, wb: gspread.Spreadsheet) -> gspread.Worksheet:
        """Returns the Approved worksheet, checking target name then legacy name."""
        try:
            return wb.worksheet(APPROVED_SHEET_NAME)
        except gspread.WorksheetNotFound:
            try:
                return wb.worksheet(LEGACY_APPROVED_SHEET_NAME)
            except gspread.WorksheetNotFound:
                ws = wb.add_worksheet(title=APPROVED_SHEET_NAME, rows=1000, cols=len(APPROVED_HEADERS) + 2)
                ws.append_row(APPROVED_HEADERS)
                return ws

    def get_receipt_items_sheet(self, wb: gspread.Spreadsheet) -> gspread.Worksheet:
        """Returns or creates the 'Receipt Items' worksheet without modifying transaction totals."""
        try:
            return wb.worksheet(RECEIPT_ITEMS_SHEET_NAME)
        except gspread.WorksheetNotFound:
            ws = wb.add_worksheet(title=RECEIPT_ITEMS_SHEET_NAME, rows=2000, cols=len(RECEIPT_ITEMS_HEADERS) + 2)
            ws.append_row(RECEIPT_ITEMS_HEADERS)
            return ws

    def get_product_summary_sheet(self, wb: gspread.Spreadsheet) -> gspread.Worksheet:
        """Returns or creates the 'Product Summary' worksheet."""
        try:
            return wb.worksheet(PRODUCT_SUMMARY_SHEET_NAME)
        except gspread.WorksheetNotFound:
            ws = wb.add_worksheet(title=PRODUCT_SUMMARY_SHEET_NAME, rows=1000, cols=len(PRODUCT_SUMMARY_HEADERS) + 2)
            ws.append_row(PRODUCT_SUMMARY_HEADERS)
            return ws

    def backup_spreadsheet(self, sheet_id: str, backup_title: str, folder_id: Optional[str] = None) -> Dict[str, Any]:
        """
        Creates an exact copy of the Google Spreadsheet using the Drive API.
        """
        body = {"name": backup_title}
        if folder_id:
            body["parents"] = [folder_id]

        copied_file = self.drive.files().copy(
            fileId=sheet_id,
            body=body,
            fields="id, name, webViewLink"
        ).execute()

        return {
            "id": copied_file["id"],
            "name": copied_file["name"],
            "link": copied_file.get("webViewLink", "")
        }

    def create_two_tab_spreadsheet(self, title: str, folder_id: Optional[str] = None) -> gspread.Spreadsheet:
        """
        Creates a new Google Spreadsheet containing exactly TWO tabs:
        'Inbox Queue' and 'Approved' with standard headers.
        """
        new_sheet = self.gc.create(title)
        
        # Move to target folder if specified
        if folder_id:
            file = self.drive.files().get(fileId=new_sheet.id, fields="parents").execute()
            prev_parents = ",".join(file.get("parents", []))
            self.drive.files().update(
                fileId=new_sheet.id,
                addParents=folder_id,
                removeParents=prev_parents,
                fields="id, parents"
            ).execute()

        # Sheet1 is created by default. Rename to "Inbox Queue"
        default_sheet = new_sheet.sheet1
        default_sheet.update_title(INBOX_SHEET_NAME)
        default_sheet.append_row(INBOX_HEADERS)

        # Create "Approved"
        approved_ws = new_sheet.add_worksheet(title=APPROVED_SHEET_NAME, rows=1000, cols=len(APPROVED_HEADERS) + 2)
        approved_ws.append_row(APPROVED_HEADERS)

        return new_sheet

    def validate_two_tab_structure(self, wb: gspread.Spreadsheet) -> Dict[str, Any]:
        """
        Validates that the spreadsheet contains the target two tabs and proper headers.
        """
        sheet_titles = [ws.title for ws in wb.worksheets()]
        has_inbox = INBOX_SHEET_NAME in sheet_titles or LEGACY_INBOX_SHEET_NAME in sheet_titles
        has_approved = APPROVED_SHEET_NAME in sheet_titles or LEGACY_APPROVED_SHEET_NAME in sheet_titles

        extra_tabs = [t for t in sheet_titles if t not in [INBOX_SHEET_NAME, APPROVED_SHEET_NAME]]

        return {
            "is_valid": has_inbox and has_approved and len(sheet_titles) == 2,
            "has_inbox": has_inbox,
            "has_approved": has_approved,
            "active_tabs": sheet_titles,
            "extra_tabs": extra_tabs,
            "tab_count": len(sheet_titles)
        }
