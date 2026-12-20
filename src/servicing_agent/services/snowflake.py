"""Shared Snowflake query helpers.

Runtime identity is enforced by the enterprise session helper. Queries are
parameterized. Customer identity comes from the session, never from SQL text.
"""

from __future__ import annotations

from typing import Any

import snowflake.connector


class DatabaseError(RuntimeError):
    """Raised when the application database session is unavailable or mis-scoped."""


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
