"""Snowflake access for enterprise Maple tools.

Runtime uses ENTERPRISE_SERVICING_APP_ROLE against ENTERPRISE_SERVICING_DB.
Secondary roles stay disabled. Retail servicing_app sessions are unchanged.
"""

from __future__ import annotations

import json

import snowflake.connector

from servicing_agent.services.snowflake import DatabaseError

ENTERPRISE_CONNECTION_NAME = "servicing_app"
ENTERPRISE_ROLE = "ENTERPRISE_SERVICING_APP_ROLE"
ENTERPRISE_WAREHOUSE = "COMPUTE_WH"
ENTERPRISE_DATABASE = "ENTERPRISE_SERVICING_DB"


def prepare_enterprise_session(
    conn: snowflake.connector.SnowflakeConnection,
) -> snowflake.connector.SnowflakeConnection:
    with conn.cursor() as cur:
        cur.execute("USE SECONDARY ROLES NONE")
        cur.execute("USE ROLE ENTERPRISE_SERVICING_APP_ROLE")
        cur.execute("USE WAREHOUSE COMPUTE_WH")
        cur.execute("USE DATABASE ENTERPRISE_SERVICING_DB")
        cur.execute(
            "SELECT CURRENT_ROLE(), CURRENT_SECONDARY_ROLES(), CURRENT_WAREHOUSE(), CURRENT_DATABASE()"
        )
        row = cur.fetchone()
    if not row:
        raise DatabaseError("Enterprise app session identity could not be verified.")
    role, secondary, warehouse, database = row
    secondary_value = ""
    if secondary:
        try:
            secondary_value = json.loads(secondary).get("value") or ""
        except json.JSONDecodeError:
            secondary_value = str(secondary)
    if role != ENTERPRISE_ROLE or secondary_value:
        raise DatabaseError(
            f"Enterprise app session must use {ENTERPRISE_ROLE} with secondary roles disabled."
        )
    if warehouse != ENTERPRISE_WAREHOUSE:
        raise DatabaseError(f"Enterprise app session is not using {ENTERPRISE_WAREHOUSE}.")
    if database != ENTERPRISE_DATABASE:
        raise DatabaseError(f"Enterprise app session is not using {ENTERPRISE_DATABASE}.")
    return conn


def connect_enterprise() -> snowflake.connector.SnowflakeConnection:
    conn = snowflake.connector.connect(
        connection_name=ENTERPRISE_CONNECTION_NAME,
        role=ENTERPRISE_ROLE,
        warehouse=ENTERPRISE_WAREHOUSE,
        database=ENTERPRISE_DATABASE,
        secondary_roles="NONE",
    )
    try:
        return prepare_enterprise_session(conn)
    except Exception:
        conn.close()
        raise
