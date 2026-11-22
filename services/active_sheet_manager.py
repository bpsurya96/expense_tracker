"""
Active Spreadsheet Manager
Single source of truth for the active Google Spreadsheet ID across all services,
worker polling loops, Streamlit analytics, and Google Apps Script.
"""

import os
import json
import sqlite3
import requests
from typing import Optional, Dict, Any
from pathlib import Path

from config import (
    SHEET_ID,
    DB_PATH,
    APPS_SCRIPT_URL,
    SMS_SECRET
)
from database.connection import get_db_connection

class ActiveSpreadsheetManager:
    def __init__(self, db_path: str = DB_PATH):
        self.db_path = db_path
        self._cached_sheet_id: Optional[str] = None

    def get_active_sheet_id(self) -> str:
        """
        Retrieves the authoritative active spreadsheet ID.
        Priority:
        1. Database monthly_sheet_history (latest COMPLETED record with is_active=1 or highest id)
        2. In-memory cache
        3. Environment variable / config SHEET_ID
        """
        try:
            conn = get_db_connection(self.db_path)
            try:
                cur = conn.cursor()
                # Check for explicit is_active = 1
                cur.execute("""
                    SELECT new_spreadsheet_id, active_spreadsheet_id
                    FROM monthly_sheet_history
                    WHERE rollover_status = 'COMPLETED' AND is_active = 1
                    ORDER BY id DESC
                    LIMIT 1
                """)
                row = cur.fetchone()
                if not row:
                    # Fallback to latest COMPLETED record
                    cur.execute("""
                        SELECT new_spreadsheet_id, active_spreadsheet_id
                        FROM monthly_sheet_history
                        WHERE rollover_status = 'COMPLETED'
                        ORDER BY id DESC
                        LIMIT 1
                    """)
                    row = cur.fetchone()

                if row:
                    active_id = row["new_spreadsheet_id"] or row["active_spreadsheet_id"]
                    if active_id and active_id.strip():
                        self._cached_sheet_id = active_id.strip()
                        return self._cached_sheet_id
            finally:
                conn.close()
        except Exception:
            # Fall through if db unavailable or table not created yet
            pass

        if self._cached_sheet_id:
            return self._cached_sheet_id

        # Fallback to config / env
        return os.getenv("SHEET_ID", SHEET_ID)

    def set_active_sheet_id(
        self,
        new_sheet_id: str,
        month_key: str,
        update_apps_script: bool = True
    ) -> Dict[str, Any]:
        """
        Updates the active spreadsheet ID in SQLite and pushes the update to Google Apps Script.
        Returns dict with status, including whether Apps Script sync succeeded.
        """
        if not new_sheet_id or not new_sheet_id.strip():
            raise ValueError("new_sheet_id cannot be empty")

        new_sheet_id = new_sheet_id.strip()
        result = {
            "ok": True,
            "sheet_id": new_sheet_id,
            "apps_script_updated": False,
            "error": None
        }

        # 1. Update Apps Script Script Properties if requested and URL configured
        if update_apps_script and APPS_SCRIPT_URL and SMS_SECRET:
            try:
                resp = requests.post(
                    APPS_SCRIPT_URL,
                    json={
                        "source": "pc_worker",
                        "action": "update_active_sheet_id",
                        "sheet_id": new_sheet_id,
                        "secret": SMS_SECRET
                    },
                    timeout=20
                )
                data = resp.json()
                if data.get("ok"):
                    result["apps_script_updated"] = True
                else:
                    result["apps_script_updated"] = False
                    result["apps_script_error"] = data.get("error", "Apps Script update failed")
            except Exception as exc:
                result["apps_script_updated"] = False
                result["apps_script_error"] = str(exc)

        # 2. Update cache
        self._cached_sheet_id = new_sheet_id

        # 3. Update database is_active flag
        try:
            conn = get_db_connection(self.db_path)
            try:
                cur = conn.cursor()
                cur.execute("UPDATE monthly_sheet_history SET is_active = 0;")
                cur.execute("""
                    UPDATE monthly_sheet_history
                    SET is_active = 1
                    WHERE month_key = ? OR new_spreadsheet_id = ? OR active_spreadsheet_id = ?;
                """, (month_key, new_sheet_id, new_sheet_id))
                conn.commit()
            finally:
                conn.close()
        except Exception as db_exc:
            result["db_note"] = str(db_exc)

        return result
