"""Load verified Olist CSVs into RAW_RETAIL staging tables.

This script is for a reviewed setup session. It refuses the application and
read-only MCP roles. It does not truncate published retail tables.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import snowflake.connector

from preflight_olist_load import main as run_preflight
from retail_olist import (
    DATABASE,
    FILE_FORMAT,
    FORBIDDEN_RUNTIME_ROLES,
    LOAD_TABLES,
    PROCESSED_DIR,
    RAW_SCHEMA,
    SQL_DIR,
    STAGE,
    WAREHOUSE,
    split_sql,
)

ROOT = Path(__file__).resolve().parents[1]


def execute(cur: snowflake.connector.cursor.SnowflakeCursor, sql: str) -> None:
    cur.execute(sql)


def fetch_value(cur: snowflake.connector.cursor.SnowflakeCursor, sql: str) -> object:
    cur.execute(sql)
    row = cur.fetchone()
    return None if row is None else row[0]


def run_sql_file(cur: snowflake.connector.cursor.SnowflakeCursor, path: Path) -> None:
    for statement in split_sql(path.read_text(encoding="utf-8")):
        execute(cur, statement)


def require_setup_session(
    cur: snowflake.connector.cursor.SnowflakeCursor, reviewed_setup: bool
) -> str:
    role = str(fetch_value(cur, "SELECT CURRENT_ROLE()"))
    if role in FORBIDDEN_RUNTIME_ROLES:
        raise SystemExit(f"Retail setup cannot run as {role}.")
    if role == "ACCOUNTADMIN" and not reviewed_setup:
        raise SystemExit(
            "ACCOUNTADMIN setup requires --reviewed-setup after manual review. "
            "Do not use this connection for application runtime."
        )
    execute(cur, "USE SECONDARY ROLES NONE")
    execute(cur, f"USE WAREHOUSE {WAREHOUSE}")
    execute(cur, f"USE DATABASE {DATABASE}")
    return role


def as_int(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int | float | str | Decimal):
        raise SystemExit(f"Expected a numeric query result, got {value!r}")
    return int(value)


def staging_count(cur: snowflake.connector.cursor.SnowflakeCursor, table: str) -> int:
    return as_int(fetch_value(cur, f"SELECT COUNT(*) FROM {RAW_SCHEMA}.{table}_STG") or 0)


def published_count(cur: snowflake.connector.cursor.SnowflakeCursor, table: str) -> int:
    return as_int(fetch_value(cur, f"SELECT COUNT(*) FROM {RAW_SCHEMA}.{table}") or 0)


def load_staging(cur: snowflake.connector.cursor.SnowflakeCursor) -> dict[str, int]:
    execute(cur, f"REMOVE @{STAGE}")
    loaded: dict[str, int] = {}
    for spec in LOAD_TABLES:
        csv_path = PROCESSED_DIR / spec["csv"]
        if not csv_path.is_file():
            raise FileNotFoundError(f"Missing processed CSV: {csv_path}")
        table = spec["published"]
        execute(cur, f"TRUNCATE TABLE {RAW_SCHEMA}.{table}_STG")
        put_uri = csv_path.resolve().as_uri()
        execute(cur, f"PUT {put_uri} @{STAGE} OVERWRITE=TRUE AUTO_COMPRESS=TRUE")
        staged_name = f"{spec['csv']}.gz"
        execute(
            cur,
            (
                f"COPY INTO {RAW_SCHEMA}.{table}_STG "
                f"FROM @{STAGE}/{staged_name} "
                f"FILE_FORMAT = (FORMAT_NAME = {FILE_FORMAT}) "
                "ON_ERROR = ABORT_STATEMENT "
                "FORCE = TRUE"
            ),
        )
        rows = staging_count(cur, table)
        if rows != spec["expected_rows"]:
            raise SystemExit(f"{table}_STG row count {rows} != expected {spec['expected_rows']}")
        loaded[table] = rows
    return loaded


def publish_staging(
    cur: snowflake.connector.cursor.SnowflakeCursor, publish_replace: bool
) -> dict[str, str]:
    actions: dict[str, str] = {}
    published_nonempty = [
        spec["published"] for spec in LOAD_TABLES if published_count(cur, spec["published"]) > 0
    ]
    if published_nonempty and not publish_replace:
        raise SystemExit(
            "Published RAW_RETAIL tables already contain data: "
            + ", ".join(published_nonempty)
            + ". Staging was loaded and validated. Re-run with --publish-replace "
            "only after reviewing the staged counts."
        )

    for spec in LOAD_TABLES:
        table = spec["published"]
        if published_count(cur, table) > 0:
            execute(
                cur,
                (f"CREATE OR REPLACE TABLE {RAW_SCHEMA}.{table}_PREV CLONE {RAW_SCHEMA}.{table}"),
            )
            actions[table] = "cloned_previous_and_swapped"
        else:
            actions[table] = "swapped_into_empty_published"
        execute(cur, f"ALTER TABLE {RAW_SCHEMA}.{table} SWAP WITH {RAW_SCHEMA}.{table}_STG")
        published_rows = published_count(cur, table)
        if published_rows != spec["expected_rows"]:
            raise SystemExit(
                f"Published {table} row count {published_rows} != expected {spec['expected_rows']}"
            )
    return actions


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
    parser.add_argument(
        "--publish-replace",
        action="store_true",
        help="Allow swapping validated staging data over nonempty published tables.",
    )
    parser.add_argument(
        "--skip-preflight",
        action="store_true",
        help="Skip local preflight. Not recommended.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.connection == "servicing_app":
        raise SystemExit("Use a setup connection, not the application connection servicing_app.")
    if not args.skip_preflight:
        run_preflight()

    conn = snowflake.connector.connect(connection_name=args.connection)
    try:
        with conn.cursor() as cur:
            role = require_setup_session(cur, args.reviewed_setup)
            run_sql_file(cur, SQL_DIR / "04_retail_setup.sql")
            staged = load_staging(cur)
            actions = publish_staging(cur, args.publish_replace)
            run_sql_file(cur, SQL_DIR / "05_retail_views.sql")
        result = {
            "role": role,
            "staged_rows": staged,
            "publish_actions": actions,
            "views_created": True,
        }
        print(json.dumps(result, indent=2))
        reconcile = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts" / "reconcile_olist_retail.py"),
                "--connection",
                args.connection,
                *(["--reviewed-setup"] if args.reviewed_setup else []),
            ],
            cwd=ROOT,
            check=False,
        )
        if reconcile.returncode != 0:
            raise SystemExit("Retail load finished, but reconciliation failed.")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
