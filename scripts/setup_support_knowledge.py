"""Create empty SUPPORT and retail knowledge objects after review.

This script refuses application and MCP roles. It does not load candidate
content and does not create SEARCH.RETAIL_POLICY_SEARCH.
"""

from __future__ import annotations

import argparse
import json
from typing import Any

import snowflake.connector

from retail_olist import DATABASE, FORBIDDEN_RUNTIME_ROLES, SQL_DIR, WAREHOUSE, split_sql

SETUP_FILES = (
    "10_support_setup.sql",
    "11_retail_knowledge_setup.sql",
    "13_support_app_grants.sql",
)


def fetch_value(cur: Any, sql: str) -> object:
    cur.execute(sql)
    row = cur.fetchone()
    return None if row is None else row[0]


def require_setup_session(
    cur: snowflake.connector.cursor.SnowflakeCursor, reviewed_setup: bool
) -> str:
    role = str(fetch_value(cur, "SELECT CURRENT_ROLE()"))
    if role in FORBIDDEN_RUNTIME_ROLES:
        raise SystemExit(f"Support setup cannot run as {role}.")
    if role == "ACCOUNTADMIN" and not reviewed_setup:
        raise SystemExit(
            "ACCOUNTADMIN setup requires --reviewed-setup after manual review. "
            "Do not use this connection for application runtime."
        )
    cur.execute("USE SECONDARY ROLES NONE")
    cur.execute(f"USE WAREHOUSE {WAREHOUSE}")
    cur.execute(f"USE DATABASE {DATABASE}")
    return role


def run_sql_file(cur: Any, name: str) -> None:
    for statement in split_sql((SQL_DIR / name).read_text(encoding="utf-8")):
        cur.execute(statement)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--connection",
        required=True,
        help="Named Snowflake setup connection. Do not use servicing_app.",
    )
    parser.add_argument(
        "--reviewed-setup",
        action="store_true",
        help="Required when the setup connection uses ACCOUNTADMIN.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.connection == "servicing_app":
        raise SystemExit("Support setup cannot use the servicing_app connection.")
    conn = snowflake.connector.connect(connection_name=args.connection)
    try:
        with conn.cursor() as cur:
            role = require_setup_session(cur, args.reviewed_setup)
            for name in SETUP_FILES:
                run_sql_file(cur, name)
            counts = {
                "tickets": fetch_value(cur, "SELECT COUNT(*) FROM SUPPORT.TICKETS"),
                "ticket_events": fetch_value(cur, "SELECT COUNT(*) FROM SUPPORT.TICKET_EVENTS"),
                "transcripts": fetch_value(cur, "SELECT COUNT(*) FROM SUPPORT.TRANSCRIPTS"),
                "case_notes": fetch_value(cur, "SELECT COUNT(*) FROM SUPPORT.CASE_NOTES"),
                "policy_documents": fetch_value(
                    cur, "SELECT COUNT(*) FROM SEARCH.RETAIL_POLICY_DOCUMENTS"
                ),
                "public_corpus": fetch_value(
                    cur, "SELECT COUNT(*) FROM SEARCH.RETAIL_PUBLIC_CORPUS"
                ),
            }
    finally:
        conn.close()
    print(
        json.dumps(
            {
                "ok": True,
                "role": role,
                "created_search_service": False,
                "counts": counts,
            },
            indent=2,
            default=str,
        )
    )


if __name__ == "__main__":
    main()
