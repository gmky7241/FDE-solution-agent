"""Apply the reviewed Maple knowledge allowlist view.

Does not create a Cortex Search service or mark articles reviewed.
"""

from __future__ import annotations

import argparse

import snowflake.connector

from enterprise_maple import DATABASE, SQL_DIR, WAREHOUSE, split_sql


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--connection", default="servicing_setup")
    parser.add_argument("--reviewed-setup", action="store_true")
    args = parser.parse_args()
    if not args.reviewed_setup:
        raise SystemExit("Knowledge allowlist setup requires --reviewed-setup.")
    with snowflake.connector.connect(connection_name=args.connection) as conn:
        cur = conn.cursor()
        if cur is None:
            raise SystemExit("Knowledge setup could not open a Snowflake cursor.")
        cur.execute("SELECT CURRENT_ROLE()")
        role = cur.fetchone()
        forbidden = {
            "SERVICING_APP_ROLE",
            "SERVICING_MCP_RO",
            "ENTERPRISE_SERVICING_APP_ROLE",
        }
        if role and role[0] in forbidden:
            raise SystemExit(f"Knowledge setup cannot run as {role[0]}.")
        cur.execute("USE SECONDARY ROLES NONE")
        cur.execute(f"USE WAREHOUSE {WAREHOUSE}")
        cur.execute(f"USE DATABASE {DATABASE}")
        for statement in split_sql(
            (SQL_DIR / "12_approved_knowledge.sql").read_text(encoding="utf-8")
        ):
            cur.execute(statement)
        print("approved_knowledge=ok")


if __name__ == "__main__":
    main()
