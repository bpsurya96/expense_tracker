"""
Monthly Backup and Archival Service
Provides comprehensive, verifiable monthly backups for:
1. Google Sheets (Google Drive copy and local JSON snapshot)
2. SQLite Database (WAL-safe conn.backup(), PRAGMA quick_check, SHA-256, and Drive upload)
3. Monthly Bills & Receipts (Collection from Drive, ZIP archive with manifest.json, CRC32 testzip(), and Drive upload)
4. Controlled, non-destructive operational sheet clearing with strict safeguards.
"""

import os
import sys
import json
import time
import base64
import zipfile
import hashlib
import sqlite3
import tempfile
import requests
from pathlib import Path
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional, Tuple

import gspread
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload, MediaIoBaseDownload
import io

from config import (
    SERVICE_ACCOUNT_FILE,
    SHEET_ID,
    DB_PATH,
    REPO_ROOT,
    APPS_SCRIPT_URL,
    SMS_SECRET,
    INBOX_SHEET_NAME,
    APPROVED_SHEET_NAME,
    BILLS_ROOT_FOLDER_ID,
    BACKUPS_FOLDER_ID
)
from database.connection import get_db_connection, init_db
from database.repositories.audit_repository import AuditRepository
from database.repositories.transaction_repository import TransactionRepository
from services.google_sheets_service import GoogleSheetsService, INBOX_HEADERS, APPROVED_HEADERS
from services.active_sheet_manager import ActiveSpreadsheetManager
from services.monthly_rollover_service import RolloverConcurrencyLock


def compute_sha256(file_path: Path) -> str:
    """Computes SHA-256 checksum of a file."""
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def _count_approved_rows_for_month(approved_rows: List[List[Any]], month_key: str) -> int:
    """Count data rows in the Approved sheet belonging to target month_key (YYYY-MM)."""
    if not approved_rows or len(approved_rows) <= 1:
        return 0
    header = [str(h).strip().lower() for h in approved_rows[0]]
    date_idx = header.index("date") if "date" in header else 1
    month_idx = header.index("month") if "month" in header else 10

    count = 0
    for row in approved_rows[1:]:
        if not row or not any(str(cell).strip() for cell in row):
            continue
        row_date = str(row[date_idx]).strip() if date_idx < len(row) else ""
        row_month = str(row[month_idx]).strip() if month_idx < len(row) else ""
        if row_month[:7] == month_key or row_date[:7] == month_key:
            count += 1
    return count


class MonthlyBackupService:
    def __init__(
        self,
        db_path: str = DB_PATH,
        service_account_file: str = SERVICE_ACCOUNT_FILE
    ):
        self.db_path = db_path
        self.service_account_file = service_account_file
        init_db(self.db_path)
        self.conn = get_db_connection(self.db_path)
        self.audit_repo = AuditRepository(self.conn)
        self.txn_repo = TransactionRepository(self.conn)
        self.active_sheet_mgr = ActiveSpreadsheetManager(self.db_path)
        self._sheets_init_error: Optional[str] = None
        try:
            self.sheets_svc = GoogleSheetsService(self.service_account_file)
            self.drive = self.sheets_svc.drive
            self.gc = self.sheets_svc.gc
        except Exception as exc:
            self.sheets_svc = None
            self.drive = None
            self.gc = None
            self._sheets_init_error = str(exc)

        self.backups_dir = REPO_ROOT / "data" / "backups"
        self.backups_dir.mkdir(parents=True, exist_ok=True)
        self.lock_file = REPO_ROOT / "data" / "backup_service.lock"

    def get_current_active_sheet_id(self) -> str:
        """Returns the authoritative active spreadsheet ID."""
        return self.active_sheet_mgr.get_active_sheet_id()

    # ── Drive Folder Management ─────────────────────────────────────────────
    def get_or_create_drive_folder(self, folder_name: str, parent_id: Optional[str] = None) -> Optional[str]:
        """Finds or creates a folder in Google Drive."""
        try:
            q = f"name='{folder_name}' and mimeType='application/vnd.google-apps.folder' and trashed=false"
            if parent_id:
                q += f" and '{parent_id}' in parents"
            res = self.drive.files().list(q=q, fields="files(id)").execute().get("files", [])
            if res:
                return res[0]["id"]
            meta = {
                "name": folder_name,
                "mimeType": "application/vnd.google-apps.folder"
            }
            if parent_id:
                meta["parents"] = [parent_id]
            created = self.drive.files().create(body=meta, fields="id").execute()
            return created.get("id")
        except Exception as e:
            print(f"Warning: Could not get/create Drive folder '{folder_name}': {e}")
            return None

    def get_backup_drive_folder(self, year: Optional[str] = None) -> Optional[str]:
        """
        Determines the destination folder in Google Drive for monthly backups.
        Priority:
        1. BACKUPS_FOLDER_ID environment variable
        2. 'Backups' subfolder inside BILLS_ROOT_FOLDER_ID
        3. 'Backups' folder in Drive root
        Optionally creates a {year} subfolder inside it.
        """
        root_backup_id = None
        if BACKUPS_FOLDER_ID and BACKUPS_FOLDER_ID.strip():
            root_backup_id = BACKUPS_FOLDER_ID.strip()
        elif BILLS_ROOT_FOLDER_ID and BILLS_ROOT_FOLDER_ID.strip():
            root_backup_id = self.get_or_create_drive_folder("Backups", parent_id=BILLS_ROOT_FOLDER_ID.strip())
        else:
            root_backup_id = self.get_or_create_drive_folder("Expense_Tracker_Backups")

        if root_backup_id and year:
            year_folder_id = self.get_or_create_drive_folder(year, parent_id=root_backup_id)
            return year_folder_id or root_backup_id
        return root_backup_id

    def _upload_file_to_drive(
        self,
        local_path: Path,
        filename: str,
        mime_type: str,
        year_str: str
    ) -> Tuple[Optional[str], Optional[str], bool, Optional[str]]:
        """
        Uploads a binary backup artifact (.db or .zip) to Google Drive.
        Prefers the Apps Script Web App relay (which runs as the user with personal Drive quota)
        to avoid Service Account 403 storageQuotaExceeded errors on personal My Drive folders.
        Falls back to direct Drive API (supporting Shared Drives) if relay is unavailable.
        """
        drive_file_id: Optional[str] = None
        drive_url: Optional[str] = None
        drive_ok = False
        drive_error: Optional[str] = None

        file_size = local_path.stat().st_size if local_path.exists() else 0
        # 1. Try Apps Script relay first (user storage quota; safe up to ~35 MB binary)
        if APPS_SCRIPT_URL and SMS_SECRET and file_size <= 35 * 1024 * 1024:
            try:
                encoded = base64.b64encode(local_path.read_bytes()).decode("ascii")
                resp = requests.post(
                    APPS_SCRIPT_URL,
                    json={
                        "source": "pc_worker",
                        "action": "upload_backup_file",
                        "filename": filename,
                        "mime_type": mime_type,
                        "folder_id": BACKUPS_FOLDER_ID or "",
                        "bills_root_folder_id": BILLS_ROOT_FOLDER_ID or "",
                        "year": year_str,
                        "content_base64": encoded,
                        "secret": SMS_SECRET,
                    },
                    timeout=60,
                ).json()
                if resp.get("ok") and resp.get("file_id"):
                    drive_file_id = resp.get("file_id")
                    drive_url = resp.get("web_view_link")
                    drive_ok = bool(resp.get("verified", True))
                    if self.drive and drive_file_id:
                        try:
                            meta = self.drive.files().get(
                                fileId=drive_file_id, fields="id, trashed", supportsAllDrives=True
                            ).execute()
                            drive_ok = bool(meta.get("id")) and not bool(meta.get("trashed", False))
                        except Exception:
                            # If folder isn't shared with Service Account yet, trust Apps Script DriveApp verification
                            drive_ok = bool(resp.get("verified", False))
                    return drive_file_id, drive_url, drive_ok, None if drive_ok else "Apps Script Drive verification failed."
                else:
                    relay_err = resp.get("error") or "Apps Script upload_backup_file action failed"
                    drive_error = f"Apps Script relay note: {relay_err}"
            except Exception as relay_exc:
                drive_error = f"Apps Script relay error: {relay_exc}"

        # 2. Fallback to direct Drive API (succeeds for Shared Drives)
        if not self.drive:
            return None, None, False, drive_error or self._sheets_init_error or "Google Drive client unavailable."

        try:
            drive_folder_id = self.get_backup_drive_folder(year=year_str)
            media = MediaFileUpload(str(local_path), mimetype=mime_type, resumable=True)
            body: Dict[str, Any] = {"name": filename}
            if drive_folder_id:
                body["parents"] = [drive_folder_id]

            created = self.drive.files().create(
                body=body,
                media_body=media,
                fields="id, name, webViewLink",
                supportsAllDrives=True,
            ).execute()
            drive_file_id = created.get("id")
            drive_url = created.get("webViewLink")
            if drive_file_id:
                meta = self.drive.files().get(
                    fileId=drive_file_id, fields="id, trashed", supportsAllDrives=True
                ).execute()
                drive_ok = bool(meta.get("id")) and not bool(meta.get("trashed", False))
                drive_error = None if drive_ok else "Uploaded file could not be verified on Google Drive."
            else:
                drive_error = "Google Drive upload returned no file ID."
        except Exception as up_err:
            err_str = str(up_err)
            if "storageQuotaExceeded" in err_str:
                drive_error = (
                    "Service Accounts have 0 GB personal Drive quota. "
                    "Re-deploy updated scripts/apps_script.js as a New Version in Google Apps Script "
                    "so backups upload using your personal Drive quota (or use a Google Shared Drive)."
                )
            else:
                drive_error = err_str
            print(f"Drive upload note for {filename}: {up_err}")

        return drive_file_id, drive_url, drive_ok, drive_error

    # ── Component 1: Spreadsheet Backup ─────────────────────────────────────
    def backup_spreadsheet(
        self,
        month_key: str,
        sheet_id: Optional[str] = None,
        upload_to_drive: bool = True
    ) -> Dict[str, Any]:
        """
        Creates an exact, independent copy of the operational Google Spreadsheet:
        1. Local JSON snapshot (in data/backups/) containing all cell values, row counts, and metadata.
        2. Google Drive spreadsheet copy (Expense_Tracker_Spreadsheet_Backup_YYYY_MM) when upload_to_drive=True.
        3. Comprehensive validation of sheet existence, row counts, SHA-256, and Drive verification.
        """
        target_sheet_id = sheet_id or self.get_current_active_sheet_id()
        backup_name = f"Expense_Tracker_Spreadsheet_Backup_{month_key.replace('-', '_')}"
        year_str = month_key.split("-")[0] if "-" in month_key else datetime.now().strftime("%Y")

        if not self.sheets_svc:
            return {
                "ok": False,
                "local_ok": False,
                "drive_ok": False,
                "drive_error": self._sheets_init_error or "Google Sheets client unavailable.",
                "error": self._sheets_init_error or "Google Sheets client unavailable.",
                "backup_name": backup_name,
                "month_key": month_key,
                "source_sheet_id": target_sheet_id,
                "inbox_rows_copied": 0,
                "approved_rows_copied": 0,
            }

        try:
            wb = self.sheets_svc.get_spreadsheet(target_sheet_id)
            worksheets = wb.worksheets()
        except Exception as sheet_err:
            return {
                "ok": False,
                "local_ok": False,
                "drive_ok": False,
                "drive_error": str(sheet_err),
                "error": str(sheet_err),
                "backup_name": backup_name,
                "month_key": month_key,
                "source_sheet_id": target_sheet_id,
                "inbox_rows_copied": 0,
                "approved_rows_copied": 0,
            }

        # 1. Local JSON snapshot
        snapshot_file = self.backups_dir / f"{backup_name}.json"
        snapshot_data: Dict[str, Any] = {
            "backup_name": backup_name,
            "month_key": month_key,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_sheet_id": wb.id,
            "source_sheet_title": getattr(wb, "title", "Expense_Tracker"),
            "worksheets": {}
        }

        tab_counts: Dict[str, int] = {}
        for ws in worksheets:
            vals = ws.get_all_values()
            snapshot_data["worksheets"][ws.title] = vals
            tab_counts[ws.title] = len(vals)

        inbox_ws = self.sheets_svc.get_inbox_sheet(wb)
        approved_ws = self.sheets_svc.get_approved_sheet(wb)
        snapshot_data["inbox_queue"] = inbox_ws.get_all_values()
        snapshot_data["approved"] = approved_ws.get_all_values()

        with open(snapshot_file, "w", encoding="utf-8") as f:
            json.dump(snapshot_data, f, indent=2)

        snapshot_hash = compute_sha256(snapshot_file)
        snapshot_sha_file = self.backups_dir / f"{backup_name}.json.sha256"
        snapshot_sha_file.write_text(f"{snapshot_hash}  {snapshot_file.name}\n", encoding="utf-8")

        # 2. Google Drive Copy (when requested)
        drive_backup_id = None
        drive_backup_url = None
        drive_ok = False
        drive_error: Optional[str] = None

        if upload_to_drive:
            drive_folder_id = self.get_backup_drive_folder(year=year_str)
            apps_script_verified = False

            # Try Apps Script relay first (user quota)
            if APPS_SCRIPT_URL and SMS_SECRET:
                try:
                    resp = requests.post(
                        APPS_SCRIPT_URL,
                        json={
                            "source": "pc_worker",
                            "action": "monthly_backup",
                            "backup_name": backup_name,
                            "sheet_id": wb.id,
                            "folder_id": BACKUPS_FOLDER_ID or "",
                            "bills_root_folder_id": BILLS_ROOT_FOLDER_ID or "",
                            "year": year_str,
                            "secret": SMS_SECRET
                        },
                        timeout=30
                    ).json()
                    if resp.get("ok"):
                        drive_backup_id = resp.get("backup_id")
                        drive_backup_url = resp.get("backup_url")
                        apps_script_verified = bool(resp.get("verified", True))
                except Exception as e:
                    drive_error = str(e)
                    print(f"Apps Script spreadsheet backup notice (falling back to direct Drive API): {e}")

            # Fallback to direct Drive API copy
            if not drive_backup_id and self.drive:
                try:
                    copy_body: Dict[str, Any] = {"name": backup_name}
                    if drive_folder_id:
                        copy_body["parents"] = [drive_folder_id]

                    copied = self.drive.files().copy(
                        fileId=wb.id,
                        body=copy_body,
                        fields="id, name, webViewLink",
                        supportsAllDrives=True,
                    ).execute()
                    drive_backup_id = copied.get("id")
                    drive_backup_url = copied.get("webViewLink")
                except Exception as direct_err:
                    drive_error = str(direct_err)
                    print(f"Direct Drive spreadsheet copy note: {direct_err}")

            if drive_backup_id and self.drive:
                try:
                    meta = self.drive.files().get(
                        fileId=drive_backup_id, fields="id, name, trashed", supportsAllDrives=True
                    ).execute()
                    drive_ok = bool(meta.get("id")) and not bool(meta.get("trashed", False))
                    if not drive_ok:
                        drive_error = "Drive spreadsheet copy is missing or trashed."
                except Exception as ver_err:
                    if apps_script_verified:
                        drive_ok = True
                    else:
                        drive_ok = False
                        drive_error = f"Drive copy verification failed: {ver_err}"
            elif drive_backup_id and apps_script_verified:
                drive_ok = True
            elif not drive_error:
                drive_error = "Google Drive spreadsheet backup was not created."

        local_ok = snapshot_file.exists() and snapshot_file.stat().st_size > 0
        if local_ok:
            stored_hash = snapshot_sha_file.read_text(encoding="utf-8").split()[0]
            local_ok = (stored_hash == compute_sha256(snapshot_file))

        return {
            "ok": local_ok,
            "local_ok": local_ok,
            "drive_ok": drive_ok,
            "drive_error": drive_error,
            "backup_name": backup_name,
            "month_key": month_key,
            "source_sheet_id": wb.id,
            "local_snapshot_path": str(snapshot_file),
            "snapshot_sha256": snapshot_hash,
            "snapshot_size_bytes": snapshot_file.stat().st_size if snapshot_file.exists() else 0,
            "drive_backup_id": drive_backup_id,
            "drive_backup_url": drive_backup_url,
            "tab_counts": tab_counts,
            "inbox_rows_copied": len(snapshot_data["inbox_queue"]),
            "approved_rows_copied": len(snapshot_data["approved"]),
            "approved_rows_for_month": _count_approved_rows_for_month(snapshot_data["approved"], month_key),
        }

    # ── Component 2: SQLite Database Backup ─────────────────────────────────
    def backup_sqlite_database(
        self,
        month_key: str,
        upload_to_drive: bool = True
    ) -> Dict[str, Any]:
        """
        Safely backs up the permanent SQLite database:
        1. Uses sqlite3.Connection.backup() for WAL-safe, online point-in-time consistency.
        2. Verifies integrity using PRAGMA quick_check.
        3. Compares source vs backup row counts across all tables.
        4. Calculates and saves a SHA-256 checksum file.
        5. Uploads the verified .db backup to Google Drive.
        """
        year_str = month_key.split("-")[0] if "-" in month_key else datetime.now().strftime("%Y")
        backup_filename = f"Expense_Tracker_DB_Backup_{month_key.replace('-', '_')}.db"
        target_path = self.backups_dir / backup_filename

        # 1. WAL-safe online backup
        target_conn = sqlite3.connect(str(target_path))
        try:
            self.conn.backup(target_conn, pages=100)
        finally:
            target_conn.close()

        # 2. Integrity Verification
        quick_check_res = "error"
        verify_conn = sqlite3.connect(str(target_path))
        backup_counts: Dict[str, int] = {}
        source_counts: Dict[str, int] = {}

        try:
            cur_v = verify_conn.cursor()
            cur_v.execute("PRAGMA quick_check;")
            quick_check_res = cur_v.fetchone()[0]

            # Verify row counts
            cur_v.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';")
            tables = [r[0] for r in cur_v.fetchall()]
            for t in tables:
                cur_v.execute(f"SELECT COUNT(*) FROM {t};")
                backup_counts[t] = cur_v.fetchone()[0]

            cur_s = self.conn.cursor()
            for t in tables:
                cur_s.execute(f"SELECT COUNT(*) FROM {t};")
                source_counts[t] = cur_s.fetchone()[0]
        finally:
            verify_conn.close()

        if quick_check_res != "ok":
            raise RuntimeError(f"SQLite backup failed PRAGMA quick_check: {quick_check_res}")

        # 3. Compute and validate SHA-256 Checksum
        file_hash = compute_sha256(target_path)
        checksum_file = self.backups_dir / f"{backup_filename}.sha256"
        with open(checksum_file, "w", encoding="utf-8") as f:
            f.write(f"{file_hash}  {backup_filename}\n")

        stored_hash = checksum_file.read_text(encoding="utf-8").split()[0].strip()
        checksum_verified = (stored_hash == compute_sha256(target_path))

        table_counts_match = (
            bool(source_counts)
            and set(backup_counts.keys()) == set(source_counts.keys())
            and all(backup_counts.get(t) == source_counts.get(t) for t in source_counts)
        )

        # 4. Upload to Google Drive and verify (via Apps Script user quota or Drive API)
        drive_file_id = None
        drive_view_link = None
        drive_ok = False
        drive_error: Optional[str] = None

        if upload_to_drive:
            drive_file_id, drive_view_link, drive_ok, drive_error = self._upload_file_to_drive(
                target_path, backup_filename, "application/x-sqlite3", year_str
            )

        is_valid = (
            quick_check_res == "ok"
            and target_path.exists()
            and target_path.stat().st_size > 0
            and checksum_verified
            and table_counts_match
        )

        return {
            "ok": is_valid,
            "local_ok": target_path.exists() and target_path.stat().st_size > 0,
            "integrity_ok": quick_check_res == "ok",
            "checksum_verified": checksum_verified,
            "table_counts_match": table_counts_match,
            "drive_ok": drive_ok,
            "drive_error": drive_error,
            "backup_filename": backup_filename,
            "backup_path": str(target_path),
            "checksum_path": str(checksum_file),
            "file_size_bytes": target_path.stat().st_size,
            "sha256": file_hash,
            "quick_check": quick_check_res,
            "source_counts": source_counts,
            "backup_counts": backup_counts,
            "drive_file_id": drive_file_id,
            "drive_url": drive_view_link
        }

    # ── Component 3: Monthly Bill ZIP Archiver ──────────────────────────────
    def backup_monthly_bills(
        self,
        month_key: str,
        upload_to_drive: bool = True
    ) -> Dict[str, Any]:
        """
        Collects all bills and receipts associated with the specified month:
        1. Queries SQLite for transactions with bill_file_id in month_key.
        2. Downloads files from Google Drive using MediaIoBaseDownload.
        3. Preserves original filenames and extensions.
        4. Generates an internal manifest.json linking transaction IDs, Drive file IDs,
           amounts, merchants, and SHA-256 hashes.
        5. Packages all files into Expense_Tracker_Bills_Backup_YYYY_MM.zip.
        6. Validates archive integrity with zipfile.ZipFile.testzip().
        7. Uploads the ZIP archive to Google Drive.
        """
        year_str = month_key.split("-")[0] if "-" in month_key else datetime.now().strftime("%Y")
        zip_filename = f"Expense_Tracker_Bills_Backup_{month_key.replace('-', '_')}.zip"
        zip_target_path = self.backups_dir / zip_filename

        cur = self.conn.cursor()
        cur.execute("""
            SELECT txn_id, transaction_date, sms_timestamp, final_amount, sms_amount,
                   merchant, category, bill_file_id, bill_link
            FROM transactions
            WHERE (month_key = ? OR transaction_date LIKE ? OR sms_timestamp LIKE ?)
              AND bill_file_id IS NOT NULL AND TRIM(bill_file_id) != ''
            ORDER BY COALESCE(transaction_date, sms_timestamp) ASC;
        """, (month_key, f"{month_key}%", f"{month_key}%"))
        rows = [dict(r) for r in cur.fetchall()]

        manifest_entries: List[Dict[str, Any]] = []
        temp_dir = tempfile.TemporaryDirectory()

        try:
            downloaded_files: List[Tuple[Path, str]] = []

            for r in rows:
                txn_id = r["txn_id"]
                file_id = r["bill_file_id"].strip()
                amt = r.get("final_amount") or r.get("sms_amount") or 0
                merch = r.get("merchant") or "Unknown"
                safe_merch = "".join(c if c.isalnum() else "_" for c in merch)[:25].strip("_")
                txn_date = str(r.get("transaction_date") or r.get("sms_timestamp") or "")[:10] or "unknown_date"

                entry: Dict[str, Any] = {
                    "txn_id": txn_id,
                    "bill_file_id": file_id,
                    "date": txn_date,
                    "amount": amt,
                    "merchant": merch,
                    "bill_link": r.get("bill_link", ""),
                    "status": "PENDING"
                }

                # Download file from Drive
                if not self.drive:
                    entry["status"] = "MISSING_IN_DRIVE"
                    entry["error"] = self._sheets_init_error or "Google Drive client unavailable."
                else:
                    try:
                        file_meta = self.drive.files().get(fileId=file_id, fields="name, mimeType").execute()
                        orig_name = file_meta.get("name", f"{txn_id}.jpg")
                        ext = Path(orig_name).suffix or ".jpg"

                        archive_member_name = f"{txn_date}_{int(round(float(amt)))}_{safe_merch}_{txn_id}{ext}"
                        local_dest = Path(temp_dir.name) / archive_member_name

                        req = self.drive.files().get_media(fileId=file_id)
                        buf = io.BytesIO()
                        downloader = MediaIoBaseDownload(buf, req)
                        done = False
                        while not done:
                            _, done = downloader.next_chunk()

                        buf.seek(0)
                        with open(local_dest, "wb") as f_out:
                            f_out.write(buf.read())

                        file_sha = compute_sha256(local_dest)
                        entry["filename"] = archive_member_name
                        entry["original_name"] = orig_name
                        entry["sha256"] = file_sha
                        entry["file_size_bytes"] = local_dest.stat().st_size
                        entry["status"] = "ARCHIVED"
                        downloaded_files.append((local_dest, archive_member_name))
                    except Exception as down_err:
                        print(f"Warning: Could not download bill {file_id} for txn {txn_id}: {down_err}")
                        entry["status"] = "MISSING_IN_DRIVE"
                        entry["error"] = str(down_err)

                manifest_entries.append(entry)

            missing_bills = [
                {
                    "txn_id": e["txn_id"],
                    "bill_file_id": e["bill_file_id"],
                    "error": e.get("error", "Missing in Drive"),
                }
                for e in manifest_entries
                if e.get("status") != "ARCHIVED"
            ]

            # Write manifest.json
            manifest_path = Path(temp_dir.name) / "manifest.json"
            manifest_data = {
                "archive_name": zip_filename,
                "month_key": month_key,
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "total_bills_expected": len(rows),
                "total_bills_archived": len(downloaded_files),
                "total_bills_missing": len(missing_bills),
                "bills": manifest_entries
            }
            with open(manifest_path, "w", encoding="utf-8") as f_m:
                json.dump(manifest_data, f_m, indent=2)

            # Build ZIP archive
            with zipfile.ZipFile(zip_target_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.write(manifest_path, arcname="manifest.json")
                for file_path, arcname in downloaded_files:
                    zf.write(file_path, arcname=arcname)

            # Validate ZIP integrity
            with zipfile.ZipFile(zip_target_path, "r") as zf:
                bad_file = zf.testzip()
                zip_member_count = len(zf.namelist())

            testzip_ok = (bad_file is None)

            # Upload to Google Drive (via Apps Script user quota or Drive API)
            drive_file_id = None
            drive_url = None
            drive_ok = False
            drive_error: Optional[str] = None
            if upload_to_drive:
                drive_file_id, drive_url, drive_ok, drive_error = self._upload_file_to_drive(
                    zip_target_path, zip_filename, "application/zip", year_str
                )

            missing_count = len(missing_bills)
            all_archived = (missing_count == 0)

            return {
                "ok": testzip_ok and zip_target_path.exists() and all_archived,
                "zip_integrity_ok": testzip_ok and zip_target_path.exists(),
                "all_receipts_archived": all_archived,
                "drive_ok": drive_ok,
                "drive_error": drive_error,
                "archive_filename": zip_filename,
                "archive_path": str(zip_target_path),
                "file_size_bytes": zip_target_path.stat().st_size if zip_target_path.exists() else 0,
                "member_count": zip_member_count,
                "expected_bill_count": len(rows),
                "archived_bill_count": len(downloaded_files),
                "missing_bill_count": missing_count,
                "missing_bills": missing_bills,
                "testzip_result": "ok" if testzip_ok else f"Corrupt file: {bad_file}",
                "drive_file_id": drive_file_id,
                "drive_url": drive_url,
                "manifest": manifest_entries
            }
        finally:
            temp_dir.cleanup()

    # ── Component 4: Controlled Operational Sheet Cleansing ─────────────────
    def clear_operational_sheets(
        self,
        sheet_id: Optional[str] = None,
        preserve_pending_inbox: bool = True
    ) -> Dict[str, Any]:
        """
        Safely clears operational Google Sheets data rows while preserving headers, formatting,
        and pending transactions:
        1. 'Approved' Tab: All expense data rows (A2:M{last}) are cleared. Row 1 headers remain.
        2. 'Inbox Queue' Tab: Rows with status 'APPROVED' or 'IGNORED' are cleared.
           Rows with status 'WAITING_INPUT', 'READY_FOR_AI', 'PROCESSING', or 'PENDING_APPROVAL'
           are strictly preserved!
        """
        target_sheet_id = sheet_id or self.get_current_active_sheet_id()
        wb = self.sheets_svc.get_spreadsheet(target_sheet_id)

        inbox_ws = self.sheets_svc.get_inbox_sheet(wb)
        approved_ws = self.sheets_svc.get_approved_sheet(wb)

        # 1. Clear Approved Tab data rows
        app_rows = approved_ws.get_all_values()
        approved_rows_cleared = 0
        if len(app_rows) > 1:
            approved_rows_cleared = len(app_rows) - 1
            # Clear range A2:M{last_row}
            max_cols = max(len(APPROVED_HEADERS), len(app_rows[0]))
            end_col_char = chr(ord('A') + min(max_cols - 1, 25))
            clear_range = f"A2:{end_col_char}{len(app_rows)}"
            approved_ws.batch_clear([clear_range])

        # 2. Clear Inbox Queue Tab completed rows, preserving pending rows
        inbox_rows = inbox_ws.get_all_values()
        inbox_completed_cleared = 0
        inbox_pending_retained = 0
        retained_rows: List[List[str]] = []

        if len(inbox_rows) > 1:
            header = [h.strip().lower() for h in inbox_rows[0]]
            status_idx = header.index("status") if "status" in header else 15

            for r in inbox_rows[1:]:
                st = (r[status_idx] if len(r) > status_idx else "").strip().upper()
                if st in ["WAITING_INPUT", "READY_FOR_AI", "PROCESSING", "PENDING_APPROVAL"]:
                    if preserve_pending_inbox:
                        retained_rows.append(r)
                        inbox_pending_retained += 1
                    else:
                        inbox_completed_cleared += 1
                else:
                    inbox_completed_cleared += 1

            # Clear all data rows
            max_inbox_cols = max(len(INBOX_HEADERS), len(inbox_rows[0]))
            inbox_end_char = chr(ord('A') + min(max_inbox_cols - 1, 25))
            inbox_clear_range = f"A2:{inbox_end_char}{len(inbox_rows)}"
            inbox_ws.batch_clear([inbox_clear_range])

            # Re-insert preserved pending rows if any
            if retained_rows and preserve_pending_inbox:
                inbox_ws.append_rows(retained_rows, value_input_option="USER_ENTERED")

        # Re-verify sheet structures post clearing
        post_app_len = len(approved_ws.get_all_values())
        post_inbox_len = len(inbox_ws.get_all_values())

        return {
            "ok": True,
            "sheet_id": target_sheet_id,
            "approved_rows_cleared": approved_rows_cleared,
            "post_approved_row_count": post_app_len,
            "inbox_completed_cleared": inbox_completed_cleared,
            "inbox_pending_retained": inbox_pending_retained,
            "post_inbox_row_count": post_inbox_len
        }

    # ── Master Verification & Full Execution Gate ───────────────────────────
    def run_full_monthly_backup(
        self,
        month_key: str,
        clear_sheets: bool = False,
        upload_to_drive: bool = True,
        force: bool = False
    ) -> Dict[str, Any]:
        """
        Executes the full tri-component monthly backup process:
        1. Spreadsheet Backup (Drive copy + local JSON).
        2. SQLite Database Backup (WAL-safe + quick_check + SHA-256 + Drive upload).
        3. Monthly Bill Archive (ZIP + manifest.json + testzip + Drive upload).
        4. Multi-Point Verification Gate.
        5. Controlled Sheet Cleansing (ONLY if clear_sheets=True and ALL verifications pass).
        6. Audit logging into monthly_sheet_history and application_logs.
        """
        # Concurrency Lock
        lock = RolloverConcurrencyLock(self.lock_file)
        lock.acquire()

        try:
            active_sheet_id = self.get_current_active_sheet_id()
            now_iso = datetime.now(timezone.utc).isoformat()

            # Record In-Progress Audit Log
            self.audit_repo.record_monthly_rollover(
                month_key=month_key,
                active_spreadsheet_id=active_sheet_id,
                backup_spreadsheet_id=None,
                new_spreadsheet_id=active_sheet_id,
                rollover_status="IN_PROGRESS"
            )

            # Step 1: Backup Spreadsheet
            sheet_backup = self.backup_spreadsheet(
                month_key, sheet_id=active_sheet_id, upload_to_drive=upload_to_drive
            ) if hasattr(self.backup_spreadsheet, "__call__") else {"ok": False}

            # Step 2: Backup SQLite DB
            try:
                db_backup = self.backup_sqlite_database(month_key, upload_to_drive=upload_to_drive)
            except Exception as db_exc:
                db_backup = {
                    "ok": False,
                    "local_ok": False,
                    "integrity_ok": False,
                    "drive_ok": False,
                    "quick_check": str(db_exc),
                    "error": str(db_exc),
                }

            # Step 3: Backup Monthly Bills
            bills_backup = self.backup_monthly_bills(month_key, upload_to_drive=upload_to_drive)

            # Step 4: Multi-Point Verification Gate
            validation_errors: List[str] = []
            if not sheet_backup.get("ok"):
                validation_errors.append("Spreadsheet backup validation failed.")
            if not db_backup.get("ok") or db_backup.get("quick_check") != "ok":
                validation_errors.append(f"SQLite DB integrity check failed: {db_backup.get('quick_check')}")
            if bills_backup.get("testzip_result") != "ok":
                validation_errors.append(f"Bill ZIP archive verification failed: {bills_backup.get('testzip_result')}")
            missing_bills_cnt = int(bills_backup.get("missing_bill_count") or 0)
            if missing_bills_cnt > 0:
                validation_errors.append(
                    f"Missing {missing_bills_cnt} expected receipt file(s) from archive."
                )
            elif not bills_backup.get("ok"):
                validation_errors.append(f"Bill ZIP archive verification failed: {bills_backup.get('testzip_result')}")

            if upload_to_drive:
                drive_failures = []
                if not db_backup.get("drive_ok"):
                    drive_failures.append(f"SQLite Drive upload ({db_backup.get('drive_error') or 'unverified'})")
                if not sheet_backup.get("drive_ok"):
                    drive_failures.append(f"Spreadsheet Drive copy ({sheet_backup.get('drive_error') or 'unverified'})")
                if not bills_backup.get("drive_ok"):
                    drive_failures.append(f"Receipts ZIP Drive upload ({bills_backup.get('drive_error') or 'unverified'})")
                if drive_failures:
                    validation_errors.append(
                        "Google Drive cloud verification incomplete: " + "; ".join(drive_failures)
                    )

            # Reconcile DB record count against Sheet Approved count (when sheet snapshot succeeded)
            cur = self.conn.cursor()
            cur.execute("""
                SELECT COUNT(*) FROM transactions
                WHERE (month_key = ? OR transaction_date LIKE ?) AND status = 'APPROVED' AND is_spend = 1;
            """, (month_key, f"{month_key}%"))
            db_approved_count = cur.fetchone()[0]
            sheet_approved_count = 0
            if sheet_backup.get("ok"):
                if sheet_backup.get("approved_rows_for_month") is not None:
                    sheet_approved_count = int(sheet_backup["approved_rows_for_month"])
                elif sheet_backup.get("local_snapshot_path") and Path(sheet_backup["local_snapshot_path"]).exists():
                    try:
                        snap = json.loads(Path(sheet_backup["local_snapshot_path"]).read_text(encoding="utf-8"))
                        sheet_approved_count = _count_approved_rows_for_month(snap.get("approved", []), month_key)
                    except Exception:
                        sheet_approved_count = max(0, sheet_backup.get("approved_rows_copied", 1) - 1)
                else:
                    sheet_approved_count = max(0, sheet_backup.get("approved_rows_copied", 1) - 1)
                if db_approved_count < sheet_approved_count:
                    validation_errors.append(
                        f"Discrepancy: SQLite approved count ({db_approved_count}) is less than sheet count ({sheet_approved_count})."
                    )

            all_verified = (len(validation_errors) == 0)

            # Step 5: Conditional Operational Sheet Cleansing
            clear_result = None
            if all_verified and clear_sheets:
                clear_result = self.clear_operational_sheets(sheet_id=active_sheet_id)
            elif not all_verified and clear_sheets:
                print("ABORTING operational sheet clearance due to validation failures!")

            # Step 6: Compute granular & overall status
            local_backup_ok = bool(db_backup.get("ok"))
            db_integrity_verified = (
                bool(db_backup.get("ok"))
                and db_backup.get("quick_check") == "ok"
                and db_backup.get("table_counts_match", True)
                and db_backup.get("checksum_verified", True)
            )
            drive_backup_ok = (
                bool(db_backup.get("drive_ok"))
                and bool(sheet_backup.get("drive_ok"))
                and bool(bills_backup.get("drive_ok"))
            ) if upload_to_drive else False
            receipt_archive_ok = bool(bills_backup.get("ok")) and missing_bills_cnt == 0

            if all_verified:
                final_status = "COMPLETED"
            elif not clear_sheets and local_backup_ok and db_integrity_verified:
                final_status = "PARTIAL"
            else:
                final_status = "FAILED"

            error_msg = "; ".join(validation_errors) if validation_errors else None

            self.audit_repo.record_monthly_rollover(
                month_key=month_key,
                active_spreadsheet_id=active_sheet_id,
                backup_spreadsheet_id=sheet_backup.get("drive_backup_id"),
                new_spreadsheet_id=active_sheet_id,
                rollover_status=final_status,
                sqlite_backup_path=db_backup.get("backup_path"),
                error_details=error_msg,
                is_active=1,
                completed_at=datetime.now(timezone.utc).isoformat() if all_verified else None,
                bills_backup_path=bills_backup.get("archive_path"),
                bills_backup_drive_id=bills_backup.get("drive_file_id"),
                sqlite_backup_drive_id=db_backup.get("drive_file_id"),
                backup_manifest=json.dumps(bills_backup.get("manifest", []))
            )

            self.audit_repo.log_app_event(
                event_type="MONTHLY_BACKUP",
                module="monthly_backup_service",
                message=f"Monthly backup for {month_key}: {final_status}",
                severity="INFO" if all_verified else ("WARNING" if final_status == "PARTIAL" else "ERROR"),
                payload=json.dumps({
                    "month_key": month_key,
                    "backup_status": final_status,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "local_backup_ok": local_backup_ok,
                    "db_integrity_verified": db_integrity_verified,
                    "spreadsheet_snapshot_ok": bool(sheet_backup.get("ok")),
                    "drive_upload_requested": upload_to_drive,
                    "drive_backup_ok": drive_backup_ok,
                    "receipt_archive_ok": receipt_archive_ok,
                    "expected_receipts_count": int(bills_backup.get("expected_bill_count") or 0),
                    "archived_receipts_count": int(bills_backup.get("archived_bill_count") or 0),
                    "missing_receipts_count": missing_bills_cnt,
                    "cleared_sheets": bool(clear_result),
                    "validation_errors": validation_errors,
                })
            )

            return {
                "ok": all_verified,
                "status": final_status,
                "month_key": month_key,
                "local_backup_ok": local_backup_ok,
                "db_integrity_verified": db_integrity_verified,
                "drive_upload_requested": upload_to_drive,
                "drive_backup_ok": drive_backup_ok,
                "receipt_archive_ok": receipt_archive_ok,
                "spreadsheet_snapshot_ok": bool(sheet_backup.get("ok")),
                "expected_receipts_count": int(bills_backup.get("expected_bill_count") or 0),
                "archived_receipts_count": int(bills_backup.get("archived_bill_count") or 0),
                "missing_receipts_count": missing_bills_cnt,
                "spreadsheet_backup": sheet_backup,
                "sqlite_backup": db_backup,
                "bills_backup": bills_backup,
                "clear_result": clear_result,
                "validation_errors": validation_errors,
                "db_approved_count": db_approved_count,
                "sheet_approved_count": sheet_approved_count
            }
        finally:
            lock.release()

    def create_monthly_backup_safe(
        self,
        month_key: str,
        upload_drive: bool = True
    ) -> Dict[str, Any]:
        """
        Safe on-demand backup triggered from the web application.
        Strictly NEVER clears operational Google Sheets rows.
        """
        return self.run_full_monthly_backup(
            month_key=month_key,
            clear_sheets=False,
            upload_to_drive=upload_drive,
            force=False
        )

    def close(self):
        """Closes SQLite connection."""
        if hasattr(self, "conn") and self.conn:
            try:
                self.conn.close()
            except Exception:
                pass

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
