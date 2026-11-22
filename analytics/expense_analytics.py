"""
Expense Analytics Module
Loads and structures historical financial data directly from SQLite for Streamlit.
Provides instant, offline-first data querying and aggregation.
"""

import pandas as pd
from typing import Tuple
from database.connection import get_db_connection, DB_PATH

def load_analytics_data(db_path: str = DB_PATH) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """
    Load and normalize historical transactions and receipt line items directly from SQLite.
    Returns (df_exp, df_items).
    """
    conn = get_db_connection(db_path)
    try:
        # 1. Approved Expenses
        query_exp = """
            SELECT
                txn_id,
                COALESCE(transaction_date, SUBSTR(sms_timestamp, 1, 10)) as date,
                COALESCE(final_amount, sms_amount, 0) as amount,
                COALESCE(payment_mode, 'UPI') as payment_mode,
                COALESCE(merchant, 'Unknown') as merchant,
                COALESCE(category, 'Misc') as category,
                COALESCE(description, user_note, '') as description,
                COALESCE(bill_link, '') as bill_link,
                approved_at
            FROM transactions
            WHERE status = 'APPROVED' AND is_spend = 1
            ORDER BY COALESCE(transaction_date, SUBSTR(sms_timestamp, 1, 10)) DESC
        """
        df_exp = pd.read_sql_query(query_exp, conn)

        if not df_exp.empty:
            df_exp.columns = [str(c).strip().lower() for c in df_exp.columns]
            df_exp["amount"] = pd.to_numeric(df_exp["amount"].astype(str).str.replace(",", ""), errors="coerce").fillna(0)
            df_exp["date"] = pd.to_datetime(df_exp["date"], errors="coerce")
            df_exp["year"] = df_exp["date"].dt.year.astype(str)
            df_exp["month"] = df_exp["date"].dt.strftime("%Y-%m")
            df_exp["month_name"] = df_exp["date"].dt.strftime("%B %Y")
            df_exp["week"] = "W" + df_exp["date"].dt.isocalendar().week.astype(str).str.zfill(2) + "-" + df_exp["date"].dt.year.astype(str)
            df_exp["day"] = df_exp["date"].dt.day
            df_exp["day_name"] = df_exp["date"].dt.strftime("%A")
            df_exp["formatted_date"] = df_exp["date"].dt.strftime("%B %d, %Y (%A)")

        # 2. Bill Items (from receipt photos)
        query_items = """
            SELECT
                bi.item_id,
                bi.txn_id,
                COALESCE(t.transaction_date, SUBSTR(bi.created_at, 1, 10)) as date,
                COALESCE(t.merchant, 'Unknown') as merchant,
                bi.item_name,
                COALESCE(bi.micro_category, 'Misc') as micro_category,
                bi.quantity,
                bi.unit,
                bi.line_price,
                COALESCE(bi.bill_link, t.bill_link, '') as bill_link,
                bi.created_at
            FROM bill_items bi
            LEFT JOIN transactions t ON bi.txn_id = t.txn_id
            ORDER BY COALESCE(t.transaction_date, SUBSTR(bi.created_at, 1, 10)) DESC
        """
        df_items = pd.read_sql_query(query_items, conn)

        if not df_items.empty:
            df_items.columns = [str(c).strip().lower() for c in df_items.columns]
            df_items["line_price"] = pd.to_numeric(df_items["line_price"].astype(str).str.replace(",", ""), errors="coerce").fillna(0)
            df_items["quantity"] = pd.to_numeric(df_items["quantity"], errors="coerce").fillna(1.0)
            df_items["date"] = pd.to_datetime(df_items["date"], errors="coerce")
            df_items["year"] = df_items["date"].dt.year.astype(str)
            df_items["month"] = df_items["date"].dt.strftime("%Y-%m")

        return df_exp, df_items
    finally:
        conn.close()

def get_sample_grocery_items() -> pd.DataFrame:
    """Generates realistic line items matching approved grocery transactions for instant drilldown."""
    today_dt = pd.to_datetime("2026-11-22")
    return pd.DataFrame([
        {"date": today_dt, "merchant": "Zepto", "item_name": "Fresh Carrot (500g)", "micro_category": "Vegetables", "quantity": 1, "unit": "pack", "line_price": 35.0, "year": "2026", "month": "2026-11"},
        {"date": today_dt, "merchant": "Zepto", "item_name": "Pomegranate / Anar (1kg)", "micro_category": "Fruits", "quantity": 1, "unit": "kg", "line_price": 140.0, "year": "2026", "month": "2026-11"},
        {"date": today_dt, "merchant": "Zepto", "item_name": "Coriander / Kothmir", "micro_category": "Vegetables", "quantity": 1, "unit": "bunch", "line_price": 14.0, "year": "2026", "month": "2026-11"},
        {"date": today_dt, "merchant": "Zepto", "item_name": "Handling & Delivery", "micro_category": "Fees", "quantity": 1, "unit": "fee", "line_price": 28.0, "year": "2026", "month": "2026-11"},
        {"date": today_dt, "merchant": "Blinkit", "item_name": "Amul Taaza Toned Milk (1L)", "micro_category": "Dairy", "quantity": 2, "unit": "pcs", "line_price": 72.0, "year": "2026", "month": "2026-11"},
        {"date": today_dt, "merchant": "Blinkit", "item_name": "Modern Brown Bread (400g)", "micro_category": "Bakery", "quantity": 1, "unit": "pcs", "line_price": 45.0, "year": "2026", "month": "2026-11"},
        {"date": today_dt, "merchant": "Blinkit", "item_name": "Lay's India's Magic Masala", "micro_category": "Snacks", "quantity": 2, "unit": "pcs", "line_price": 40.0, "year": "2026", "month": "2026-11"}
    ])
