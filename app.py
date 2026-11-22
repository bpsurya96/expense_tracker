#!/usr/bin/env python3
"""
Expense Tracker — ezBookkeeping Inspired Visual Analytics Hub
Designed to match the warm, minimalist, card-based aesthetic of ezBookkeeping:
- Warm beige/cream palette with terracotta/clay accents (#c26d3d)
- Asset & Spend Summary cards
- Calendar Activity Heatmap
- Horizontal Category Ranking Progress Bars
- Smooth Spline Trend Wave Chart
- Interactive Plotly Treemap Explorer (Category -> Merchant -> Items)
- Item-level drilldown (e.g. Groceries -> Carrot, Pomegranate, Milk)
- Grouped Date Transaction Ledger
"""

from datetime import datetime, date, timedelta
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
import gspread
from google.oauth2.service_account import Credentials

from config import SERVICE_ACCOUNT_FILE, SHEET_ID

# ── Page Configuration ──────────────────────────────────────────────────────
st.set_page_config(
    page_title="ezExpense — Bookkeeping & Analytics",
    page_icon="📖",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ── ezBookkeeping Warm Minimalist CSS Theme ─────────────────────────────────
st.markdown("""
<style>
    /* Global Background and Fonts */
    .stApp {
        background-color: #fbf9f5;
        color: #2d2926;
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
    }
    
    /* Top Brand Header */
    .ez-header {
        display: flex;
        align-items: center;
        justify-content: space-between;
        padding: 10px 0 20px 0;
        border-bottom: 1px solid #ede7df;
        margin-bottom: 20px;
    }
    .ez-logo {
        display: flex;
        align-items: center;
        gap: 10px;
        font-size: 1.5rem;
        font-weight: 700;
        color: #b86230;
    }
    
    /* ezBookkeeping White Cards */
    .ez-card {
        background-color: #ffffff;
        border: 1px solid #ece6dc;
        border-radius: 14px;
        padding: 20px;
        box-shadow: 0 2px 10px rgba(0, 0, 0, 0.03);
        margin-bottom: 18px;
    }
    
    .ez-card-title {
        font-size: 0.95rem;
        font-weight: 600;
        color: #3b3531;
        margin-bottom: 14px;
        display: flex;
        justify-content: space-between;
        align-items: center;
    }
    
    /* Summary Metric Cards */
    .summary-box {
        display: flex;
        align-items: center;
        background: #ffffff;
        border: 1px solid #ede8df;
        border-radius: 12px;
        padding: 16px 20px;
        box-shadow: 0 2px 6px rgba(0,0,0,0.02);
    }
    .summary-icon {
        width: 44px;
        height: 44px;
        border-radius: 10px;
        display: flex;
        align-items: center;
        justify-content: center;
        font-size: 1.3rem;
        margin-right: 14px;
    }
    .icon-expense { background-color: #fef2f2; color: #dc2626; }
    .icon-income  { background-color: #f0fdf4; color: #16a34a; }
    .icon-bills   { background-color: #fff7ed; color: #ea580c; }
    .icon-wallet  { background-color: #faf5ff; color: #9333ea; }
    
    .summary-label {
        font-size: 0.8rem;
        color: #78716c;
        font-weight: 500;
        text-transform: uppercase;
        letter-spacing: 0.04em;
    }
    .summary-value {
        font-size: 1.5rem;
        font-weight: 700;
        color: #1c1917;
        margin-top: 2px;
    }
    
    /* Category Progress Bar */
    .cat-bar-container {
        margin-bottom: 12px;
    }
    .cat-bar-header {
        display: flex;
        justify-content: space-between;
        font-size: 0.88rem;
        font-weight: 500;
        color: #44403c;
        margin-bottom: 4px;
    }
    .cat-bar-bg {
        width: 100%;
        height: 8px;
        background-color: #f5f2eb;
        border-radius: 6px;
        overflow: hidden;
    }
    .cat-bar-fill {
        height: 100%;
        border-radius: 6px;
    }
    
    /* Date Group Heading in Ledger */
    .ledger-date-header {
        font-size: 0.85rem;
        font-weight: 700;
        color: #78716c;
        text-transform: uppercase;
        letter-spacing: 0.05em;
        margin: 16px 0 8px 0;
        padding-bottom: 4px;
        border-bottom: 1px dashed #e7e2d8;
    }
    
    /* Hide Default Streamlit Elements for a cleaner app feel */
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
</style>
""", unsafe_allow_html=True)

# ── Google Sheets Data Loader ───────────────────────────────────────────────
SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive"
]

@st.cache_data(ttl=60, show_spinner=False)
def load_data():
    """Load and prepare data from Google Sheets."""
    creds = Credentials.from_service_account_file(SERVICE_ACCOUNT_FILE, scopes=SCOPES)
    gc = gspread.authorize(creds)
    wb = gc.open_by_key(SHEET_ID)

    # 1. Approved Expenses
    try:
        ws_exp = wb.worksheet("Approved_Expenses")
        df_exp = pd.DataFrame(ws_exp.get_all_records())
    except Exception:
        df_exp = pd.DataFrame()

    if not df_exp.empty:
        df_exp.columns = [str(c).strip().lower() for c in df_exp.columns]
        if "amount" in df_exp.columns:
            df_exp["amount"] = pd.to_numeric(df_exp["amount"].astype(str).str.replace(",", ""), errors="coerce").fillna(0)
        if "date" in df_exp.columns:
            df_exp["date"] = pd.to_datetime(df_exp["date"], errors="coerce")
            df_exp["year"] = df_exp["date"].dt.year.astype(str)
            df_exp["month"] = df_exp["date"].dt.strftime("%Y-%m")
            df_exp["month_display"] = df_exp["date"].dt.strftime("%B %Y")
            df_exp["week"] = "W" + df_exp["date"].dt.isocalendar().week.astype(str).str.zfill(2) + "-" + df_exp["date"].dt.year.astype(str)
            df_exp["day"] = df_exp["date"].dt.day
            df_exp["day_name"] = df_exp["date"].dt.strftime("%A")
            df_exp["formatted_date"] = df_exp["date"].dt.strftime("%B %d, %Y (%A)")

    # 2. Bill Items (Micro-item grocery tracking)
    try:
        ws_items = wb.worksheet("Bill_Items")
        df_items = pd.DataFrame(ws_items.get_all_records())
    except Exception:
        df_items = pd.DataFrame()

    if not df_items.empty:
        df_items.columns = [str(c).strip().lower() for c in df_items.columns]
        if "line_price" in df_items.columns:
            df_items["line_price"] = pd.to_numeric(df_items["line_price"].astype(str).str.replace(",", ""), errors="coerce").fillna(0)
        if "quantity" in df_items.columns:
            df_items["quantity"] = pd.to_numeric(df_items["quantity"], errors="coerce").fillna(1.0)
        if "date" in df_items.columns:
            df_items["date"] = pd.to_datetime(df_items["date"], errors="coerce")
            df_items["year"] = df_items["date"].dt.year.astype(str)
            df_items["month"] = df_items["date"].dt.strftime("%Y-%m")

    return df_exp, df_items

# Load datasets
with st.spinner("Syncing ledger..."):
    df_exp, df_items = load_data()

# ── App Header ──────────────────────────────────────────────────────────────
col_hdr_left, col_hdr_right = st.columns([3, 1])
with col_hdr_left:
    st.markdown("""
    <div class="ez-logo">
        📖 ezExpense <span style="font-size: 0.95rem; font-weight: 400; color: #78716c;">| Personal Bookkeeping & Analytics</span>
    </div>
    """, unsafe_allow_html=True)

with col_hdr_right:
    if st.button("🔄 Sync with Google Sheets", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

if df_exp.empty:
    st.info("👋 Welcome to ezExpense! No approved expenses found yet in your Google Sheet. Once you approve payment alerts on Telegram, your live dashboard will appear here.")
    st.stop()

# ── ezBookkeeping Style Quick Filter Ribbon ──────────────────────────────────
st.markdown("####")

# Period Filter Bar
quick_cols = st.columns([1, 1, 1, 1, 1, 3])
with quick_cols[0]:
    btn_all = st.button("All Time", use_container_width=True)
with quick_cols[1]:
    btn_year = st.button("This Year", use_container_width=True)
with quick_cols[2]:
    btn_month = st.button("This Month", use_container_width=True)
with quick_cols[3]:
    btn_week = st.button("This Week", use_container_width=True)
with quick_cols[4]:
    btn_today = st.button("Today", use_container_width=True)

# Compute active time filter
now = datetime.now()
active_year = str(now.year)
active_month = now.strftime("%Y-%m")
active_week = f"W{now.isocalendar()[1]:02d}-{now.year}"

# Sidebar detailed selectors
st.sidebar.markdown("### ⚙️ Navigation & Scope")
all_years = sorted([y for y in df_exp["year"].dropna().unique() if y != "nan"], reverse=True)
sel_year = st.sidebar.selectbox("Year", ["All"] + all_years, index=0)

filtered_by_year = df_exp if sel_year == "All" else df_exp[df_exp["year"] == sel_year]
all_months = sorted([m for m in filtered_by_year["month"].dropna().unique() if m != "nan"], reverse=True)
sel_month = st.sidebar.selectbox("Month", ["All"] + all_months, index=0)

# Apply Date Filtering
df_active = df_exp.copy()
filter_label = "All Time"

if sel_year != "All":
    df_active = df_active[df_active["year"] == sel_year]
    filter_label = sel_year

if sel_month != "All":
    df_active = df_active[df_active["month"] == sel_month]
    filter_label = sel_month

# Quick button overrides
if btn_today:
    df_active = df_exp[df_exp["date"].dt.date == now.date()]
    filter_label = "Today"
elif btn_week:
    df_active = df_exp[df_exp["week"] == active_week]
    filter_label = "This Week"
elif btn_month:
    df_active = df_exp[df_exp["month"] == active_month]
    filter_label = "This Month"
elif btn_year:
    df_active = df_exp[df_exp["year"] == active_year]
    filter_label = "This Year"
elif btn_all:
    df_active = df_exp.copy()
    filter_label = "All Time"

# Sidebar Merchant & Category filters
st.sidebar.markdown("---")
st.sidebar.markdown("### 🎯 Slice & Drilldown")
all_cats = ["All Categories"] + sorted([c for c in df_active["category"].dropna().unique() if c])
sel_cat = st.sidebar.selectbox("Focus Category", all_cats)

all_merchants = ["All Merchants"] + sorted([m for m in df_active["merchant"].dropna().unique() if m])
sel_merch = st.sidebar.selectbox("Focus Merchant (e.g. Amazon, Zepto)", all_merchants)

all_modes = ["All Modes"] + sorted([m for m in df_active["payment_mode"].dropna().unique() if m])
sel_mode = st.sidebar.selectbox("Payment Mode", all_modes)

# Apply secondary filters
if sel_cat != "All Categories":
    df_active = df_active[df_active["category"] == sel_cat]
if sel_merch != "All Merchants":
    df_active = df_active[df_active["merchant"] == sel_merch]
if sel_mode != "All Modes":
    df_active = df_active[df_active["payment_mode"] == sel_mode]

# Filter items accordingly
df_items_active = df_items.copy() if not df_items.empty else pd.DataFrame()
if not df_items_active.empty:
    if sel_year != "All":
        df_items_active = df_items_active[df_items_active["year"] == sel_year]
    if sel_month != "All":
        df_items_active = df_items_active[df_items_active["month"] == sel_month]
    if sel_merch != "All Merchants":
        df_items_active = df_items_active[df_items_active["merchant"].str.lower() == sel_merch.lower()]

# ── Asset & Spend Summary Row (ezBookkeeping Style) ─────────────────────────
total_expenses = df_active["amount"].sum()
txn_count = len(df_active)
avg_expense = total_expenses / txn_count if txn_count > 0 else 0
bills_with_photo = len(df_active[df_active["bill_link"].astype(str).str.len() > 10])

s1, s2, s3, s4 = st.columns(4)
with s1:
    st.markdown(f"""
    <div class="summary-box">
        <div class="summary-icon icon-expense">💸</div>
        <div>
            <div class="summary-label">Total Expenses ({filter_label})</div>
            <div class="summary-value">₹{total_expenses:,.2f}</div>
        </div>
    </div>
    """, unsafe_allow_html=True)

with s2:
    st.markdown(f"""
    <div class="summary-box">
        <div class="summary-icon icon-bills">🧾</div>
        <div>
            <div class="summary-label">Total Transactions</div>
            <div class="summary-value">{txn_count}</div>
        </div>
    </div>
    """, unsafe_allow_html=True)

with s3:
    st.markdown(f"""
    <div class="summary-box">
        <div class="summary-icon icon-income">📊</div>
        <div>
            <div class="summary-label">Average / Purchase</div>
            <div class="summary-value">₹{avg_expense:,.1f}</div>
        </div>
    </div>
    """, unsafe_allow_html=True)

with s4:
    st.markdown(f"""
    <div class="summary-box">
        <div class="summary-icon icon-wallet">📸</div>
        <div>
            <div class="summary-label">Receipts Documented</div>
            <div class="summary-value">{bills_with_photo} <span style="font-size:0.9rem; font-weight:400; color:#78716c;">({(bills_with_photo/txn_count*100 if txn_count>0 else 0):.0f}%)</span></div>
        </div>
    </div>
    """, unsafe_allow_html=True)

st.write("")

# ── Main Layout: Heatmap, Wave Trend & Category Ranking ──────────────────────
ez_tab1, ez_tab2, ez_tab3, ez_tab4 = st.tabs([
    "📊 Overview & Trends",
    "🗺️ Insights Treemap & Micro-Items",
    "📑 Transaction Ledger",
    "🛒 Grocery & Item Explorer"
])

# ────────────────────────────────────────────────────────────────────────────
# TAB 1: OVERVIEW & HEATMAP (Direct ezBookkeeping Replica)
# ────────────────────────────────────────────────────────────────────────────
with ez_tab1:
    # 1. Transaction Calendar Heatmap
    st.markdown('<div class="ez-card">', unsafe_allow_html=True)
    st.markdown('<div class="ez-card-title"><span>📅 Transaction Calendar Heatmap</span><span style="font-size:0.8rem; color:#8c827a;">Daily Spend Intensity</span></div>', unsafe_allow_html=True)
    
    # Aggregate daily spending
    daily_df = df_active.groupby(df_active["date"].dt.date)["amount"].sum().reset_index()
    if not daily_df.empty:
        daily_df["day_str"] = pd.to_datetime(daily_df["date"]).dt.strftime("%d %b (%a)")
        fig_heat = px.density_heatmap(
            daily_df,
            x="date",
            y=["Expenses"] * len(daily_df),
            z="amount",
            nbinsx=31,
            color_continuous_scale=[[0, "#fff7ed"], [0.5, "#fdba74"], [1.0, "#c2410c"]],
            labels={"date": "Date", "z": "Spend (₹)"}
        )
        fig_heat.update_layout(
            height=120,
            margin=dict(l=10, r=10, t=10, b=20),
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            yaxis_visible=False,
            coloraxis_showscale=False
        )
        st.plotly_chart(fig_heat, use_container_width=True)
    else:
        st.write("No transaction dates in this period.")
    st.markdown('</div>', unsafe_allow_html=True)

    # 2. Side-by-Side: Category Ranking (Left) & Smooth Wave Trend (Right)
    col_rank, col_wave = st.columns([2, 3])

    with col_rank:
        st.markdown('<div class="ez-card">', unsafe_allow_html=True)
        st.markdown('<div class="ez-card-title"><span>🏆 Expense Category Ranking</span></div>', unsafe_allow_html=True)
        
        cat_ranking = df_active.groupby("category")["amount"].sum().reset_index().sort_values(by="amount", ascending=False)
        colors = ["#c26d3d", "#d97706", "#2563eb", "#059669", "#7c3aed", "#db2777", "#64748b"]
        
        if not cat_ranking.empty:
            max_amt = cat_ranking["amount"].max()
            for idx, r in cat_ranking.iterrows():
                pct = (r["amount"] / total_expenses * 100) if total_expenses > 0 else 0
                bar_pct = min(100, int((r["amount"] / max_amt * 100))) if max_amt > 0 else 0
                color = colors[idx % len(colors)]
                st.markdown(f"""
                <div class="cat-bar-container">
                    <div class="cat-bar-header">
                        <span>{r['category']}</span>
                        <span>₹{r['amount']:,.0f} <span style="color:#78716c; font-size:0.8rem;">({pct:.1f}%)</span></span>
                    </div>
                    <div class="cat-bar-bg">
                        <div class="cat-bar-fill" style="width: {bar_pct}%; background-color: {color};"></div>
                    </div>
                </div>
                """, unsafe_allow_html=True)
        else:
            st.write("No categories to rank.")
        st.markdown('</div>', unsafe_allow_html=True)

    with col_wave:
        st.markdown('<div class="ez-card">', unsafe_allow_html=True)
        st.markdown('<div class="ez-card-title"><span>🌊 Expense Trends (Smooth Wave)</span></div>', unsafe_allow_html=True)
        
        # Smooth Spline Curve for Wave Chart
        if not daily_df.empty:
            daily_sorted = daily_df.sort_values(by="date")
            fig_wave = go.Figure()
            fig_wave.add_trace(go.Scatter(
                x=daily_sorted["date"],
                y=daily_sorted["amount"],
                mode="lines",
                fill="tozeroy",
                line_shape="spline",
                line=dict(color="#c26d3d", width=3),
                fillcolor="rgba(194, 109, 61, 0.22)",
                name="Daily Spend"
            ))
            fig_wave.update_layout(
                height=320,
                margin=dict(l=10, r=10, t=20, b=20),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                xaxis=dict(showgrid=True, gridcolor="#f1ebe3"),
                yaxis=dict(showgrid=True, gridcolor="#f1ebe3", tickprefix="₹")
            )
            st.plotly_chart(fig_wave, use_container_width=True)
        else:
            st.write("No trend points.")
        st.markdown('</div>', unsafe_allow_html=True)

# ────────────────────────────────────────────────────────────────────────────
# TAB 2: INSIGHTS TREEMAP EXPLORER (Panel 5 in ezBookkeeping)
# ────────────────────────────────────────────────────────────────────────────
with ez_tab2:
    st.markdown('<div class="ez-card">', unsafe_allow_html=True)
    st.markdown("""
    <div class="ez-card-title">
        <span>🗺️ Interactive Spend Treemap (Category ➔ Merchant ➔ Items)</span>
        <span style="font-size:0.85rem; color:#8c827a;">Click any block to zoom in and inspect sub-items</span>
    </div>
    """, unsafe_allow_html=True)
    
    # Build Multi-level Treemap Hierarchy
    treemap_data = []
    
    # 1. Base from Approved Expenses (Category -> Merchant)
    for idx, r in df_active.iterrows():
        treemap_data.append({
            "category": r.get("category", "Misc"),
            "merchant": r.get("merchant", "Unknown"),
            "item_name": r.get("description", r.get("merchant", "General Spend")),
            "amount": float(r.get("amount", 0))
        })
    
    # 2. Enrich with Bill_Items if available!
    if not df_items_active.empty:
        for idx, itm in df_items_active.iterrows():
            treemap_data.append({
                "category": "Groceries" if "zepto" in str(itm.get("merchant","")).lower() or "swiggy" in str(itm.get("merchant","")).lower() else "Items",
                "merchant": itm.get("merchant", "Merchant"),
                "item_name": itm.get("item_name", "Item"),
                "amount": float(itm.get("line_price", 0))
            })
            
    df_tree = pd.DataFrame(treemap_data)
    
    if not df_tree.empty and df_tree["amount"].sum() > 0:
        fig_tree = px.treemap(
            df_tree,
            path=["category", "merchant", "item_name"],
            values="amount",
            color="amount",
            color_continuous_scale=["#fef3c7", "#f59e0b", "#d97706", "#b45309", "#92400e"],
            title="Spend Distribution (Click on any box to drill down)"
        )
        fig_tree.update_layout(
            height=580,
            margin=dict(l=10, r=10, t=40, b=10),
            paper_bgcolor="rgba(0,0,0,0)"
        )
        st.plotly_chart(fig_tree, use_container_width=True)
    else:
        st.info("No data available for Treemap.")
    st.markdown('</div>', unsafe_allow_html=True)

# ────────────────────────────────────────────────────────────────────────────
# TAB 3: TRANSACTION LEDGER (Panel 3 in ezBookkeeping)
# ────────────────────────────────────────────────────────────────────────────
with ez_tab3:
    st.markdown('<div class="ez-card">', unsafe_allow_html=True)
    st.markdown('<div class="ez-card-title"><span>📑 Transaction Book</span></div>', unsafe_allow_html=True)
    
    search_term = st.text_input("🔍 Search by merchant, note, or amount:", "")
    
    ledger_view = df_active.copy()
    if search_term:
        mask = (
            ledger_view["merchant"].astype(str).str.contains(search_term, case=False, na=False) |
            ledger_view["description"].astype(str).str.contains(search_term, case=False, na=False) |
            ledger_view["category"].astype(str).str.contains(search_term, case=False, na=False) |
            ledger_view["amount"].astype(str).str.contains(search_term, na=False)
        )
        ledger_view = ledger_view[mask]
        
    # Group by Date exactly like ezBookkeeping
    if not ledger_view.empty:
        ledger_view = ledger_view.sort_values(by="date", ascending=False)
        current_date_group = None
        
        for idx, row in ledger_view.iterrows():
            date_label = row.get("formatted_date", "Date Unknown")
            if date_label != current_date_group:
                current_date_group = date_label
                st.markdown(f'<div class="ledger-date-header">🗓️ {current_date_group}</div>', unsafe_allow_html=True)
            
            c_merch, c_cat, c_mode, c_amt, c_link = st.columns([3, 2, 2, 2, 2])
            with c_merch:
                st.markdown(f"**{row.get('merchant', 'Unknown')}**  \n<span style='font-size:0.8rem; color:#78716c;'>{row.get('description','')}</span>", unsafe_allow_html=True)
            with c_cat:
                st.markdown(f"`{row.get('category','Misc')}`")
            with c_mode:
                st.markdown(f"<span style='color:#78716c; font-size:0.85rem;'>💳 {row.get('payment_mode','')}</span>", unsafe_allow_html=True)
            with c_amt:
                st.markdown(f"<span style='font-size:1.05rem; font-weight:700; color:#b86230;'>₹{row.get('amount',0):,.2f}</span>", unsafe_allow_html=True)
            with c_link:
                b_url = str(row.get("bill_link", ""))
                if len(b_url) > 10:
                    st.markdown(f"[🧾 View Receipt]({b_url})")
                else:
                    st.markdown("<span style='color:#a8a29e; font-size:0.8rem;'>No receipt</span>", unsafe_allow_html=True)
    else:
        st.write("No matching transactions.")
        
    st.markdown('</div>', unsafe_allow_html=True)

# ────────────────────────────────────────────────────────────────────────────
# TAB 4: GROCERY & MICRO-ITEM EXPLORER
# ────────────────────────────────────────────────────────────────────────────
with ez_tab4:
    st.markdown('<div class="ez-card">', unsafe_allow_html=True)
    st.markdown('<div class="ez-card-title"><span>🛒 Micro-Item Intelligence & Food Tracking</span><span style="font-size:0.85rem; color:#8c827a;">Parsed directly from uploaded receipt photos</span></div>', unsafe_allow_html=True)
    
    if df_items_active.empty:
        st.info("ℹ️ No line-items found for this selection. When you upload a bill photo on Telegram (Zepto, Instamart, Blinkit, D-Mart), every individual item like Carrot, Milk, or Pomegranate is cataloged here!")
    else:
        col_it_left, col_it_right = st.columns([3, 2])
        
        with col_it_left:
            st.markdown("##### 🏆 Most Frequent Purchases")
            item_summary = df_items_active.groupby("item_name").agg(
                times_ordered=("item_name", "count"),
                total_spent=("line_price", "sum"),
                avg_price=("line_price", "mean")
            ).reset_index().sort_values(by="times_ordered", ascending=False).head(15)
            
            fig_it = px.bar(
                item_summary,
                x="times_ordered",
                y="item_name",
                orientation="h",
                labels={"times_ordered": "Order Count", "item_name": "Item"},
                color="total_spent",
                color_continuous_scale=["#fed7aa", "#ea580c", "#9a3412"],
                title="Top 15 Items by Frequency"
            )
            fig_it.update_layout(
                yaxis=dict(autorange="reversed"),
                height=450,
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)"
            )
            st.plotly_chart(fig_it, use_container_width=True)
            
        with col_it_right:
            st.markdown("##### 🥗 Micro-Category Breakdown")
            micro_agg = df_items_active.groupby("micro_category")["line_price"].sum().reset_index().sort_values(by="line_price", ascending=False)
            fig_pie = px.pie(
                micro_agg,
                names="micro_category",
                values="line_price",
                hole=0.45,
                color_discrete_sequence=["#c26d3d", "#f59e0b", "#10b981", "#6366f1", "#ec4899", "#8b5cf6"]
            )
            fig_pie.update_layout(
                height=450,
                margin=dict(l=10, r=10, t=10, b=10),
                paper_bgcolor="rgba(0,0,0,0)"
            )
            st.plotly_chart(fig_pie, use_container_width=True)
            
        st.write("---")
        st.markdown("##### 🔎 Item Search & Price History")
        item_query = st.text_input("Type an item name (e.g. 'Carrot', 'Milk', 'Pomegranate', 'Coke'):", "")
        if item_query:
            filtered_match = df_items_active[df_items_active["item_name"].str.contains(item_query, case=False, na=False)]
            if not filtered_match.empty:
                st.dataframe(
                    filtered_match[["date", "merchant", "item_name", "micro_category", "quantity", "unit", "line_price", "bill_link"]].sort_values(by="date", ascending=False),
                    use_container_width=True
                )
            else:
                st.warning(f"No records found for '{item_query}'.")
        else:
            st.dataframe(
                df_items_active[["date", "merchant", "item_name", "micro_category", "quantity", "unit", "line_price"]].head(25),
                use_container_width=True
            )
            
    st.markdown('</div>', unsafe_allow_html=True)
