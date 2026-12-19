"""Restore previous validated retail tables after a failed or rejected publication.

This script swaps RAW_RETAIL published tables with *_PREV recovery copies.
It does not touch telecom objects. Review the recovery copies before running.
"""

from __future__ import annotations

import argparse
import json

import snowflake.connector

from load_olist_retail import previous_count, published_count, require_setup_session
from retail_olist import LOAD_TABLES, RAW_SCHEMA, SQL_DIR, split_sql


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--connection", required=True)
    parser.add_argument("--reviewed-setup", action="store_true")
    parser.add_argument(
        "--confirm-restore",
        action="store_true",
        help="Required confirmation before swapping published tables with recovery copies.",
    )
    args = parser.parse_args()
    if not args.confirm_restore:
        raise SystemExit("Restore requires --confirm-restore after manual review.")
    if args.connection == "servicing_app":
        raise SystemExit("Use a setup connection, not the application connection servicing_app.")

    conn = snowflake.connector.connect(connection_name=args.connection)
    restored: list[str] = []
    try:
        with conn.cursor() as cur:
            role = require_setup_session(cur, args.reviewed_setup)
            missing = [
                str(spec["published"])
                for spec in LOAD_TABLES
                if previous_count(cur, str(spec["published"])) == 0
            ]
            if missing:
                raise SystemExit("Recovery copies are missing or empty for: " + ", ".join(missing))
            for statement in split_sql(
                (SQL_DIR / "07_retail_rollback.sql").read_text(encoding="utf-8")
            ):
                cur.execute(statement)
            try:
                for spec in LOAD_TABLES:
                    table = str(spec["published"])
                    cur.execute(
                        f"ALTER TABLE {RAW_SCHEMA}.{table} SWAP WITH {RAW_SCHEMA}.{table}_PREV"
                    )
                    restored.append(table)
            except Exception:
                for table in reversed(restored):
                    cur.execute(
                        f"ALTER TABLE {RAW_SCHEMA}.{table} SWAP WITH {RAW_SCHEMA}.{table}_PREV"
                    )
                for statement in split_sql(
                    (SQL_DIR / "05_retail_views.sql").read_text(encoding="utf-8")
                ):
                    cur.execute(statement)
                raise
            for statement in split_sql(
                (SQL_DIR / "05_retail_views.sql").read_text(encoding="utf-8")
            ):
                cur.execute(statement)
            counts = {
                str(spec["published"]): published_count(cur, str(spec["published"]))
                for spec in LOAD_TABLES
            }
        print(
            json.dumps({"role": role, "restored": restored, "published_counts": counts}, indent=2)
        )
    finally:
        conn.close()


if __name__ == "__main__":
    main()
