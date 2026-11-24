"""
Database & SQL Studio API Router
Provides table introspection, paginated row browsing, dynamic record insertion,
inline updating, record deletion, and interactive SQL execution.
"""

import time
import uuid
import sqlite3
from datetime import datetime
from typing import Dict, Any, List, Optional
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from backend.core.config import settings
from database.connection import get_db_session

router = APIRouter(prefix="/database", tags=["Database & SQL Studio"])

class RawQueryRequest(BaseModel):
    query: str

class RecordData(BaseModel):
    data: Dict[str, Any]

def _get_table_info(conn: sqlite3.Connection, table_name: str) -> List[Dict[str, Any]]:
    cur = conn.cursor()
    cur.execute(f"PRAGMA table_info('{table_name}');")
    cols = []
    for row in cur.fetchall():
        cols.append({
            "cid": row["cid"],
            "name": row["name"],
            "type": row["type"] or "TEXT",
            "notnull": bool(row["notnull"]),
            "dflt_value": row["dflt_value"],
            "pk": bool(row["pk"])
        })
    return cols

def _get_primary_key(cols: List[Dict[str, Any]]) -> Optional[str]:
    for c in cols:
        if c["pk"]:
            return c["name"]
    return None

def _get_all_tables(conn: sqlite3.Connection) -> List[str]:
    cur = conn.cursor()
    cur.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name;"
    )
    return [r[0] for r in cur.fetchall()]

@router.get("/tables")
def list_tables():
    """Lists all SQLite tables with row counts and schema information."""
    with get_db_session(settings.DB_PATH) as conn:
        tables = _get_all_tables(conn)
        result = []
        cur = conn.cursor()
        for t in tables:
            cols = _get_table_info(conn, t)
            pk = _get_primary_key(cols)
            cur.execute(f"SELECT COUNT(*) FROM '{t}';")
            count = cur.fetchone()[0]
            result.append({
                "name": t,
                "row_count": count,
                "primary_key": pk,
                "columns": cols
            })
        return {"tables": result}

@router.get("/tables/{table_name}")
def get_table_records(
    table_name: str,
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    search: Optional[str] = Query(None),
    sort_by: Optional[str] = Query(None),
    sort_order: str = Query("desc", pattern="^(asc|desc|ASC|DESC)$")
):
    """Returns paginated records from the specified table with optional search and sorting."""
    with get_db_session(settings.DB_PATH) as conn:
        tables = _get_all_tables(conn)
        if table_name not in tables:
            raise HTTPException(status_code=404, detail=f"Table '{table_name}' does not exist.")

        cols = _get_table_info(conn, table_name)
        pk = _get_primary_key(cols)
        col_names = [c["name"] for c in cols]

        cur = conn.cursor()
        where_clauses = []
        params: List[Any] = []

        if search and search.strip():
            term = f"%{search.strip()}%"
            or_conditions = []
            for col in cols:
                # Search textual and integer columns
                or_conditions.append(f"CAST(\"{col['name']}\" AS TEXT) LIKE ?")
                params.append(term)
            where_clauses.append(f"({' OR '.join(or_conditions)})")

        where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

        # Total count
        count_sql = f"SELECT COUNT(*) FROM \"{table_name}\" {where_sql};"
        cur.execute(count_sql, params)
        total = cur.fetchone()[0]

        # Sorting
        order_col = sort_by if sort_by in col_names else (pk or col_names[0])
        order_dir = "ASC" if sort_order.lower() == "asc" else "DESC"

        # Paginated rows
        offset = (page - 1) * page_size
        query_sql = f"""
            SELECT * FROM \"{table_name}\"
            {where_sql}
            ORDER BY \"{order_col}\" {order_dir}
            LIMIT ? OFFSET ?;
        """
        query_params = params + [page_size, offset]
        cur.execute(query_sql, query_params)
        raw_rows = cur.fetchall()

        rows = [dict(r) for r in raw_rows]
        return {
            "table": table_name,
            "columns": cols,
            "primary_key": pk,
            "rows": rows,
            "total": total,
            "page": page,
            "page_size": page_size
        }

@router.post("/tables/{table_name}")
def insert_record(table_name: str, payload: RecordData):
    """Inserts a new record into the specified table."""
    with get_db_session(settings.DB_PATH) as conn:
        tables = _get_all_tables(conn)
        if table_name not in tables:
            raise HTTPException(status_code=404, detail=f"Table '{table_name}' does not exist.")

        cols = _get_table_info(conn, table_name)
        valid_cols = {c["name"] for c in cols}

        # Filter out fields that don't belong to the table
        insert_data = {k: v for k, v in payload.data.items() if k in valid_cols and v is not None and v != ""}
        
        # Auto-generate PK identifiers if missing
        if table_name == "transactions" and ("txn_id" not in insert_data or not insert_data["txn_id"]):
            insert_data["txn_id"] = f"txn_{uuid.uuid4().hex[:12]}"
        elif table_name == "bill_items" and ("item_id" not in insert_data or not insert_data["item_id"]):
            insert_data["item_id"] = f"item_{uuid.uuid4().hex[:12]}"

        # Auto-populate timestamp columns if applicable and not explicitly provided
        now_iso = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if "created_at" in valid_cols and "created_at" not in insert_data:
            insert_data["created_at"] = now_iso
        if "updated_at" in valid_cols and "updated_at" not in insert_data:
            insert_data["updated_at"] = now_iso

        if not insert_data:
            raise HTTPException(status_code=400, detail="No valid column data provided for insert.")

        col_keys = list(insert_data.keys())
        col_list = ", ".join([f'"{k}"' for k in col_keys])
        placeholders = ", ".join(["?"] * len(col_keys))
        values = [insert_data[k] for k in col_keys]

        sql = f"INSERT INTO \"{table_name}\" ({col_list}) VALUES ({placeholders});"
        cur = conn.cursor()
        try:
            cur.execute(sql, values)
            conn.commit()
            last_id = cur.lastrowid or insert_data.get("txn_id") or insert_data.get("item_id")
            return {"ok": True, "message": "Record inserted successfully", "inserted_id": last_id}
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Database insert error: {str(e)}")

@router.put("/tables/{table_name}/{record_id}")
def update_record(table_name: str, record_id: str, payload: RecordData):
    """Updates an existing record identified by its primary key."""
    with get_db_session(settings.DB_PATH) as conn:
        tables = _get_all_tables(conn)
        if table_name not in tables:
            raise HTTPException(status_code=404, detail=f"Table '{table_name}' does not exist.")

        cols = _get_table_info(conn, table_name)
        pk = _get_primary_key(cols)
        if not pk:
            raise HTTPException(status_code=400, detail=f"Table '{table_name}' has no defined primary key.")

        valid_cols = {c["name"] for c in cols if c["name"] != pk}
        update_data = {k: v for k, v in payload.data.items() if k in valid_cols}
        if "updated_at" in valid_cols and "updated_at" not in update_data:
            update_data["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        if not update_data:
            raise HTTPException(status_code=400, detail="No updatable columns provided.")

        set_clause = ", ".join([f'"{k}" = ?' for k in update_data.keys()])
        values = list(update_data.values()) + [record_id]

        sql = f"UPDATE \"{table_name}\" SET {set_clause} WHERE \"{pk}\" = ?;"
        cur = conn.cursor()
        try:
            cur.execute(sql, values)
            conn.commit()
            if cur.rowcount == 0:
                raise HTTPException(status_code=404, detail=f"Record with {pk}='{record_id}' not found.")
            return {"ok": True, "message": "Record updated successfully", "updated_id": record_id}
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Database update error: {str(e)}")

@router.delete("/tables/{table_name}/{record_id}")
def delete_record(table_name: str, record_id: str):
    """Deletes a record from the specified table identified by its primary key."""
    with get_db_session(settings.DB_PATH) as conn:
        tables = _get_all_tables(conn)
        if table_name not in tables:
            raise HTTPException(status_code=404, detail=f"Table '{table_name}' does not exist.")

        cols = _get_table_info(conn, table_name)
        pk = _get_primary_key(cols)
        if not pk:
            raise HTTPException(status_code=400, detail=f"Table '{table_name}' has no defined primary key.")

        sql = f"DELETE FROM \"{table_name}\" WHERE \"{pk}\" = ?;"
        cur = conn.cursor()
        try:
            cur.execute(sql, [record_id])
            conn.commit()
            if cur.rowcount == 0:
                raise HTTPException(status_code=404, detail=f"Record with {pk}='{record_id}' not found.")
            return {"ok": True, "message": "Record deleted successfully", "deleted_id": record_id}
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Database delete error: {str(e)}")

@router.post("/query")
def execute_sql_query(payload: RawQueryRequest):
    """Executes an interactive SQL query and returns tabular results or mutation metadata."""
    query_str = payload.query.strip()
    if not query_str:
        raise HTTPException(status_code=400, detail="Query cannot be empty.")

    t0 = time.perf_counter()
    with get_db_session(settings.DB_PATH) as conn:
        cur = conn.cursor()
        try:
            cur.execute(query_str)
            elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)

            if cur.description:
                columns = [d[0] for d in cur.description]
                raw_rows = cur.fetchall()
                rows = []
                for r in raw_rows:
                    row_dict = {}
                    for idx, col_name in enumerate(columns):
                        val = r[idx]
                        if isinstance(val, (bytes, bytearray)):
                            val = f"<blob {len(val)} bytes>"
                        row_dict[col_name] = val
                    rows.append(row_dict)

                return {
                    "ok": True,
                    "type": "SELECT",
                    "columns": columns,
                    "rows": rows,
                    "count": len(rows),
                    "elapsed_ms": elapsed_ms
                }
            else:
                conn.commit()
                return {
                    "ok": True,
                    "type": "MUTATION",
                    "rows_affected": cur.rowcount,
                    "elapsed_ms": elapsed_ms
                }
        except Exception as e:
            raise HTTPException(status_code=400, detail=str(e))
