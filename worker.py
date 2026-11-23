#!/usr/bin/env python3
"""
Expense Tracker — Local Background Worker (Two-Tab & SQLite Architecture)
Polls 'Inbox Queue' Google Sheet for READY_FOR_AI rows, persists state in SQLite,
runs local AI inference via modular AgentSupervisor, logs extraction history,
saves line items into SQLite, writes results back to Google Sheets, and triggers Telegram.

Maintains backward-compatible exports (COL, CATEGORIES, BillItem, ExpenseExtraction)
while delegating processing to backend.workers.SyncWorker.
"""

import os
import sys
from pathlib import Path

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from typing import Literal, Optional, List, Dict, Any
from pydantic import BaseModel, Field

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
from backend.workers.sync_worker import SyncWorker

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

# ── Backward-compatible Pydantic schema for structured output ───────────────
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

# ── Helper functions for legacy compatibility ──────────────────────────────
_worker_instance = SyncWorker(DB_PATH)

def get_clients():
    return _worker_instance.get_clients()

def load_rules_from_db(conn):
    return _worker_instance.load_rules_from_db(conn)

def download_and_resize_bill(drive, file_id: str):
    return _worker_instance.download_and_resize_bill(drive, file_id)

def get_or_create_subfolder(drive, parent_id: str, folder_name: str):
    return _worker_instance.get_or_create_subfolder(drive, parent_id, folder_name)

def archive_bill_in_drive(drive, file_id: str, date_str: str, amount: float, merchant: str):
    return _worker_instance.archive_bill_in_drive(drive, file_id, date_str, amount, merchant)

def ensure_approved_columns(workbook):
    return _worker_instance.ensure_approved_columns(workbook)

def process_queue_once():
    """One pass over Inbox Queue: ingest into SQLite, run AI for pending items, write results."""
    return _worker_instance.process_queue_once()

# ── Entry Point ─────────────────────────────────────────────────────────────
if __name__ == "__main__":
    _worker_instance.run_forever()
