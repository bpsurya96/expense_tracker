"""
Date and Timezone Helper
Provides IST (Asia/Kolkata) timezone-aware date calculations and temporal intent parsing.
Ensures correct calendar filtering for 'today', 'yesterday', 'this week', and 'this month'.
"""

import re
from datetime import datetime, date, timedelta
from typing import Tuple, Dict, Any, Optional
from zoneinfo import ZoneInfo

APP_TIMEZONE = ZoneInfo("Asia/Kolkata")

def get_ist_now() -> datetime:
    """Returns current datetime in Asia/Kolkata."""
    return datetime.now(APP_TIMEZONE)

def get_ist_today() -> str:
    """Returns current date in Asia/Kolkata as 'YYYY-MM-DD'."""
    return get_ist_now().strftime("%Y-%m-%d")

def get_ist_yesterday() -> str:
    """Returns yesterday's date in Asia/Kolkata as 'YYYY-MM-DD'."""
    return (get_ist_now() - timedelta(days=1)).strftime("%Y-%m-%d")

def get_ist_this_week_range() -> Tuple[str, str]:
    """Returns (start_date, end_date) for current week (Monday to Sunday) in IST."""
    now = get_ist_now()
    start = now - timedelta(days=now.weekday())
    end = start + timedelta(days=6)
    return start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d")

def get_ist_this_month() -> str:
    """Returns current month in Asia/Kolkata as 'YYYY-MM'."""
    return get_ist_now().strftime("%Y-%m")

def get_ist_last_month() -> str:
    """Returns previous month in Asia/Kolkata as 'YYYY-MM'."""
    now = get_ist_now()
    first_of_this_month = now.replace(day=1)
    last_day_of_prev_month = first_of_this_month - timedelta(days=1)
    return last_day_of_prev_month.strftime("%Y-%m")

def parse_temporal_intent(question: str) -> Optional[Dict[str, Any]]:
    """
    Parses temporal references from a natural language question in Asia/Kolkata context.
    Returns structured date filter specifications or None.
    """
    q_lower = question.lower()

    if re.search(r"\btoday\b", q_lower):
        dt = get_ist_today()
        return {
            "type": "exact_date",
            "date": dt,
            "label": f"today ({dt})"
        }

    if re.search(r"\byesterday\b", q_lower):
        dt = get_ist_yesterday()
        return {
            "type": "exact_date",
            "date": dt,
            "label": f"yesterday ({dt})"
        }

    if re.search(r"\bthis\s+week\b", q_lower):
        start_d, end_d = get_ist_this_week_range()
        return {
            "type": "date_range",
            "start": start_d,
            "end": end_d,
            "label": f"this week ({start_d} to {end_d})"
        }

    if re.search(r"\bthis\s+month\b|\bcurrent\s+month\b", q_lower):
        m = get_ist_this_month()
        return {
            "type": "month",
            "month_key": m,
            "label": f"this month ({m})"
        }

    if re.search(r"\blast\s+month\b|\bprevious\s+month\b", q_lower):
        m = get_ist_last_month()
        return {
            "type": "month",
            "month_key": m,
            "label": f"last month ({m})"
        }

    # Month names check
    months = {
        "january": "01", "jan": "01", "february": "02", "feb": "02",
        "march": "03", "mar": "03", "april": "04", "apr": "04",
        "may": "05", "june": "06", "jun": "06", "july": "07", "jul": "07",
        "august": "08", "aug": "08", "september": "09", "sep": "09", "sept": "09",
        "october": "10", "oct": "10", "november": "11", "nov": "11",
        "december": "12", "dec": "12"
    }
    current_year = get_ist_now().strftime("%Y")
    for m_name, m_num in months.items():
        if re.search(rf"\b(?:in\s+)?{m_name}\b", q_lower):
            m_key = f"{current_year}-{m_num}"
            return {
                "type": "month",
                "month_key": m_key,
                "label": f"{m_name.capitalize()} {current_year}"
            }

    return None

def build_sql_date_filter(
    temporal_spec: Optional[Dict[str, Any]],
    date_col: str = "COALESCE(transaction_date, SUBSTR(sms_timestamp, 1, 10))"
) -> Tuple[str, Dict[str, Any]]:
    """
    Builds a parameterized SQL condition from temporal specifications.
    Handles ISO formats, standard dates, and missing date parts gracefully.
    """
    if not temporal_spec:
        return "1=1", {}

    stype = temporal_spec.get("type")
    params: Dict[str, Any] = {}

    if stype == "exact_date":
        exact_d = temporal_spec["date"]
        params["exact_date"] = exact_d
        clause = f"{date_col} = :exact_date"
        return clause, params

    if stype == "date_range":
        params["start_date"] = temporal_spec["start"]
        params["end_date"] = temporal_spec["end"]
        clause = f"{date_col} BETWEEN :start_date AND :end_date"
        return clause, params

    if stype == "month":
        month_k = temporal_spec["month_key"]
        params["month_prefix"] = f"{month_k}%"
        clause = f"{date_col} LIKE :month_prefix"
        return clause, params

    return "1=1", {}
