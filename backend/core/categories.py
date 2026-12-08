"""
Unified Category Master Authority.

Establishes ONE authoritative, user-managed category model shared across
transactions, receipt line items, products, AI extraction, budgets, and analytics.
"""

from __future__ import annotations

import re
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import text
from sqlalchemy.orm import Session

DEFAULT_CATEGORIES: Tuple[str, ...] = (
    "Food",
    "Groceries",
    "Travel",
    "Utilities",
    "Shopping",
    "Health",
    "Entertainment",
    "Bills & Subscriptions",
    "Personal / Family",
    "Misc",
)

SYSTEM_CATEGORY_SPECS: Tuple[Tuple[str, str], ...] = (
    ("cat_food", "Food"),
    ("cat_groceries", "Groceries"),
    ("cat_travel", "Travel"),
    ("cat_utilities", "Utilities"),
    ("cat_shopping", "Shopping"),
    ("cat_health", "Health"),
    ("cat_entertainment", "Entertainment"),
    ("cat_bills_subscriptions", "Bills & Subscriptions"),
    ("cat_personal_family", "Personal / Family"),
    ("cat_misc", "Misc"),
)

_NON_SPEND_MARKERS = frozenset({
    "ignore", "ignored", "non-spend", "non spend", "non_spend",
    "not a spend", "not a spend / transfer",
    "transfer", "self transfer", "self-transfer", "internal transfer",
    "own account transfer", "cc payment", "cc bill payment",
    "credit card payment", "credit card bill payment", "bill payment",
    "refund", "credit", "cashback", "reversal", "income", "salary",
})


def normalize_category_name(value: Optional[str]) -> str:
    """Normalize category name for duplicate detection and case-insensitive matching."""
    return re.sub(r"\s+", " ", str(value or "").strip()).lower()


def clean_category_display_name(value: Optional[str]) -> str:
    """Trim redundant internal/surrounding whitespace while preserving casing."""
    return re.sub(r"\s+", " ", str(value or "").strip())


def make_category_id(name: str) -> str:
    """Generate a deterministic-prefix readable unique ID for custom categories."""
    slug = re.sub(r"[^a-z0-9]+", "_", normalize_category_name(name)).strip("_")[:24]
    suffix = uuid.uuid4().hex[:6]
    return f"cat_{slug}_{suffix}" if slug else f"cat_{uuid.uuid4().hex[:10]}"


def is_non_spend_category_marker(val: Optional[str]) -> bool:
    """Return True when a string explicitly represents a non-spend marker rather than an expense category."""
    if not val:
        return False
    return normalize_category_name(val) in _NON_SPEND_MARKERS


def _default_category_records() -> List[Dict[str, Any]]:
    now_iso = datetime.now(timezone.utc).isoformat()
    return [
        {
            "category_id": cid,
            "category_name": cname,
            "normalized_name": normalize_category_name(cname),
            "is_system": True,
            "is_active": True,
            "created_at": now_iso,
            "updated_at": now_iso,
        }
        for cid, cname in SYSTEM_CATEGORY_SPECS
    ]


def seed_default_categories_sqlite(conn: sqlite3.Connection) -> None:
    """Idempotently seed the 10 initial system categories into an open sqlite3 connection."""
    now_iso = datetime.now(timezone.utc).isoformat()
    cur = conn.cursor()
    for cid, cname in SYSTEM_CATEGORY_SPECS:
        norm = normalize_category_name(cname)
        cur.execute(
            """
            INSERT OR IGNORE INTO categories
                (category_id, category_name, normalized_name, is_system, is_active, created_at, updated_at)
            VALUES (?, ?, ?, 1, 1, ?, ?);
            """,
            (cid, cname, norm, now_iso, now_iso),
        )


def _fetch_categories_sqlite(conn: sqlite3.Connection, active_only: bool) -> List[Dict[str, Any]]:
    cur = conn.cursor()
    tbl = cur.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='categories'"
    ).fetchone()
    if not tbl:
        return _default_category_records()
    query = (
        "SELECT category_id, category_name, normalized_name, is_system, is_active, created_at, updated_at "
        "FROM categories"
    )
    if active_only:
        query += " WHERE is_active = 1"
    query += " ORDER BY is_system DESC, category_name ASC"
    rows = cur.execute(query).fetchall()
    if not rows and active_only:
        all_rows = cur.execute("SELECT COUNT(*) FROM categories").fetchone()[0]
        if all_rows == 0:
            seed_default_categories_sqlite(conn)
            conn.commit()
            rows = cur.execute(query).fetchall()
    return [
        {
            "category_id": r[0],
            "category_name": r[1],
            "normalized_name": r[2],
            "is_system": bool(r[3]),
            "is_active": bool(r[4]),
            "created_at": r[5],
            "updated_at": r[6],
        }
        for r in rows
    ]


def _fetch_categories_sa(db: Session, active_only: bool) -> List[Dict[str, Any]]:
    try:
        sql = (
            "SELECT category_id, category_name, normalized_name, is_system, is_active, created_at, updated_at "
            "FROM categories "
        )
        if active_only:
            sql += "WHERE is_active = 1 "
        sql += "ORDER BY is_system DESC, category_name ASC"
        rows = db.execute(text(sql)).fetchall()
        if not rows and active_only:
            cnt = db.execute(text("SELECT COUNT(*) FROM categories")).scalar() or 0
            if cnt == 0:
                now_iso = datetime.now(timezone.utc).isoformat()
                for cid, cname in SYSTEM_CATEGORY_SPECS:
                    db.execute(
                        text(
                            "INSERT OR IGNORE INTO categories "
                            "(category_id, category_name, normalized_name, is_system, is_active, created_at, updated_at) "
                            "VALUES (:cid, :cname, :norm, 1, 1, :ts, :ts)"
                        ),
                        {
                            "cid": cid,
                            "cname": cname,
                            "norm": normalize_category_name(cname),
                            "ts": now_iso,
                        },
                    )
                db.commit()
                rows = db.execute(text(sql)).fetchall()
        return [
            {
                "category_id": r[0],
                "category_name": r[1],
                "normalized_name": r[2],
                "is_system": bool(r[3]),
                "is_active": bool(r[4]),
                "created_at": r[5],
                "updated_at": r[6],
            }
            for r in rows
        ]
    except Exception:
        return _default_category_records()


def list_categories_from_db(
    db_or_conn: Optional[Any] = None,
    active_only: bool = True,
) -> List[Dict[str, Any]]:
    """Return authoritative category records from SQLAlchemy Session, sqlite3 Connection, or configured DB."""
    if isinstance(db_or_conn, Session):
        return _fetch_categories_sa(db_or_conn, active_only=active_only)
    if isinstance(db_or_conn, sqlite3.Connection):
        return _fetch_categories_sqlite(db_or_conn, active_only=active_only)

    try:
        from backend.core.config import settings
        db_path = settings.DB_PATH
        if db_path and db_path != ":memory:":
            conn = sqlite3.connect(db_path)
            try:
                return _fetch_categories_sqlite(conn, active_only=active_only)
            finally:
                conn.close()
    except Exception:
        pass
    return _default_category_records()


def get_active_categories(db_or_conn: Optional[Any] = None) -> List[str]:
    """Return the list of currently active category display names."""
    return [c["category_name"] for c in list_categories_from_db(db_or_conn, active_only=True)]


def get_all_categories(db_or_conn: Optional[Any] = None) -> List[str]:
    """Return all category display names (active and inactive) for historical reporting."""
    return [c["category_name"] for c in list_categories_from_db(db_or_conn, active_only=False)]


def get_transaction_categories(db_or_conn: Optional[Any] = None) -> List[str]:
    """Backward-compatible helper returning active unified categories."""
    return get_active_categories(db_or_conn)


def resolve_category_record(
    name_or_id: Optional[str],
    db_or_conn: Optional[Any] = None,
    active_only: bool = False,
) -> Optional[Dict[str, Any]]:
    """Look up a category record by exact category_id or normalized name."""
    raw = str(name_or_id or "").strip()
    if not raw:
        return None
    norm = normalize_category_name(raw)
    records = list_categories_from_db(db_or_conn, active_only=active_only)
    for rec in records:
        if rec["category_id"] == raw or rec["normalized_name"] == norm:
            return rec
    return None


def validate_category_strict(
    category_name: Optional[str],
    db_or_conn: Optional[Any] = None,
    allow_inactive: bool = False,
) -> str:
    """
    Strictly validate a user-supplied category against the authoritative category table.
    Raises ValueError if empty or unrecognized.
    """
    raw = clean_category_display_name(category_name)
    if not raw:
        raise ValueError("Category cannot be empty.")
    rec = resolve_category_record(raw, db_or_conn=db_or_conn, active_only=not allow_inactive)
    if not rec:
        if not allow_inactive and resolve_category_record(raw, db_or_conn=db_or_conn, active_only=True) is None:
            inactive_rec = resolve_category_record(raw, db_or_conn=db_or_conn, active_only=False)
            if inactive_rec:
                raise ValueError(
                    f"Category '{inactive_rec['category_name']}' is inactive and cannot be used for new classifications."
                )
        active = get_active_categories(db_or_conn)
        raise ValueError(
            f"Invalid category '{category_name}'. Active categories are: {', '.join(active)}"
        )
    return rec["category_name"]


def resolve_ai_category(
    raw_category: Optional[str],
    db_or_conn: Optional[Any] = None,
    fallback: str = "Misc",
) -> Tuple[str, bool]:
    """
    Resolve an AI-produced category strictly to an active category.
    Never creates categories automatically.
    Returns (resolved_category_name, used_fallback).
    """
    active_records = list_categories_from_db(db_or_conn, active_only=True)
    fallback_rec = None
    norm_fb = normalize_category_name(fallback)
    for r in active_records:
        if r["normalized_name"] == norm_fb:
            fallback_rec = r
            break
    safe_fallback = fallback_rec["category_name"] if fallback_rec else (
        active_records[-1]["category_name"] if active_records else "Misc"
    )

    if not raw_category or not str(raw_category).strip():
        return safe_fallback, True

    norm = normalize_category_name(raw_category)
    for r in active_records:
        if r["normalized_name"] == norm or r["category_id"] == str(raw_category).strip():
            return r["category_name"], False

    return safe_fallback, True
