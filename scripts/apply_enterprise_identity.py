"""Apply reviewed enterprise identity views and grants.

Uses the setup connection. Does not modify SERVICING_POC_DB.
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
        raise SystemExit("Identity setup requires --reviewed-setup.")
    with snowflake.connector.connect(connection_name=args.connection) as conn:
        cur = conn.cursor()
        if cur is None:
            raise SystemExit("Identity setup could not open a Snowflake cursor.")
        cur.execute("SELECT CURRENT_ROLE()")
        role = cur.fetchone()
        forbidden = {
            "SERVICING_APP_ROLE",
            "SERVICING_MCP_RO",
            "ENTERPRISE_SERVICING_APP_ROLE",
        }
        if role and role[0] in forbidden:
            raise SystemExit(f"Identity setup cannot run as {role[0]}.")
        if role and role[0] == "ACCOUNTADMIN" and not args.reviewed_setup:
            raise SystemExit("ACCOUNTADMIN setup requires --reviewed-setup.")
        cur.execute("USE SECONDARY ROLES NONE")
        cur.execute(f"USE WAREHOUSE {WAREHOUSE}")
        cur.execute(f"USE DATABASE {DATABASE}")
        for name in ("09_identity_views.sql", "10_identity_grants.sql"):
            for statement in split_sql((SQL_DIR / name).read_text(encoding="utf-8")):
                cur.execute(statement)
        print("identity_setup=ok")


if __name__ == "__main__":
    main()
