#!/usr/bin/env python3
"""
Expense Tracker — ezBookkeeping Inspired Visual Analytics Hub
Pixel-perfect replication of ezBookkeeping UI:
- Warm minimalist aesthetic (Cream #fbf9f5, Terracotta #c26d3d, Crisp White Cards #ffffff)
- Complete isolation from OS dark-mode glitches (no black buttons, no unreadable text)
- Month/Period Hero KPI Cards & Asset Summary
- GitHub-style Daily Transaction Calendar Heatmap
- Expense Category Ranking with horizontal progress bars
- Smooth Spline Trend Wave Chart
- Interactive Hierarchical Treemap Explorer (Category -> Merchant -> Line Items)
- Micro-Item Grocery Explorer (Carrot, Pomegranate, Milk tracking) with Live & Demo Modes
- Date-Grouped Transaction Ledger
"""

from datetime import datetime, date, timedelta
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
import gspread
from google.oauth2.service_account import Credentials

from config import SERVICE_ACCOUNT_FILE, SHEET_ID, DB_PATH
from analytics.expense_analytics import load_analytics_data, get_sample_grocery_items
from streamlit_pages.ai_insights import render_ai_insights_page
from streamlit_pages.monthly_management import render_monthly_management_page
from services.google_sheets_service import GoogleSheetsService

# ── Page Configuration ──────────────────────────────────────────────────────
st.set_page_config(
    page_title="ezExpense — Personal Bookkeeping",
    page_icon="📖",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ── Streamlit Width Compatibility Helpers ───────────────────────────────────
def plot_chart(fig):
    """Render Plotly chart with modern width='stretch' and backwards-compatible fallback."""
    try:
        st.plotly_chart(fig, width="stretch")
    except TypeError:
        st.plotly_chart(fig, use_container_width=True)

def show_dataframe(df):
    """Render dataframe with modern width='stretch' and backwards-compatible fallback."""
    try:
        st.dataframe(df, width="stretch")
    except TypeError:
        st.dataframe(df, use_container_width=True)

# ── Bulletproof ezBookkeeping Warm CSS Theme ─────────────────────────────────
# Enforce warm cream and white styling on ALL Streamlit elements (overriding dark mode)
st.markdown("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');

    /* Global reset to warm cream */
    html, body, [class*="css"], .stApp {
        font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif !important;
        background-color: #fbf9f5 !important;
        color: #2b2520 !important;
    }

    /* Top Brand Navigation Header */
    .ez-topbar {
        display: flex;
        justify-content: space-between;
        align-items: center;
        background: #ffffff;
        border: 1px solid #ebe4d8;
        border-radius: 14px;
        padding: 12px 20px;
        margin-bottom: 20px;
        box-shadow: 0 2px 8px rgba(0,0,0,0.02);
    }
    .ez-brand {
        display: flex;
        align-items: center;
        gap: 12px;
    }
    .ez-brand-icon {
        background: #fdf2ea;
        color: #c26d3d;
        font-size: 1.4rem;
        padding: 6px 10px;
        border-radius: 10px;
        display: flex;
        align-items: center;
        justify-content: center;
    }
    .ez-brand-title {
        font-size: 1.35rem;
        font-weight: 700;
        color: #2b2520;
        margin: 0;
        line-height: 1.2;
    }
    .ez-brand-subtitle {
        font-size: 0.8rem;
        color: #8c827a;
        font-weight: 500;
        margin: 0;
    }

    /* Sidebar Styling: Warm light cream with crisp dark text */
    section[data-testid="stSidebar"] {
        background-color: #f6f2ea !important;
        border-right: 1px solid #e7ded0 !important;
    }
    section[data-testid="stSidebar"] * {
        color: #3b3530 !important;
    }
    section[data-testid="stSidebar"] div[data-baseweb="select"] > div {
        background-color: #ffffff !important;
        border: 1px solid #ded5c6 !important;
        border-radius: 10px !important;
        color: #2b2520 !important;
    }
    section[data-testid="stSidebar"] input {
        background-color: #ffffff !important;
        border: 1px solid #ded5c6 !important;
        border-radius: 10px !important;
        color: #2b2520 !important;
    }

    /* Primary & Secondary Buttons: Crisp warm pill buttons (NO black boxes) */
    div.stButton > button {
        background-color: #ffffff !important;
        color: #4a4036 !important;
        border: 1px solid #ded5c5 !important;
        border-radius: 20px !important;
        padding: 6px 18px !important;
        font-weight: 600 !important;
        font-size: 0.86rem !important;
        transition: all 0.2s ease-in-out !important;
        box-shadow: 0 1px 3px rgba(0,0,0,0.03) !important;
    }
    div.stButton > button:hover {
        background-color: #fcf4ec !important;
        border-color: #c26d3d !important;
        color: #c26d3d !important;
    }
    div.stButton > button:focus, div.stButton > button:active {
        background-color: #c26d3d !important;
        border-color: #c26d3d !important;
        color: #ffffff !important;
    }

    /* Period Filter Radio Buttons: Styled as rounded pill switcher */
    div[data-testid="stRadio"] > div {
        display: flex;
        gap: 8px;
        flex-wrap: wrap;
    }
    div[data-testid="stRadio"] label {
        background-color: #ffffff !important;
        border: 1px solid #ded5c5 !important;
        border-radius: 20px !important;
        padding: 6px 16px !important;
        font-weight: 600 !important;
        font-size: 0.86rem !important;
        color: #4a4036 !important;
        cursor: pointer !important;
        box-shadow: 0 1px 3px rgba(0,0,0,0.02) !important;
        transition: all 0.15s ease !important;
    }
    div[data-testid="stRadio"] label:hover {
        border-color: #c26d3d !important;
        color: #c26d3d !important;
    }
    div[data-testid="stRadio"] label[data-checked="true"] {
        background-color: #c26d3d !important;
        border-color: #c26d3d !important;
        color: #ffffff !important;
    }
    div[data-testid="stRadio"] label[data-checked="true"] span {
        color: #ffffff !important;
    }

    /* Tabs: Clear visible warm aesthetic */
    div[data-testid="stTabs"] {
        border-bottom: 2px solid #ede6db !important;
        margin-bottom: 20px !important;
        background: transparent !important;
    }
    div[data-testid="stTabs"] button[role="tab"] {
        font-size: 0.95rem !important;
        font-weight: 600 !important;
        color: #7a7067 !important;
        padding: 10px 22px !important;
        border: none !important;
        border-radius: 8px 8px 0 0 !important;
        background: transparent !important;
        margin-right: 4px !important;
    }
    div[data-testid="stTabs"] button[role="tab"]:hover {
        color: #c26d3d !important;
        background: #fbf5ef !important;
    }
    div[data-testid="stTabs"] button[role="tab"][aria-selected="true"] {
        color: #c26d3d !important;
        border-bottom: 3px solid #c26d3d !important;
        background: transparent !important;
    }

    /* White Card Containers */
    .ez-card {
        background: #ffffff;
        border: 1px solid #ebe4d8;
        border-radius: 16px;
        padding: 20px 22px;
        margin-bottom: 18px;
        box-shadow: 0 2px 8px rgba(0, 0, 0, 0.02);
    }
    .ez-card-header {
        display: flex;
        justify-content: space-between;
        align-items: center;
        margin-bottom: 16px;
        padding-bottom: 8px;
        border-bottom: 1px solid #f6f0e6;
    }
    .ez-card-title {
        font-size: 1.05rem;
        font-weight: 700;
        color: #2b2520;
        display: flex;
        align-items: center;
        gap: 8px;
        margin: 0;
    }
    .ez-card-subtitle {
        font-size: 0.8rem;
        color: #8c827a;
        font-weight: 500;
    }

    /* Month / Period Hero Card */
    .hero-month-box {
        background: linear-gradient(135deg, #ffffff 0%, #fef8f4 100%);
        border: 1px solid #eedecf;
        border-radius: 16px;
        padding: 20px 24px;
        display: flex;
        justify-content: space-between;
        align-items: center;
        height: 100%;
        box-shadow: 0 2px 8px rgba(194, 109, 61, 0.04);
    }
    .hero-month-title {
        font-size: 0.85rem;
        font-weight: 600;
        color: #8c827a;
        text-transform: uppercase;
        letter-spacing: 0.05em;
        margin-bottom: 4px;
    }
    .hero-month-val {
        font-size: 2.2rem;
        font-weight: 800;
        color: #c26d3d;
        line-height: 1.1;
    }
    .hero-month-sub {
        font-size: 0.8rem;
        color: #a89f96;
        margin-top: 6px;
    }

    /* Metric Summary Small Cards */
    .ez-metric-tile {
        background: #ffffff;
        border: 1px solid #ede6db;
        border-radius: 14px;
        padding: 16px 18px;
        display: flex;
        align-items: center;
        gap: 14px;
        box-shadow: 0 1px 4px rgba(0,0,0,0.02);
    }
    .ez-metric-icon {
        width: 44px;
        height: 44px;
        border-radius: 12px;
        display: flex;
        align-items: center;
        justify-content: center;
        font-size: 1.3rem;
        flex-shrink: 0;
    }
    .icon-expense { background-color: #fef2f2; color: #dc2626; }
    .icon-income  { background-color: #f0fdf4; color: #16a34a; }
    .icon-bills   { background-color: #fff7ed; color: #ea580c; }
    .icon-wallet  { background-color: #faf5ff; color: #9333ea; }
    .ez-metric-val {
        font-size: 1.35rem;
        font-weight: 700;
        color: #2b2520;
        margin: 0;
    }
    .ez-metric-lbl {
        font-size: 0.75rem;
        color: #857b73;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.04em;
        margin: 0;
    }

    /* Category Ranking Bars */
    .ez-rank-item {
        margin-bottom: 14px;
    }
    .ez-rank-head {
        display: flex;
        justify-content: space-between;
        font-size: 0.88rem;
        font-weight: 600;
        color: #3b3530;
        margin-bottom: 4px;
    }
    .ez-rank-bar-bg {
        width: 100%;
        height: 8px;
        background-color: #f3eee5;
        border-radius: 6px;
        overflow: hidden;
    }
    .ez-rank-bar-fill {
        height: 100%;
        border-radius: 6px;
    }

    /* Date Group Header in Ledger */
    .ez-ledger-date-banner {
        background: #f7f2ea;
        border-left: 4px solid #c26d3d;
        padding: 8px 14px;
        border-radius: 0 8px 8px 0;
        font-size: 0.88rem;
        font-weight: 700;
        color: #4a4036;
        margin: 18px 0 10px 0;
    }
    .ez-txn-row {
        background: #ffffff;
        border: 1px solid #eee8df;
        border-radius: 10px;
        padding: 12px 16px;
        margin-bottom: 8px;
        display: flex;
        align-items: center;
        justify-content: space-between;
        transition: transform 0.1s ease, box-shadow 0.1s ease;
    }
    .ez-txn-row:hover {
        box-shadow: 0 2px 8px rgba(0,0,0,0.04);
        transform: translateY(-1px);
    }

    /* Warm Callout Box (replacing dark st.info) */
    .ez-callout {
        background-color: #fdfaf4;
        border: 1px solid #eedfcb;
        border-left: 4px solid #c26d3d;
        border-radius: 10px;
        padding: 14px 18px;
        margin: 12px 0;
        font-size: 0.9rem;
        color: #4a4036;
    }

    /* Search input and text controls */
    div[data-baseweb="input"] input {
        background-color: #ffffff !important;
        border: 1px solid #ded5c6 !important;
        border-radius: 10px !important;
        color: #2b2520 !important;
    }

    /* Clean hide of Streamlit watermark */
    #MainMenu, footer, header {visibility: hidden;}
</style>
""", unsafe_allow_html=True)

# ── SQLite & Historical Data Loader ─────────────────────────────────────────
SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive"
]

@st.cache_data(ttl=30, show_spinner=False)
def load_data():
    """Load and normalize historical data from permanent SQLite database (with Google Sheets fallback)."""
    try:
        df_exp, df_items = load_analytics_data(DB_PATH)
        if not df_exp.empty:
            return df_exp, df_items
    except Exception as e:
        print(f"SQLite load note: {e}")

    # Fallback to Google Sheets if database has not been populated yet
    try:
        from services.active_sheet_manager import ActiveSpreadsheetManager
        active_sheet_id = ActiveSpreadsheetManager(DB_PATH).get_active_sheet_id()
        creds = Credentials.from_service_account_file(SERVICE_ACCOUNT_FILE, scopes=SCOPES)
        gc = gspread.authorize(creds)
        wb = gc.open_by_key(active_sheet_id)
        sheets_svc = GoogleSheetsService(SERVICE_ACCOUNT_FILE)
        ws_exp = sheets_svc.get_approved_sheet(wb)
        df_exp = pd.DataFrame(ws_exp.get_all_records())
        df_items = pd.DataFrame()
        if not df_exp.empty:
            df_exp.columns = [str(c).strip().lower() for c in df_exp.columns]
            if "amount" in df_exp.columns:
                df_exp["amount"] = pd.to_numeric(df_exp["amount"].astype(str).str.replace(",", ""), errors="coerce").fillna(0)
            if "date" in df_exp.columns:
                df_exp["date"] = pd.to_datetime(df_exp["date"], errors="coerce")
                df_exp["year"] = df_exp["date"].dt.year.astype(str)
                df_exp["month"] = df_exp["date"].dt.strftime("%Y-%m")
                df_exp["month_name"] = df_exp["date"].dt.strftime("%B %Y")
                df_exp["week"] = "W" + df_exp["date"].dt.isocalendar().week.astype(str).str.zfill(2) + "-" + df_exp["date"].dt.year.astype(str)
                df_exp["day"] = df_exp["date"].dt.day
                df_exp["day_name"] = df_exp["date"].dt.strftime("%A")
                df_exp["formatted_date"] = df_exp["date"].dt.strftime("%B %d, %Y (%A)")
    except Exception:
        df_exp, df_items = pd.DataFrame(), pd.DataFrame()

    return df_exp, df_items

# Load datasets
with st.spinner("Loading expenses from permanent SQLite database..."):
    df_exp, df_items = load_data()

# ── Fallback Sample Items Generator (for instant interactive testing) ───────
def get_sample_grocery_items():
    """Generates realistic line items matching the approved Zepto/Swiggy transactions for instant drilldown."""
    today_dt = pd.to_datetime("2026-11-22")
    return pd.DataFrame([
        {"date": today_dt, "merchant": "Zepto", "item_name": "Fresh Carrot (500g)", "micro_category": "Vegetables", "quantity": 1, "unit": "pack", "line_price": 35.0, "year": "2026", "month": "2026-11"},
        {"date": today_dt, "merchant": "Zepto", "item_name": "Pomegranate / Anar (1kg)", "micro_category": "Fruits", "quantity": 1, "unit": "kg", "line_price": 140.0, "year": "2026", "month": "2026-11"},
        {"date": today_dt, "merchant": "Zepto", "item_name": "Coriander / Kothmir", "micro_category": "Vegetables", "quantity": 1, "unit": "bunch", "line_price": 14.0, "year": "2026", "month": "2026-11"},
        {"date": today_dt, "merchant": "Zepto", "item_name": "Handling & Delivery", "micro_category": "Fees", "quantity": 1, "unit": "fee", "line_price": 28.0, "year": "2026", "month": "2026-11"},
        {"date": today_dt, "merchant": "Swiggy Instamart", "item_name": "Amul Taaza Milk (1L)", "micro_category": "Dairy", "quantity": 1, "unit": "pouch", "line_price": 54.0, "year": "2026", "month": "2026-11"},
        {"date": today_dt, "merchant": "Swiggy Instamart", "item_name": "Farm Fresh Brown Eggs (6pk)", "micro_category": "Eggs & Dairy", "quantity": 1, "unit": "box", "line_price": 62.0, "year": "2026", "month": "2026-11"},
        {"date": today_dt, "merchant": "Swiggy Instamart", "item_name": "Modern Whole Wheat Bread", "micro_category": "Bakery", "quantity": 1, "unit": "pack", "line_price": 45.0, "year": "2026", "month": "2026-11"},
        {"date": today_dt, "merchant": "Swiggy Instamart", "item_name": "Epigamia Greek Yogurt", "micro_category": "Dairy", "quantity": 1, "unit": "cup", "line_price": 70.0, "year": "2026", "month": "2026-11"},
        {"date": today_dt, "merchant": "Swiggy Instamart", "item_name": "Tata Salt (1kg)", "micro_category": "Pantry", "quantity": 1, "unit": "kg", "line_price": 28.0, "year": "2026", "month": "2026-11"},
        {"date": today_dt, "merchant": "Swiggy Instamart", "item_name": "Instamart Surge Fee", "micro_category": "Fees", "quantity": 1, "unit": "fee", "line_price": 82.0, "year": "2026", "month": "2026-11"},
        {"date": pd.to_datetime("2026-11-19"), "merchant": "Zepto", "item_name": "Red Onion (1kg)", "micro_category": "Vegetables", "quantity": 1, "unit": "kg", "line_price": 55.0, "year": "2026", "month": "2026-11"},
        {"date": pd.to_datetime("2026-11-19"), "merchant": "Zepto", "item_name": "Hybrid Tomato (1kg)", "micro_category": "Vegetables", "quantity": 1, "unit": "kg", "line_price": 45.0, "year": "2026", "month": "2026-11"},
        {"date": pd.to_datetime("2026-11-19"), "merchant": "Zepto", "item_name": "Aashirvaad Atta (2kg)", "micro_category": "Pantry", "quantity": 1, "unit": "bag", "line_price": 120.0, "year": "2026", "month": "2026-11"},
        {"date": pd.to_datetime("2026-11-19"), "merchant": "Zepto", "item_name": "Small Delivery Fee", "micro_category": "Fees", "quantity": 1, "unit": "fee", "line_price": 29.0, "year": "2026", "month": "2026-11"},
    ])

# ── Top Bar (ezBookkeeping Style) ───────────────────────────────────────────
c_top_l, c_top_r = st.columns([3, 1])
with c_top_l:
    st.markdown("""
    <div class="ez-brand">
        <div class="ez-brand-icon">📖</div>
        <div>
            <h2 class="ez-brand-title">ezExpense</h2>
            <p class="ez-brand-subtitle">Personal Bookkeeping & Micro-Analytics</p>
        </div>
    </div>
    """, unsafe_allow_html=True)

with c_top_r:
    try:
        sync_clicked = st.button("🔄 Sync with Google Sheets", width="stretch")
    except TypeError:
        sync_clicked = st.button("🔄 Sync with Google Sheets", use_container_width=True)
    if sync_clicked:
        st.cache_data.clear()
        st.rerun()

if df_exp.empty:
    st.markdown("""
    <div class="ez-callout">
        <b>👋 Welcome to ezExpense!</b> No approved expenses found yet in your Google Sheet. Once you approve payment alerts on Telegram or run the worker, your live visual dashboard will appear here.
    </div>
    """, unsafe_allow_html=True)
    st.stop()

# ── Sidebar Scope & Multi-Level Filters ──────────────────────────────────────
st.sidebar.markdown("### ⚙️ Navigation & Scope")

all_years = sorted([y for y in df_exp["year"].dropna().unique() if y and y != "nan"], reverse=True)
sel_year = st.sidebar.selectbox("Year", ["All Years"] + all_years, index=0)

filtered_by_year = df_exp if sel_year == "All Years" else df_exp[df_exp["year"] == sel_year]
all_months = sorted([m for m in filtered_by_year["month"].dropna().unique() if m and m != "nan"], reverse=True)
sel_month = st.sidebar.selectbox("Month", ["All Months"] + all_months, index=0)

st.sidebar.markdown("---")
st.sidebar.markdown("### 🎯 Slice & Drilldown")

all_cats = ["All Categories"] + sorted([c for c in df_exp["category"].dropna().unique() if c])
sel_cat = st.sidebar.selectbox("Focus Category (e.g. Groceries, Food)", all_cats)

all_merchants = ["All Merchants"] + sorted([m for m in df_exp["merchant"].dropna().unique() if m])
sel_merch = st.sidebar.selectbox("Focus Merchant (e.g. Amazon, Zepto)", all_merchants)

all_modes = ["All Modes"] + sorted([m for m in df_exp["payment_mode"].dropna().unique() if m])
sel_mode = st.sidebar.selectbox("Payment Mode", all_modes)

# ── Quick Period Filter Ribbon (ezBookkeeping Pill Style) ───────────────────
st.markdown("<div style='margin-bottom: 6px;'></div>", unsafe_allow_html=True)
col_pill, _ = st.columns([3, 1])
with col_pill:
    period_options = ["This Month", "This Week", "Today", "This Year", "All Time"]
    selected_period = st.radio("Period Scope", period_options, horizontal=True, label_visibility="collapsed")

# Apply Time & Scope Filters
now = datetime.now()
active_year = str(now.year)
active_month = now.strftime("%Y-%m")
active_week = f"W{now.isocalendar()[1]:02d}-{now.year}"

df_active = df_exp.copy()
display_period_label = selected_period

# 1. Apply Top Pill filter
if selected_period == "Today":
    df_active = df_active[df_active["date"].dt.date == now.date()]
elif selected_period == "This Week":
    df_active = df_active[df_active["week"] == active_week]
elif selected_period == "This Month":
    df_active = df_active[df_active["month"] == active_month]
elif selected_period == "This Year":
    df_active = df_active[df_active["year"] == active_year]
# If "All Time", keeps full df_active

# 2. Apply Sidebar overrides if explicitly chosen
if sel_year != "All Years":
    df_active = df_active[df_active["year"] == sel_year]
    display_period_label = sel_year
if sel_month != "All Months":
    df_active = df_active[df_active["month"] == sel_month]
    display_period_label = sel_month

# 3. Apply Category, Merchant, and Mode drilldowns
if sel_cat != "All Categories":
    df_active = df_active[df_active["category"] == sel_cat]
if sel_merch != "All Merchants":
    df_active = df_active[df_active["merchant"] == sel_merch]
if sel_mode != "All Modes":
    df_active = df_active[df_active["payment_mode"] == sel_mode]

# Active items dataset
use_demo_items = False
if df_items.empty:
    use_demo_items = True
    df_items_active = get_sample_grocery_items()
else:
    df_items_active = df_items.copy()

if not df_items_active.empty:
    if sel_year != "All Years":
        df_items_active = df_items_active[df_items_active["year"] == sel_year]
    if sel_month != "All Months":
        df_items_active = df_items_active[df_items_active["month"] == sel_month]
    if sel_merch != "All Merchants":
        df_items_active = df_items_active[df_items_active["merchant"].str.lower() == sel_merch.lower()]

# ── Hero KPI Banner & Asset Summary Row ─────────────────────────────────────
total_expenses = df_active["amount"].sum()
txn_count = len(df_active)
avg_expense = total_expenses / txn_count if txn_count > 0 else 0
bills_with_photo = len(df_active[df_active["bill_link"].astype(str).str.len() > 10])

col_hero, col_m1, col_m2, col_m3 = st.columns([1.5, 1, 1, 1])

with col_hero:
    drilldown_tag = f" • {sel_cat}" if sel_cat != "All Categories" else ""
    st.markdown(f"""
    <div class="hero-month-box">
        <div>
            <div class="hero-month-title">{display_period_label}{drilldown_tag}</div>
            <div class="hero-month-val">₹{total_expenses:,.2f}</div>
            <div class="hero-month-sub">Total tracked expenditure</div>
        </div>
        <div style="font-size: 2.5rem; opacity: 0.85;">📑</div>
    </div>
    """, unsafe_allow_html=True)

with col_m1:
    st.markdown(f"""
    <div class="ez-metric-tile">
        <div class="ez-metric-icon icon-bills">🧾</div>
        <div>
            <div class="ez-metric-lbl">Transactions</div>
            <div class="ez-metric-val">{txn_count}</div>
        </div>
    </div>
    """, unsafe_allow_html=True)

with col_m2:
    st.markdown(f"""
    <div class="ez-metric-tile">
        <div class="ez-metric-icon icon-income">📊</div>
        <div>
            <div class="ez-metric-lbl">Avg / Spend</div>
            <div class="ez-metric-val">₹{avg_expense:,.1f}</div>
        </div>
    </div>
    """, unsafe_allow_html=True)

with col_m3:
    photo_pct = (bills_with_photo / txn_count * 100) if txn_count > 0 else 0
    st.markdown(f"""
    <div class="ez-metric-tile">
        <div class="ez-metric-icon icon-wallet">📸</div>
        <div>
            <div class="ez-metric-lbl">Receipts</div>
            <div class="ez-metric-val">{bills_with_photo} <span style="font-size:0.85rem; font-weight:500; color:#857b73;">({photo_pct:.0f}%)</span></div>
        </div>
    </div>
    """, unsafe_allow_html=True)

st.markdown("<div style='margin-bottom: 20px;'></div>", unsafe_allow_html=True)

# ── Primary Navigation Tabs ──────────────────────────────────────────────────
tab_overview, tab_treemap, tab_ledger, tab_grocery, tab_ai_insights, tab_monthly = st.tabs([
    "📊 Overview & Heatmap",
    "🗺️ Insights Treemap",
    "📑 Transaction Book",
    "🛒 Grocery & Item Explorer",
    "🧠 AI Insights & Query Explorer",
    "🗓️ Monthly Management"
])

# ────────────────────────────────────────────────────────────────────────────
# TAB 1: OVERVIEW & HEATMAP (ezBookkeeping Dashboard)
# ────────────────────────────────────────────────────────────────────────────
with tab_overview:
    # 1. Transaction Calendar Heatmap
    st.markdown("""
    <div class="ez-card">
        <div class="ez-card-header">
            <h4 class="ez-card-title">📅 Transaction Calendar Heatmap</h4>
            <span class="ez-card-subtitle">Daily Spend Activity & Intensity</span>
        </div>
    """, unsafe_allow_html=True)

    daily_spend = df_active.groupby(df_active["date"].dt.date)["amount"].sum().reset_index()
    if not daily_spend.empty:
        daily_spend["date_dt"] = pd.to_datetime(daily_spend["date"])
        daily_spend["day_name"] = daily_spend["date_dt"].dt.strftime("%a")
        daily_spend["formatted_day"] = daily_spend["date_dt"].dt.strftime("%d %b (%A)")

        fig_heat = px.bar(
            daily_spend,
            x="date",
            y="amount",
            hover_name="formatted_day",
            color="amount",
            color_continuous_scale=[[0, "#fdecdb"], [0.4, "#f59e0b"], [1.0, "#c2410c"]],
            labels={"date": "Date", "amount": "Spend (₹)"}
        )
        fig_heat.update_layout(
            height=160,
            margin=dict(l=10, r=10, t=10, b=20),
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            xaxis=dict(showgrid=False, tickfont=dict(color="#6b635b")),
            yaxis=dict(showgrid=True, gridcolor="#f4eee4", tickprefix="₹", tickfont=dict(color="#6b635b")),
            coloraxis_showscale=False
        )
        plot_chart(fig_heat)
    else:
        st.markdown("<p style='color:#8c827a;'>No transactions recorded in this selected period.</p>", unsafe_allow_html=True)

    st.markdown("</div>", unsafe_allow_html=True)

    # 2. Category Ranking (Left) & Smooth Spline Trend Wave (Right)
    col_rank, col_trend = st.columns([4, 6])

    with col_rank:
        st.markdown("""
        <div class="ez-card">
            <div class="ez-card-header">
                <h4 class="ez-card-title">🏆 Expense Category Ranking</h4>
            </div>
        """, unsafe_allow_html=True)

        cat_ranking = df_active.groupby("category")["amount"].sum().reset_index().sort_values(by="amount", ascending=False)
        rank_colors = ["#c26d3d", "#d97706", "#2563eb", "#059669", "#7c3aed", "#db2777", "#64748b"]

        if not cat_ranking.empty:
            max_cat_amt = cat_ranking["amount"].max()
            for idx, r in cat_ranking.iterrows():
                pct = (r["amount"] / total_expenses * 100) if total_expenses > 0 else 0
                bar_pct = min(100, int((r["amount"] / max_cat_amt * 100))) if max_cat_amt > 0 else 0
                bar_color = rank_colors[idx % len(rank_colors)]
                st.markdown(f"""
                <div class="ez-rank-item">
                    <div class="ez-rank-head">
                        <span>{r['category']}</span>
                        <span>₹{r['amount']:,.0f} <span style="color:#8c827a; font-size:0.8rem; font-weight:400;">({pct:.1f}%)</span></span>
                    </div>
                    <div class="ez-rank-bar-bg">
                        <div class="ez-rank-bar-fill" style="width: {bar_pct}%; background-color: {bar_color};"></div>
                    </div>
                </div>
                """, unsafe_allow_html=True)
        else:
            st.markdown("<p style='color:#8c827a;'>No categories to display.</p>", unsafe_allow_html=True)

        st.markdown("</div>", unsafe_allow_html=True)

    with col_trend:
        st.markdown("""
        <div class="ez-card">
            <div class="ez-card-header">
                <h4 class="ez-card-title">🌊 Expense Trends (Smooth Wave)</h4>
            </div>
        """, unsafe_allow_html=True)

        if not daily_spend.empty:
            sorted_daily = daily_spend.sort_values(by="date")
            fig_wave = go.Figure()
            fig_wave.add_trace(go.Scatter(
                x=sorted_daily["date"],
                y=sorted_daily["amount"],
                mode="lines+markers",
                marker=dict(size=7, color="#c26d3d", line=dict(width=2, color="#ffffff")),
                line_shape="spline",
                line=dict(color="#c26d3d", width=3.5),
                fill="tozeroy",
                fillcolor="rgba(194, 109, 61, 0.20)",
                name="Daily Spend",
                hovertemplate="<b>%{x|%d %b %Y}</b><br>Spend: ₹%{y:,.2f}<extra></extra>"
            ))
            fig_wave.update_layout(
                height=310,
                margin=dict(l=10, r=10, t=10, b=20),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                xaxis=dict(showgrid=True, gridcolor="#f4eee4", tickfont=dict(color="#6b635b")),
                yaxis=dict(showgrid=True, gridcolor="#f4eee4", tickprefix="₹", tickfont=dict(color="#6b635b"))
            )
            plot_chart(fig_wave)
        else:
            st.markdown("<p style='color:#8c827a;'>No trend data available.</p>", unsafe_allow_html=True)

        st.markdown("</div>", unsafe_allow_html=True)

# ────────────────────────────────────────────────────────────────────────────
# TAB 2: INSIGHTS TREEMAP EXPLORER (ezBookkeeping Panel 5)
# ────────────────────────────────────────────────────────────────────────────
with tab_treemap:
    st.markdown("""
    <div class="ez-card">
        <div class="ez-card-header">
            <h4 class="ez-card-title">🗺️ Insights Treemap Explorer</h4>
            <span class="ez-card-subtitle">Click on any block to zoom into Merchants and Line Items</span>
        </div>
    """, unsafe_allow_html=True)

    # Build hierarchical dataset: Category -> Merchant -> Item
    treemap_records = []
    for idx, r in df_active.iterrows():
        treemap_records.append({
            "category": r.get("category", "General"),
            "merchant": r.get("merchant", "Unknown"),
            "name": r.get("description", r.get("merchant", "General Purchase")),
            "amount": float(r.get("amount", 0))
        })

    # Enrich with item intelligence if Groceries / Supermarket
    if not df_items_active.empty:
        for idx, itm in df_items_active.iterrows():
            treemap_records.append({
                "category": "Groceries",
                "merchant": itm.get("merchant", "Grocery App"),
                "name": itm.get("item_name", "Item"),
                "amount": float(itm.get("line_price", 0))
            })

    df_tree = pd.DataFrame(treemap_records)

    if not df_tree.empty and df_tree["amount"].sum() > 0:
        fig_tree = px.treemap(
            df_tree,
            path=["category", "merchant", "name"],
            values="amount",
            color="category",
            color_discrete_sequence=["#c26d3d", "#3b82f6", "#10b981", "#f59e0b", "#8b5cf6", "#ec4899", "#14b8a6"],
            title=""
        )
        fig_tree.update_traces(
            textinfo="label+value",
            hovertemplate="<b>%{label}</b><br>Spend: ₹%{value:,.2f}<extra></extra>"
        )
        fig_tree.update_layout(
            height=540,
            margin=dict(l=10, r=10, t=10, b=10),
            paper_bgcolor="rgba(0,0,0,0)"
        )
        plot_chart(fig_tree)
    else:
        st.markdown("<p style='color:#8c827a;'>No records available for Treemap.</p>", unsafe_allow_html=True)

    st.markdown("</div>", unsafe_allow_html=True)

# ────────────────────────────────────────────────────────────────────────────
# TAB 3: TRANSACTION BOOK (ezBookkeeping Panel 3)
# ────────────────────────────────────────────────────────────────────────────
with tab_ledger:
    st.markdown("""
    <div class="ez-card">
        <div class="ez-card-header">
            <h4 class="ez-card-title">📑 Transaction Book</h4>
            <span class="ez-card-subtitle">Chronological ledger grouped by date</span>
        </div>
    """, unsafe_allow_html=True)

    search_kw = st.text_input("🔍 Search transactions by merchant, description, or amount:", "")

    ledger_df = df_active.copy()
    if search_kw:
        mask = (
            ledger_df["merchant"].astype(str).str.contains(search_kw, case=False, na=False) |
            ledger_df["description"].astype(str).str.contains(search_kw, case=False, na=False) |
            ledger_df["category"].astype(str).str.contains(search_kw, case=False, na=False) |
            ledger_df["amount"].astype(str).str.contains(search_kw, na=False)
        )
        ledger_df = ledger_df[mask]

    if not ledger_df.empty:
        ledger_df = ledger_df.sort_values(by="date", ascending=False)
        current_date = None

        for idx, row in ledger_df.iterrows():
            d_label = row.get("formatted_date", "Date Unknown")
            if d_label != current_date:
                current_date = d_label
                st.markdown(f'<div class="ez-ledger-date-banner">🗓️ {current_date}</div>', unsafe_allow_html=True)

            c_m, c_c, c_p, c_a, c_r = st.columns([3, 2, 2, 2, 2])
            with c_m:
                st.markdown(f"**{row.get('merchant', 'Unknown')}**  \n<span style='font-size:0.8rem; color:#8c827a;'>{row.get('description','')}</span>", unsafe_allow_html=True)
            with c_c:
                st.markdown(f"<span style='background:#f6efe6; color:#9a5124; padding:3px 8px; border-radius:6px; font-size:0.82rem; font-weight:600;'>{row.get('category','General')}</span>", unsafe_allow_html=True)
            with c_p:
                st.markdown(f"<span style='color:#78716c; font-size:0.85rem;'>💳 {row.get('payment_mode','')}</span>", unsafe_allow_html=True)
            with c_a:
                st.markdown(f"<span style='font-size:1.1rem; font-weight:700; color:#c26d3d;'>₹{row.get('amount',0):,.2f}</span>", unsafe_allow_html=True)
            with c_r:
                b_link = str(row.get("bill_link", ""))
                if len(b_link) > 10:
                    st.markdown(f"<a href='{b_link}' target='_blank' style='color:#c26d3d; font-weight:600; text-decoration:none;'>🧾 View Receipt</a>", unsafe_allow_html=True)
                else:
                    st.markdown("<span style='color:#a8a29e; font-size:0.82rem;'>No receipt</span>", unsafe_allow_html=True)
    else:
        st.markdown("<p style='color:#8c827a;'>No transactions match your query.</p>", unsafe_allow_html=True)

    st.markdown("</div>", unsafe_allow_html=True)

# ────────────────────────────────────────────────────────────────────────────
# TAB 4: GROCERY & MICRO-ITEM EXPLORER
# ────────────────────────────────────────────────────────────────────────────
with tab_grocery:
    st.markdown("""
    <div class="ez-card">
        <div class="ez-card-header">
            <h4 class="ez-card-title">🛒 Micro-Item Intelligence & Food Tracking</h4>
            <span class="ez-card-subtitle">Parsed directly from receipt photos (Zepto, Instamart, Blinkit, D-Mart)</span>
        </div>
    """, unsafe_allow_html=True)

    if use_demo_items:
        st.markdown("""
        <div class="ez-callout">
            <b>💡 Interactive Sample Preview Mode Active</b><br>
            Your Google Sheet <code>Bill_Items</code> currently has 0 rows because you haven't uploaded bill photos for your recent approved SMS transactions yet.<br>
            We are demonstrating the live micro-management drilldown below with realistic grocery items (Carrots, Pomegranate, Milk, Eggs) matching your ₹249 & ₹341 orders. As soon as you upload receipt photos to Telegram, real scanned items will automatically appear here!
        </div>
        """, unsafe_allow_html=True)

    col_g_left, col_g_right = st.columns([3, 2])

    with col_g_left:
        st.markdown("##### 🏆 Most Frequent & High-Spend Grocery Items")
        item_agg = df_items_active.groupby("item_name").agg(
            times_ordered=("item_name", "count"),
            total_spent=("line_price", "sum"),
            avg_price=("line_price", "mean")
        ).reset_index().sort_values(by="total_spent", ascending=False).head(12)

        fig_items = px.bar(
            item_agg,
            x="total_spent",
            y="item_name",
            orientation="h",
            color="total_spent",
            color_continuous_scale=[[0, "#fed7aa"], [0.5, "#ea580c"], [1.0, "#9a3412"]],
            labels={"total_spent": "Total Spent (₹)", "item_name": "Item"},
            hover_data={"times_ordered": True, "avg_price": ":.1f"}
        )
        fig_items.update_layout(
            yaxis=dict(autorange="reversed", tickfont=dict(color="#3b3530")),
            xaxis=dict(showgrid=True, gridcolor="#f4eee4", tickprefix="₹", tickfont=dict(color="#6b635b")),
            height=400,
            margin=dict(l=10, r=10, t=10, b=20),
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            coloraxis_showscale=False
        )
        plot_chart(fig_items)

    with col_g_right:
        st.markdown("##### 🥗 Micro-Category Distribution")
        cat_agg = df_items_active.groupby("micro_category")["line_price"].sum().reset_index().sort_values(by="line_price", ascending=False)
        fig_donut = px.pie(
            cat_agg,
            names="micro_category",
            values="line_price",
            hole=0.5,
            color_discrete_sequence=["#c26d3d", "#f59e0b", "#10b981", "#3b82f6", "#8b5cf6", "#ec4899"]
        )
        fig_donut.update_traces(
            textinfo="label+percent",
            hovertemplate="<b>%{label}</b><br>Spend: ₹%{value:,.2f}<extra></extra>"
        )
        fig_donut.update_layout(
            height=400,
            margin=dict(l=10, r=10, t=10, b=10),
            paper_bgcolor="rgba(0,0,0,0)"
        )
        plot_chart(fig_donut)

    st.markdown("<hr style='border:none; border-top:1px dashed #e8e0d2; margin:20px 0;'>", unsafe_allow_html=True)
    st.markdown("##### 🔎 Quick Search Specific Items (e.g., 'Carrot', 'Pomegranate', 'Milk')")

    item_search = st.text_input("Filter items:", "", placeholder="Type 'Carrot', 'Milk', 'Pomegranate'...")
    items_to_display = df_items_active.copy()
    if item_search:
        items_to_display = items_to_display[items_to_display["item_name"].str.contains(item_search, case=False, na=False)]

    if not items_to_display.empty:
        show_dataframe(
            items_to_display[["date", "merchant", "item_name", "micro_category", "quantity", "unit", "line_price"]].sort_values(by="date", ascending=False)
        )
    else:
        st.markdown(f"<p style='color:#8c827a;'>No grocery items matching '{item_search}'.</p>", unsafe_allow_html=True)

    st.markdown("</div>", unsafe_allow_html=True)

# ────────────────────────────────────────────────────────────────────────────
# TAB 5: AI INSIGHTS & QUERY EXPLORER
# ────────────────────────────────────────────────────────────────────────────
with tab_ai_insights:
    render_ai_insights_page()

# ────────────────────────────────────────────────────────────────────────────
# TAB 6: MONTHLY SPREADSHEET MANAGEMENT & ARCHIVAL
# ────────────────────────────────────────────────────────────────────────────
with tab_monthly:
    render_monthly_management_page()
