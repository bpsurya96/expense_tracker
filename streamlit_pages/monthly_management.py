"""
Streamlit Page: Monthly Management & Archival
Provides active spreadsheet oversight, manual sync triggers, backup creation,
structure validation, safe operational sheet clearing, and complete historical audit logs.
"""

import pandas as pd
import streamlit as st
from datetime import datetime

from config import SHEET_ID, DB_PATH
from database.connection import get_db_connection
from database.repositories.audit_repository import AuditRepository
from services.google_sheets_service import GoogleSheetsService
from services.monthly_backup_orchestrator import MonthlyBackupOrchestrator
from services.sync_service import SyncService


def render_monthly_management_page():
    st.markdown("""
    <div class="ez-card" style="margin-bottom: 20px;">
        <div class="ez-card-header">
            <div>
                <h3 class="ez-card-title">🗓️ Monthly Management & Backup Hub</h3>
                <span class="ez-card-subtitle">Manage automated monthly backups, verify the Two-Tab architecture, and safely clear operational sheets</span>
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    orchestrator = MonthlyBackupOrchestrator(db_path=DB_PATH)
    sheets_svc = GoogleSheetsService()
    sync_svc = SyncService(DB_PATH)

    conn = get_db_connection(DB_PATH)
    audit_repo = AuditRepository(conn)
    sync_logs = audit_repo.get_sync_logs(limit=5)
    history_records = audit_repo.get_monthly_history()
    conn.close()

    default_month = orchestrator.get_default_backup_month()
    active_sheet_id = orchestrator.backup_svc.get_current_active_sheet_id()

    # Query active sheet counts safely
    inbox_count = 0
    approved_count = 0
    pending_count = 0
    sheet_title = "Active Spreadsheet"

    try:
        wb = sheets_svc.get_spreadsheet(active_sheet_id)
        sheet_title = getattr(wb, "title", "Active Spreadsheet")
        inbox_ws = sheets_svc.get_inbox_sheet(wb)
        approved_ws = sheets_svc.get_approved_sheet(wb)

        inbox_rows = inbox_ws.get_all_values()
        approved_rows = approved_ws.get_all_values()

        inbox_count = max(0, len(inbox_rows) - 1)
        approved_count = max(0, len(approved_rows) - 1)

        if len(inbox_rows) > 1:
            header = [h.strip().lower() for h in inbox_rows[0]]
            status_col = header.index("status") if "status" in header else 15
            for r in inbox_rows[1:]:
                st_val = r[status_col] if len(r) > status_col else ""
                if st_val in ["WAITING_INPUT", "READY_FOR_AI", "PROCESSING", "PENDING_APPROVAL"]:
                    pending_count += 1
    except Exception:
        pass

    # ── Top Metrics Cards ───────────────────────────────────────────────────
    col1, col2, col3, col4, col5 = st.columns(5)
    col1.metric("Active Month", default_month)
    col2.metric("Inbox Queue Rows", inbox_count)
    col3.metric("Approved Rows", approved_count)
    col4.metric(
        "Pending Review",
        pending_count,
        delta="Needs Review" if pending_count > 0 else "Clean",
        delta_color="inverse"
    )
    last_sync_txt = sync_logs[0]["created_at"][:19] if sync_logs else "None"
    col5.metric("Last Sync", last_sync_txt.split("T")[-1] if "T" in last_sync_txt else last_sync_txt)

    st.markdown("<hr style='border:none; border-top:1px dashed #e8e0d2; margin:15px 0;'>", unsafe_allow_html=True)

    # ── Operational Actions ─────────────────────────────────────────────────
    st.markdown("##### ⚡ Quick Spreadsheet Operations")
    c_act1, c_act2, c_act3 = st.columns(3)

    # 1. Trigger Sync
    with c_act1:
        if st.button("🔄 Trigger Google Sheets Sync", use_container_width=True):
            with st.spinner("Connecting to Google Sheets and synchronizing with SQLite..."):
                try:
                    wb = sheets_svc.get_spreadsheet(active_sheet_id)
                    items_needing_ai = sync_svc.sync_inbox_from_sheet(wb)
                    st.success(f"Sync complete! Found {len(items_needing_ai)} items needing AI processing.")
                    st.rerun()
                except Exception as e:
                    st.error(f"Sync failed: {e}")

    # 2. Validate Structure
    with c_act2:
        if st.button("🔍 Validate Two-Tab Architecture", use_container_width=True):
            try:
                wb = sheets_svc.get_spreadsheet(active_sheet_id)
                v_res = sheets_svc.validate_two_tab_structure(wb)
                if v_res["is_valid"]:
                    st.success(f"✅ Operational spreadsheet has exactly two tabs: {v_res['active_tabs']}")
                else:
                    st.warning(f"⚠️ Tabs found: {v_res['active_tabs']}. Extra tabs: {v_res['extra_tabs']}")
            except Exception as e:
                st.error(f"Validation error: {e}")

    # 3. Create Backup Only
    with c_act3:
        if st.button("📦 Create Monthly Backup (Safe Mode)", use_container_width=True):
            with st.spinner(f"Generating full tri-component backup for {default_month}..."):
                try:
                    b_res = orchestrator.run_backup(
                        month_key=default_month,
                        clear_sheets=False,
                        upload_to_drive=True,
                        notify_telegram=True
                    )
                    if b_res.get("ok"):
                        st.success(f"✅ Full backup created and verified for {default_month}!")
                        st.caption(f"Spreadsheet: `{b_res['spreadsheet_backup'].get('backup_name')}`")
                        st.caption(f"SQLite DB: `{b_res['sqlite_backup'].get('backup_filename')}` (SHA-256: {b_res['sqlite_backup'].get('sha256')[:16]}...)")
                        st.caption(f"Bills Archive: `{b_res['bills_backup'].get('archive_filename')}` ({b_res['bills_backup'].get('archived_bill_count')} bills)")
                    else:
                        st.error(f"Backup incomplete: {b_res.get('validation_errors')}")
                except Exception as e:
                    st.error(f"Backup error: {e}")

    st.markdown("<hr style='border:none; border-top:1px dashed #e8e0d2; margin:20px 0;'>", unsafe_allow_html=True)

    # ── Monthly Backup & Cleansing Section ──────────────────────────────────
    st.markdown("##### 🚀 Monthly Backup & Operational Sheet Archival")
    st.caption(
        "Executes complete tri-component backup (Google Sheets copy, SQLite WAL snapshot, and Bill ZIP archive) "
        "and optionally clears verified operational data rows while preserving headers and in-flight pending items."
    )

    col_r1, col_r2 = st.columns([2, 1])
    with col_r1:
        target_month_key = st.text_input("Target Month Key (YYYY-MM):", value=default_month)
    with col_r2:
        upload_drive_cb = st.checkbox("Upload backups to Google Drive", value=True)

    if pending_count > 0:
        st.info(
            f"ℹ️ Note: There are currently **{pending_count} pending transactions** in the Inbox Queue. "
            f"The clearing engine will **strictly preserve** these items so ongoing reviews are never lost."
        )

    st.markdown("###### 🛡️ Safeguards & Clear Confirmation")
    c_conf1, c_conf2 = st.columns([2, 1])
    with c_conf1:
        confirm_clear_cb = st.checkbox(
            f"I have verified the target month ({target_month_key}) and confirm clearing operational data "
            f"from the 'Approved' tab and completed 'Inbox Queue' rows after backups pass verification."
        )
    with c_conf2:
        notify_tg_cb = st.checkbox("Send Telegram Notification", value=True)

    if st.button("Start Full Monthly Backup & Archival", type="primary"):
        with st.spinner(f"Executing backup pipeline for {target_month_key}..."):
            report = orchestrator.run_backup(
                month_key=target_month_key,
                clear_sheets=confirm_clear_cb,
                upload_to_drive=upload_drive_cb,
                notify_telegram=notify_tg_cb
            )

            if report.get("ok"):
                st.success(f"🎉 Monthly Backup for {target_month_key} completed successfully!")

                # Expandable details card
                with st.expander("📋 View Detailed Backup Manifest & Locations", expanded=True):
                    sheet_info = report.get("spreadsheet_backup", {})
                    db_info = report.get("sqlite_backup", {})
                    bills_info = report.get("bills_backup", {})
                    clear_info = report.get("clear_result")

                    c_m1, c_m2, c_m3 = st.columns(3)
                    with c_m1:
                        st.markdown("**1. Google Spreadsheet**")
                        st.write(f"- Status: {'✅ Verified' if sheet_info.get('ok') else '❌ Failed'}")
                        st.write(f"- Approved Rows: {sheet_info.get('approved_rows_copied', 0)}")
                        st.write(f"- Inbox Rows: {sheet_info.get('inbox_rows_copied', 0)}")
                        if sheet_info.get("drive_backup_url"):
                            st.markdown(f"[🔗 Open in Google Drive]({sheet_info.get('drive_backup_url')})")

                    with c_m2:
                        st.markdown("**2. SQLite Database**")
                        st.write(f"- Status: {'✅ Verified' if db_info.get('ok') else '❌ Failed'}")
                        st.write(f"- Integrity: `{db_info.get('quick_check')}`")
                        st.write(f"- Size: {round(db_info.get('file_size_bytes', 0) / 1024, 1)} KB")
                        st.write(f"- SHA-256: `{str(db_info.get('sha256', ''))[:16]}...`")
                        if db_info.get("drive_url"):
                            st.markdown(f"[🔗 Open in Google Drive]({db_info.get('drive_url')})")

                    with c_m3:
                        st.markdown("**3. Monthly Bills ZIP**")
                        st.write(f"- Status: {'✅ Verified' if bills_info.get('ok') else '❌ Failed'}")
                        st.write(f"- Archived: {bills_info.get('archived_bill_count', 0)} of {bills_info.get('expected_bill_count', 0)}")
                        st.write(f"- CRC32: `{bills_info.get('testzip_result')}`")
                        if bills_info.get("drive_url"):
                            st.markdown(f"[🔗 Open in Google Drive]({bills_info.get('drive_url')})")

                    if clear_info:
                        st.markdown("---")
                        st.markdown("**4. Operational Sheets Cleansing Results**")
                        st.write(f"- Approved ledger rows cleared: **{clear_info.get('approved_rows_cleared', 0)}** (headers preserved)")
                        st.write(f"- Completed Inbox rows cleared: **{clear_info.get('inbox_completed_cleared', 0)}**")
                        st.write(f"- In-flight pending rows preserved: **{clear_info.get('inbox_pending_retained', 0)}**")
                    else:
                        st.info("Operational sheets were left untouched (clearing not confirmed).")
            else:
                st.error(f"❌ Backup failed! Errors: {report.get('validation_errors')}")
                st.warning("🛑 Operational Google Sheets were NOT cleared to prevent any data loss.")

    # ── History Table ───────────────────────────────────────────────────────
    st.markdown("<hr style='border:none; border-top:1px dashed #e8e0d2; margin:20px 0;'>", unsafe_allow_html=True)
    st.markdown("##### 📚 Monthly Backup & Rollover History")

    if history_records:
        df_hist = pd.DataFrame(history_records)
        display_cols = [
            c for c in [
                "month_key", "rollover_status", "active_spreadsheet_id",
                "backup_spreadsheet_id", "bills_backup_path", "completed_at"
            ] if c in df_hist.columns
        ]
        st.dataframe(df_hist[display_cols], use_container_width=True)
    else:
        st.info("No prior month backup events logged yet.")
