"""
Audit and System Repository
Handles approval history, sync logs, monthly sheet history, category rules, and application logs.
"""

import sqlite3
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any

from backend.core.categories import (
    validate_category_strict,
    resolve_category_record,
    is_non_spend_category_marker,
)

class AuditRepository:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    # ── Approval History ──
    def log_approval(
        self,
        txn_id: str,
        previous_status: Optional[str],
        new_status: str,
        approval_action: str,
        comments: Optional[str] = None
    ) -> int:
        cur = self.conn.cursor()
        now_iso = datetime.now(timezone.utc).isoformat()
        cur.execute("""
            INSERT INTO approval_history (txn_id, previous_status, new_status, approval_action, comments, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (txn_id, previous_status, new_status, approval_action, comments, now_iso))
        self.conn.commit()
        return cur.lastrowid

    def get_approval_history(self, txn_id: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
        query = "SELECT * FROM approval_history WHERE 1=1"
        params = []
        if txn_id:
            query += " AND txn_id = ?"
            params.append(txn_id)
        query += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        cur = self.conn.cursor()
        cur.execute(query, params)
        return [dict(r) for r in cur.fetchall()]

    # ── Synchronization Logs ──
    def log_sync(
        self,
        operation: str,
        direction: str,
        status: str,
        txn_id: Optional[str] = None,
        retry_count: int = 0,
        error_message: Optional[str] = None,
        completed_at: Optional[str] = None
    ) -> int:
        cur = self.conn.cursor()
        now_iso = datetime.now(timezone.utc).isoformat()
        cur.execute("""
            INSERT INTO sync_logs (txn_id, operation, direction, status, retry_count, error_message, created_at, completed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (txn_id, operation, direction, status, retry_count, error_message, now_iso, completed_at or now_iso))
        self.conn.commit()
        return cur.lastrowid

    def get_sync_logs(self, limit: int = 50) -> List[Dict[str, Any]]:
        cur = self.conn.cursor()
        cur.execute("SELECT * FROM sync_logs ORDER BY id DESC LIMIT ?", (limit,))
        return [dict(r) for r in cur.fetchall()]

    # ── Category Rules ──
    def upsert_category_rule(
        self,
        keyword_or_vpa: str,
        default_category: str,
        auto_ignore: bool = False,
        enabled: bool = True
    ) -> int:
        cur = self.conn.cursor()
        now_iso = datetime.now(timezone.utc).isoformat()
        kw = keyword_or_vpa.strip().lower()
        if auto_ignore and is_non_spend_category_marker(default_category):
            validated_category = "Misc"
        else:
            validated_category = validate_category_strict(default_category, db_or_conn=self.conn)
        crec = resolve_category_record(validated_category, db_or_conn=self.conn)
        cat_id = crec["category_id"] if crec else "cat_misc"
        cur.execute("""
            INSERT INTO category_rules (keyword_or_vpa, default_category, category_id, auto_ignore, enabled, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(keyword_or_vpa) DO UPDATE SET
                default_category=excluded.default_category,
                category_id=excluded.category_id,
                auto_ignore=excluded.auto_ignore,
                enabled=excluded.enabled,
                updated_at=excluded.updated_at
        """, (kw, validated_category, cat_id, 1 if auto_ignore else 0, 1 if enabled else 0, now_iso, now_iso))
        self.conn.commit()
        return cur.lastrowid

    def get_category_rules(self, enabled_only: bool = True) -> List[Dict[str, Any]]:
        cur = self.conn.cursor()
        if enabled_only:
            cur.execute("SELECT * FROM category_rules WHERE enabled = 1 ORDER BY keyword_or_vpa ASC")
        else:
            cur.execute("SELECT * FROM category_rules ORDER BY keyword_or_vpa ASC")
        return [dict(r) for r in cur.fetchall()]

    # ── Monthly Sheet History ──
    def record_monthly_rollover(
        self,
        month_key: str,
        active_spreadsheet_id: str,
        backup_spreadsheet_id: Optional[str],
        new_spreadsheet_id: Optional[str],
        rollover_status: str,
        sqlite_backup_path: Optional[str] = None,
        pending_copied_count: int = 0,
        error_details: Optional[str] = None,
        is_active: int = 0,
        completed_at: Optional[str] = None,
        bills_backup_path: Optional[str] = None,
        bills_backup_drive_id: Optional[str] = None,
        sqlite_backup_drive_id: Optional[str] = None,
        backup_manifest: Optional[str] = None
    ) -> int:
        cur = self.conn.cursor()
        now_iso = datetime.now(timezone.utc).isoformat()
        
        # Check available columns in monthly_sheet_history
        cur.execute("PRAGMA table_info(monthly_sheet_history);")
        cols = {row[1] for row in cur.fetchall()}
        
        insert_cols = [
            "month_key", "active_spreadsheet_id", "backup_spreadsheet_id", "new_spreadsheet_id",
            "sqlite_backup_path", "pending_copied_count", "error_details", "is_active",
            "rollover_status", "created_at", "completed_at"
        ]
        insert_vals = [
            month_key, active_spreadsheet_id, backup_spreadsheet_id, new_spreadsheet_id,
            sqlite_backup_path, pending_copied_count, error_details, is_active,
            rollover_status, now_iso, completed_at
        ]

        if "bills_backup_path" in cols:
            insert_cols.append("bills_backup_path")
            insert_vals.append(bills_backup_path)
        if "bills_backup_drive_id" in cols:
            insert_cols.append("bills_backup_drive_id")
            insert_vals.append(bills_backup_drive_id)
        if "sqlite_backup_drive_id" in cols:
            insert_cols.append("sqlite_backup_drive_id")
            insert_vals.append(sqlite_backup_drive_id)
        if "backup_manifest" in cols:
            insert_cols.append("backup_manifest")
            insert_vals.append(backup_manifest)

        cols_str = ", ".join(insert_cols)
        placeholders = ", ".join(["?" for _ in insert_cols])

        update_clauses = [
            "active_spreadsheet_id=excluded.active_spreadsheet_id",
            "backup_spreadsheet_id=excluded.backup_spreadsheet_id",
            "new_spreadsheet_id=excluded.new_spreadsheet_id",
            "sqlite_backup_path=COALESCE(excluded.sqlite_backup_path, monthly_sheet_history.sqlite_backup_path)",
            "pending_copied_count=excluded.pending_copied_count",
            "error_details=excluded.error_details",
            "is_active=excluded.is_active",
            "rollover_status=excluded.rollover_status",
            "completed_at=excluded.completed_at"
        ]
        if "bills_backup_path" in cols:
            update_clauses.append("bills_backup_path=COALESCE(excluded.bills_backup_path, monthly_sheet_history.bills_backup_path)")
        if "bills_backup_drive_id" in cols:
            update_clauses.append("bills_backup_drive_id=COALESCE(excluded.bills_backup_drive_id, monthly_sheet_history.bills_backup_drive_id)")
        if "sqlite_backup_drive_id" in cols:
            update_clauses.append("sqlite_backup_drive_id=COALESCE(excluded.sqlite_backup_drive_id, monthly_sheet_history.sqlite_backup_drive_id)")
        if "backup_manifest" in cols:
            update_clauses.append("backup_manifest=COALESCE(excluded.backup_manifest, monthly_sheet_history.backup_manifest)")

        sql = f"""
            INSERT INTO monthly_sheet_history ({cols_str})
            VALUES ({placeholders})
            ON CONFLICT(month_key) DO UPDATE SET
                {', '.join(update_clauses)}
        """
        cur.execute(sql, insert_vals)
        self.conn.commit()
        return cur.lastrowid

    def set_active_sheet(self, sheet_id: str, month_key: str):
        """Marks the specified sheet_id as active and others as inactive."""
        cur = self.conn.cursor()
        cur.execute("UPDATE monthly_sheet_history SET is_active = 0;")
        cur.execute("""
            UPDATE monthly_sheet_history
            SET is_active = 1
            WHERE month_key = ? OR new_spreadsheet_id = ? OR active_spreadsheet_id = ?;
        """, (month_key, sheet_id, sheet_id))
        self.conn.commit()

    def get_monthly_history(self) -> List[Dict[str, Any]]:
        cur = self.conn.cursor()
        cur.execute("SELECT * FROM monthly_sheet_history ORDER BY month_key DESC")
        return [dict(r) for r in cur.fetchall()]

    # ── Application Logs ──
    def log_app_event(
        self,
        event_type: str,
        module: str,
        message: str,
        severity: str = "INFO",
        payload: Optional[str] = None
    ) -> int:
        cur = self.conn.cursor()
        now_iso = datetime.now(timezone.utc).isoformat()
        cur.execute("""
            INSERT INTO application_logs (event_type, module, message, severity, payload, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (event_type, module, message, severity, payload, now_iso))
        self.conn.commit()
        return cur.lastrowid
