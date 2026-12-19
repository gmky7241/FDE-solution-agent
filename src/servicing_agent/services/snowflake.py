"""Snowflake access for the servicing app.

Runtime always uses the named servicing_app connection and SERVICING_APP_ROLE.
Queries are parameterized. Customer identity comes from the session, never from SQL text.
"""

from __future__ import annotations

import json
from typing import Any

import snowflake.connector

from servicing_agent.config import CONNECTION_NAME, EXPECTED_ROLE, EXPECTED_WAREHOUSE


class DatabaseError(RuntimeError):
    """Raised when the application database session is unavailable or mis-scoped."""


def prepare_session(
    conn: snowflake.connector.SnowflakeConnection,
) -> snowflake.connector.SnowflakeConnection:
    with conn.cursor() as cur:
        cur.execute("USE SECONDARY ROLES NONE")
        cur.execute("SELECT CURRENT_ROLE(), CURRENT_SECONDARY_ROLES(), CURRENT_WAREHOUSE()")
        row = cur.fetchone()
    if not row:
        raise DatabaseError("App session identity could not be verified.")
    role, secondary, warehouse = row
    secondary_value = ""
    if secondary:
        try:
            secondary_value = json.loads(secondary).get("value") or ""
        except json.JSONDecodeError:
            secondary_value = str(secondary)
    if role != EXPECTED_ROLE or secondary_value:
        raise DatabaseError(f"App session must use {EXPECTED_ROLE} with secondary roles disabled.")
    if warehouse != EXPECTED_WAREHOUSE:
        raise DatabaseError(f"App session is not using {EXPECTED_WAREHOUSE}.")
    return conn


def connect() -> snowflake.connector.SnowflakeConnection:
    conn = snowflake.connector.connect(connection_name=CONNECTION_NAME)
    try:
        return prepare_session(conn)
    except Exception:
        conn.close()
        raise


def bind_sql(sql: str) -> str:
    """Rewrite pyformat markers when Streamlit forces qmark binding."""
    if snowflake.connector.paramstyle == "qmark":
        return sql.replace("%s", "?")
    return sql


def fetch_all(
    conn: Any, sql: str, params: tuple[Any, ...] | list[Any] | None = None
) -> list[dict[str, Any]]:
    with conn.cursor(snowflake.connector.DictCursor) as cur:
        cur.execute(bind_sql(sql), params or ())
        rows = cur.fetchall()
    return [{str(k).lower(): v for k, v in row.items()} for row in rows]


def fetch_one(
    conn: Any, sql: str, params: tuple[Any, ...] | list[Any] | None = None
) -> dict[str, Any] | None:
    rows = fetch_all(conn, sql, params)
    return rows[0] if rows else None


def fetch_value(conn: Any, sql: str, params: tuple[Any, ...] | list[Any] | None = None) -> Any:
    with conn.cursor() as cur:
        cur.execute(bind_sql(sql), params or ())
        row = cur.fetchone()
    return None if row is None else row[0]


def execute(conn: Any, sql: str, params: tuple[Any, ...] | list[Any] | None = None) -> None:
    with conn.cursor() as cur:
        cur.execute(bind_sql(sql), params or ())
