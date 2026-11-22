"""
Streamlit Page: AI Insights & Query Explorer
Contains AI Extraction Explorer and Natural Language AI Query Explorer with controlled SQL generation.
"""

import json
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from datetime import datetime

from config import OLLAMA_MODEL, DB_PATH
from database.connection import get_db_connection
from database.repositories.extraction_repository import ExtractionRepository
from database.repositories.query_repository import QueryRepository
from services.ai_query_service import AIQueryService

def render_ai_insights_page():
    st.markdown("""
    <div class="ez-card" style="margin-bottom: 20px;">
        <div class="ez-card-header">
            <div>
                <h3 class="ez-card-title">🧠 AI Insights & Query Explorer</h3>
                <span class="ez-card-subtitle">Inspect local Ollama extractions, audit model outputs, and ask natural language questions</span>
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    tab_query, tab_extraction, tab_history = st.tabs([
        "💬 AI Query Explorer",
        "🔬 AI Extraction Explorer",
        "📜 Query History & Audit"
    ])

    conn = get_db_connection(DB_PATH)
    ext_repo = ExtractionRepository(conn)
    query_repo = QueryRepository(conn)
    query_svc = AIQueryService(DB_PATH)

    # ────────────────────────────────────────────────────────────────────────
    # TAB 1: AI QUERY EXPLORER
    # ────────────────────────────────────────────────────────────────────────
    with tab_query:
        st.markdown("##### 💡 Ask Natural-Language Questions About Your Expenses")
        st.caption("AI translates your question into safe, read-only SQL executed directly on SQLite.")

        # Preset Question Chips
        sample_queries = [
            "What are my top 10 merchants by spend?",
            "How much did I spend on food versus travel?",
            "Show all transactions above ₹500",
            "What is my monthly spending trend?",
            "What are my most frequently purchased grocery items?",
            "Show summary of transactions by category"
        ]

        preset_cols = st.columns(3)
        chosen_preset = None
        for i, sq in enumerate(sample_queries):
            col_target = preset_cols[i % 3]
            if col_target.button(sq, key=f"sq_{i}"):
                chosen_preset = sq

        user_q = st.text_input(
            "Enter your expense question:",
            value=chosen_preset if chosen_preset else "",
            placeholder="e.g. How much did I spend on Groceries this month?"
        )

        col_btn, col_model = st.columns([1, 3])
        with col_btn:
            run_btn = st.button("🚀 Run AI Query", type="primary")

        if run_btn and user_q:
            with st.spinner("Analyzing question & generating safe SQL with Ollama..."):
                res = query_svc.execute_natural_language_query(user_q)

            if res["ok"]:
                st.success(f"Query executed successfully in {res['execution_time_ms']} ms ({res['result_count']} records)")
                
                with st.expander("🔎 View Generated SQL (Read-Only)", expanded=False):
                    st.code(res["safe_sql"], language="sql")

                df_res = res["df"]
                chart_rec = res.get("chart_rec", {})
                feedback = res.get("feedback", {})
                case = feedback.get("case")

                # Handle Case A: No matching transactions
                if case == "CASE_A_NO_MATCHES":
                    st.info(f"ℹ️ {feedback.get('message', 'No matching transactions found.')}")
                    if feedback.get("alternate_suggestion"):
                        st.markdown(f"**💡 Other Activity Found:**\n\n{feedback['alternate_suggestion']}")

                # Handle Case B: Matches found but amounts are NULL
                elif case == "CASE_B_NULL_AMOUNTS":
                    st.warning(f"⚠️ {feedback.get('message', 'Matching transactions found, but final amounts are missing.')}")
                    if not df_res.empty:
                        st.dataframe(df_res, use_container_width=True)

                # Handle Case C: Valid matching spend
                elif case == "CASE_C_VALID_SPEND":
                    c_m1, c_m2, c_m3 = st.columns([2, 1, 1])
                    with c_m1:
                        st.metric(
                            label=f"💰 Total Spend: {feedback.get('merchant', '')}",
                            value=f"₹{feedback.get('total_spent', 0):,.2f}"
                        )
                    with c_m2:
                        st.metric(label="Transactions", value=f"{feedback.get('match_count', 0)} approved")
                    with c_m3:
                        st.metric(label="Date Period", value=feedback.get('date_label', 'Today'))

                    st.markdown(f"**Ledger Summary:** *{feedback.get('message', '')}*")

                    # Fetch and display the itemized transactions for this merchant/date
                    try:
                        conn_drill = get_db_connection(DB_PATH)
                        cur_drill = conn_drill.cursor()
                        cur_drill.execute("""
                            SELECT
                                txn_id,
                                COALESCE(transaction_date, SUBSTR(sms_timestamp, 1, 10)) as date,
                                merchant,
                                category,
                                final_amount as amount,
                                description,
                                payment_mode
                            FROM transactions
                            WHERE (merchant COLLATE NOCASE = :m OR merchant LIKE :m_like)
                              AND status = 'APPROVED'
                              AND is_spend = 1
                            ORDER BY date DESC LIMIT 10
                        """, {"m": feedback.get("merchant", ""), "m_like": f"%{feedback.get('merchant', '')}%"})
                        drill_rows = [dict(r) for r in cur_drill.fetchall()]
                        conn_drill.close()
                        if drill_rows:
                            with st.expander(f"📑 View Transaction Records for {feedback.get('merchant')}", expanded=True):
                                st.dataframe(pd.DataFrame(drill_rows), use_container_width=True)
                    except Exception as drill_err:
                        print(f"Drill-down note: {drill_err}")

                # General Table or Chart Visualizations
                else:
                    if not df_res.empty:
                        chart_type = chart_rec.get("type", "table")
                        sub_chart, sub_table = st.tabs(["📊 Visualization", "📋 Data Table"])
                        with sub_chart:
                            if chart_type == "bar":
                                fig = px.bar(
                                    df_res,
                                    x=chart_rec.get("x"),
                                    y=chart_rec.get("y"),
                                    title=chart_rec.get("title", "Spending Breakdown"),
                                    color=chart_rec.get("y"),
                                    color_continuous_scale=["#fed7aa", "#ea580c", "#9a3412"]
                                )
                                fig.update_layout(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
                                st.plotly_chart(fig, use_container_width=True)
                            elif chart_type == "line":
                                fig = px.line(
                                    df_res,
                                    x=chart_rec.get("x"),
                                    y=chart_rec.get("y"),
                                    title=chart_rec.get("title", "Spend Trend"),
                                    markers=True,
                                    color_discrete_sequence=["#c26d3d"]
                                )
                                fig.update_layout(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
                                st.plotly_chart(fig, use_container_width=True)
                            elif chart_type == "pie":
                                fig = px.pie(
                                    df_res,
                                    names=chart_rec.get("names"),
                                    values=chart_rec.get("values"),
                                    title=chart_rec.get("title", "Distribution"),
                                    hole=0.45,
                                    color_discrete_sequence=["#c26d3d", "#f59e0b", "#10b981", "#3b82f6", "#8b5cf6"]
                                )
                                fig.update_layout(paper_bgcolor="rgba(0,0,0,0)")
                                st.plotly_chart(fig, use_container_width=True)
                            elif chart_type == "metric":
                                col_name = chart_rec.get("col")
                                val = df_res.iloc[0][col_name]
                                val_str = f"₹{val:,.2f}" if isinstance(val, (int, float)) and not pd.isna(val) else str(val)
                                st.metric(label=col_name.replace("_", " ").title(), value=val_str)
                            else:
                                st.dataframe(df_res, use_container_width=True)

                        with sub_table:
                            st.dataframe(df_res, use_container_width=True)
            else:
                st.error(f"Query Error ({res['status']}): {res.get('error', 'Execution failed')}")
                if res.get("generated_sql"):
                    st.code(res["generated_sql"], language="sql")

    # ────────────────────────────────────────────────────────────────────────
    # TAB 2: AI EXTRACTION EXPLORER
    # ────────────────────────────────────────────────────────────────────────
    with tab_extraction:
        metrics = ext_repo.get_metrics()
        
        # Metric Cards
        col_m1, col_m2, col_m3, col_m4, col_m5 = st.columns(5)
        col_m1.metric("Total Inferences", metrics["total_attempts"])
        col_m2.metric("Successful", metrics["successful_attempts"])
        col_m3.metric("Failed", metrics["failed_attempts"])
        col_m4.metric("Success Rate", f"{metrics['success_rate']}%")
        col_m5.metric("Avg Latency", f"{metrics['avg_execution_time_ms']:.0f} ms")

        st.markdown("<hr style='border:none; border-top:1px dashed #e8e0d2; margin:15px 0;'>", unsafe_allow_html=True)

        # Filters
        f_col1, f_col2, f_col3 = st.columns(3)
        with f_col1:
            status_filter = st.selectbox("Status:", ["All", "SUCCESS", "FAILED"])
        with f_col2:
            model_filter = st.selectbox("Model:", ["All"] + list(metrics.get("model_counts", {}).keys()))
        with f_col3:
            txn_search = st.text_input("Search Txn ID:", "")

        status_arg = None if status_filter == "All" else status_filter
        model_arg = None if model_filter == "All" else model_filter
        txn_arg = txn_search.strip() if txn_search else None

        logs = ext_repo.get_recent_logs(limit=50, model_name=model_arg, execution_status=status_arg, txn_id=txn_arg)

        if logs:
            df_logs = pd.DataFrame(logs)
            st.markdown(f"**Showing {len(logs)} Extraction Records:**")
            st.dataframe(
                df_logs[["id", "txn_id", "model_name", "execution_status", "execution_time_ms", "created_at"]],
                use_container_width=True
            )

            # Drill-Down Inspection
            st.markdown("##### 🔍 Inspection & Audit Detail")
            selected_id = st.selectbox("Select Extraction Log ID to inspect:", [r["id"] for r in logs])
            selected_row = next((r for r in logs if r["id"] == selected_id), None)

            if selected_row:
                c_d1, c_d2 = st.columns(2)
                with c_d1:
                    st.markdown(f"**Transaction ID:** `{selected_row['txn_id']}`")
                    st.markdown(f"**Model:** `{selected_row['model_name']}` ({selected_row['model_version'] or 'v1'})")
                    st.markdown(f"**Latency:** {selected_row['execution_time_ms']} ms")
                    st.markdown(f"**Status:** `{selected_row['execution_status']}`")
                with c_d2:
                    st.markdown(f"**Confidence:** {selected_row['confidence_score'] or 'N/A'}")
                    st.markdown(f"**Timestamp:** `{selected_row['created_at']}`")
                    if selected_row.get("error_message"):
                        st.error(f"Error: {selected_row['error_message']}")

                st.markdown("**Raw Ollama Output:**")
                st.code(selected_row.get("raw_response") or "None", language="json")

                if selected_row.get("structured_output"):
                    st.markdown("**Parsed JSON Schema:**")
                    try:
                        parsed_json = json.loads(selected_row["structured_output"])
                        st.json(parsed_json)
                    except Exception:
                        st.text(selected_row["structured_output"])

                # Side-by-side comparison if multiple extractions exist for this txn_id
                sibling_extractions = ext_repo.get_by_txn_id(selected_row["txn_id"])
                if len(sibling_extractions) > 1:
                    st.markdown(f"##### ⚖️ Historical Attempts for `{selected_row['txn_id']}` ({len(sibling_extractions)} runs)")
                    comp_cols = st.columns(len(sibling_extractions))
                    for idx, att in enumerate(sibling_extractions):
                        with comp_cols[idx]:
                            st.markdown(f"**Attempt #{att['id']} ({att['model_name']})**")
                            st.caption(f"Time: {att['execution_time_ms']}ms | Status: {att['execution_status']}")
                            st.code(att.get("raw_response") or "None", language="json")
        else:
            st.info("No AI extraction logs match your criteria yet. Logs are recorded each time Ollama runs on transactions.")

    # ────────────────────────────────────────────────────────────────────────
    # TAB 3: QUERY HISTORY & AUDIT
    # ────────────────────────────────────────────────────────────────────────
    with tab_history:
        queries = query_repo.get_recent_queries(limit=50)
        if queries:
            df_q = pd.DataFrame(queries)
            st.markdown(f"**Previous Analytical Questions ({len(queries)}):**")
            st.dataframe(
                df_q[["id", "query_id", "user_question", "model_name", "execution_status", "execution_time_ms", "result_count", "created_at"]],
                use_container_width=True
            )

            st.markdown("##### 🔁 Inspect or Rerun a Previous Query")
            selected_qid = st.selectbox("Choose query:", [q["query_id"] for q in queries], format_func=lambda x: f"{x} - {next((q['user_question'] for q in queries if q['query_id']==x), '')}")
            chosen_q = next((q for q in queries if q["query_id"] == selected_qid), None)

            if chosen_q:
                st.markdown(f"**Question:** *{chosen_q['user_question']}*")
                st.code(chosen_q.get("generated_sql", ""), language="sql")
                if chosen_q.get("error_message"):
                    st.warning(f"Error logged: {chosen_q['error_message']}")

                if st.button("▶️ Rerun Query", key=f"rerun_{selected_qid}"):
                    rerun_res = query_svc.execute_natural_language_query(chosen_q["user_question"])
                    if rerun_res["ok"]:
                        st.success(f"Rerun complete ({rerun_res['result_count']} rows returned)")
                        st.dataframe(rerun_res["df"], use_container_width=True)
                    else:
                        st.error(f"Rerun failed: {rerun_res.get('error')}")
        else:
            st.info("No query history recorded yet. Questions asked in the AI Query Explorer will be logged here.")

    conn.close()
