"""
Streamlit Page: Monthly Management
Provides active spreadsheet oversight, manual sync triggers, backup creation,
structure validation, and safe month-to-month rollover controls.
"""

import pandas as pd
import streamlit as st
from datetime import datetime

from config import SHEET_ID, DB_PATH
from database.connection import get_db_connection
from database.repositories.audit_repository import AuditRepository
from services.google_sheets_service import GoogleSheetsService
from services.monthly_rollover_service import MonthlyRolloverService
from services.sync_service import SyncService

def render_monthly_management_page():
    st.markdown("""
    <div class="ez-card" style="margin-bottom: 20px;">
        <div class="ez-card-header">
            <div>
                <h3 class="ez-card-title">🗓️ Monthly Management & Spreadsheet Rollover</h3>
                <span class="ez-card-subtitle">Manage monthly Google Sheets archival, verify the Two-Tab architecture, and trigger sync</span>
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    rollover_svc = MonthlyRolloverService(DB_PATH)
    sheets_svc = GoogleSheetsService()
    sync_svc = SyncService(DB_PATH)

    conn = get_db_connection(DB_PATH)
    audit_repo = AuditRepository(conn)
    sync_logs = audit_repo.get_sync_logs(limit=5)
    conn.close()

    status = rollover_svc.get_rollover_status()

    # ── Top Metrics Cards ───────────────────────────────────────────────────
    col1, col2, col3, col4, col5 = st.columns(5)
    col1.metric("Active Month", status["month_key"])
    col2.metric("Inbox Queue Rows", status["total_inbox_count"])
    col3.metric("Approved Rows", status["total_approved_count"])
    col4.metric("Pending Approval", status["pending_count"], delta="Needs Review" if status["pending_count"] > 0 else "Clean", delta_color="inverse")
    last_sync_txt = sync_logs[0]["created_at"][:19] if sync_logs else "None"
    col5.metric("Last Sync", last_sync_txt.split("T")[-1] if "T" in last_sync_txt else last_sync_txt)

    st.markdown("<hr style='border:none; border-top:1px dashed #e8e0d2; margin:15px 0;'>", unsafe_allow_html=True)

    # ── Operational Actions ─────────────────────────────────────────────────
    st.markdown("##### ⚡ Spreadsheet Operations")
    c_act1, c_act2, c_act3 = st.columns(3)

    # 1. Trigger Sync
    with c_act1:
        if st.button("🔄 Trigger Google Sheets Sync", use_container_width=True):
            with st.spinner("Connecting to Google Sheets and synchronizing with SQLite..."):
                try:
                    wb = sheets_svc.get_spreadsheet(SHEET_ID)
                    items_needing_ai = sync_svc.sync_inbox_from_sheet(wb)
                    st.success(f"Sync complete! Found {len(items_needing_ai)} items needing AI processing.")
                    st.rerun()
                except Exception as e:
                    st.error(f"Sync failed: {e}")

    # 2. Validate Structure
    with c_act2:
        if st.button("🔍 Validate Two-Tab Architecture", use_container_width=True):
            try:
                wb = sheets_svc.get_spreadsheet(SHEET_ID)
                v_res = sheets_svc.validate_two_tab_structure(wb)
                if v_res["is_valid"]:
                    st.success(f"✅ Active spreadsheet has exactly two tabs: {v_res['active_tabs']}")
                else:
                    st.warning(f"⚠️ Tabs found: {v_res['active_tabs']}. Extra tabs: {v_res['extra_tabs']}")
            except Exception as e:
                st.error(f"Validation error: {e}")

    # 3. Create Backup
    with c_act3:
        if st.button("📦 Create Monthly Backup Now", use_container_width=True):
            with st.spinner("Generating local snapshot and Drive backup..."):
                try:
                    b_res = rollover_svc.create_monthly_backup(status["month_key"])
                    st.success(f"Backup created: {b_res['backup_name']}")
                    st.caption(f"Local file: `{b_res['local_snapshot_path']}` ({b_res['inbox_rows_copied']} inbox rows)")
                except Exception as e:
                    st.error(f"Backup error: {e}")

    st.markdown("<hr style='border:none; border-top:1px dashed #e8e0d2; margin:20px 0;'>", unsafe_allow_html=True)

    # ── Monthly Rollover Section ────────────────────────────────────────────
    st.markdown("##### 🚀 Month-to-Month Rollover")
    st.caption("Creates a clean new spreadsheet for the upcoming month with two tabs ('Inbox Queue' and 'Approved') while keeping the previous spreadsheet and backups untouched.")

    next_default_month = datetime.now().strftime("%Y-%m")
    col_r1, col_r2 = st.columns([2, 1])
    with col_r1:
        target_month_key = st.text_input("Target Month Key (YYYY-MM):", value=next_default_month)
    with col_r2:
        copy_pending_cb = st.checkbox("Carry over pending transactions to new Inbox Queue", value=True)

    if status["pending_count"] > 0:
        st.warning(f"⚠️ Warning: There are currently **{status['pending_count']} pending transactions** waiting for review in the Inbox Queue. Carrying them over will ensure no pending items are lost.")

    c_conf1, c_conf2 = st.columns([2, 1])
    with c_conf1:
        confirm_rollover = st.checkbox(f"I confirm that I want to initiate spreadsheet rollover for **{target_month_key}**")
    with c_conf2:
        force_rerun_cb = st.checkbox("Force re-run (even if already completed)", value=False)
    
    if st.button("Proceed with Monthly Rollover", disabled=not confirm_rollover, type="primary"):
        with st.spinner(f"Executing rollover for {target_month_key}..."):
            rollover_result = rollover_svc.execute_monthly_rollover(
                new_month_key=target_month_key,
                copy_pending=copy_pending_cb,
                force=force_rerun_cb
            )
            if rollover_result.get("ok"):
                st.success(f"🎉 Rollover to {target_month_key} completed successfully!")
                st.markdown(f"- Previous Sheet ID: `{rollover_result.get('previous_sheet_id')}`")
                st.markdown(f"- Active Sheet ID: `{rollover_result.get('new_sheet_id')}`")
                st.markdown(f"- Carried over pending items: **{rollover_result.get('copied_pending_count')}**")
                st.rerun()
            else:
                st.error(f"Rollover note: {rollover_result.get('message') or rollover_result.get('error')}")

    # ── History Table ───────────────────────────────────────────────────────
    st.markdown("<hr style='border:none; border-top:1px dashed #e8e0d2; margin:20px 0;'>", unsafe_allow_html=True)
    st.markdown("##### 📚 Monthly Spreadsheets & Rollover History")

    history_records = status.get("history", [])
    if history_records:
        df_hist = pd.DataFrame(history_records)
        st.dataframe(
            df_hist[["month_key", "active_spreadsheet_id", "backup_spreadsheet_id", "rollover_status", "completed_at"]],
            use_container_width=True
        )
    else:
        st.info("No prior month rollover events logged yet. When a rollover is executed, its full audit record will appear here.")
