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
from typing import Any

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
from validate_retail_tables import validate_retail_tables

ROOT = Path(__file__).resolve().parents[1]


class RetailLoadError(Exception):
    """Publication or recovery failed. Converted to a nonzero CLI exit at process start."""


def execute(cur: Any, sql: str) -> None:
    cur.execute(sql)


def fetch_value(cur: Any, sql: str) -> object:
    cur.execute(sql)
    row = cur.fetchone()
    return None if row is None else row[0]


def run_sql_file(cur: Any, path: Path) -> None:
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
        raise RetailLoadError(f"Expected a numeric query result, got {value!r}")
    return int(value)


def staging_count(cur: Any, table: str) -> int:
    return as_int(fetch_value(cur, f"SELECT COUNT(*) FROM {RAW_SCHEMA}.{table}_STG") or 0)


def published_count(cur: Any, table: str) -> int:
    return as_int(fetch_value(cur, f"SELECT COUNT(*) FROM {RAW_SCHEMA}.{table}") or 0)


def previous_count(cur: Any, table: str) -> int:
    return as_int(fetch_value(cur, f"SELECT COUNT(*) FROM {RAW_SCHEMA}.{table}_PREV") or 0)


def load_staging(cur: snowflake.connector.cursor.SnowflakeCursor) -> dict[str, int]:
    execute(cur, f"REMOVE @{STAGE}")
    loaded: dict[str, int] = {}
    for spec in LOAD_TABLES:
        csv_path = PROCESSED_DIR / spec["csv"]
        if not csv_path.is_file():
            raise FileNotFoundError(f"Missing processed CSV: {csv_path}")
        table = str(spec["published"])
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
        loaded[table] = staging_count(cur, table)
    return loaded


def recover_swaps(cur: Any, swapped: list[str]) -> None:
    for table in reversed(swapped):
        execute(cur, f"ALTER TABLE {RAW_SCHEMA}.{table} SWAP WITH {RAW_SCHEMA}.{table}_STG")


def rollback_publication(cur: Any, swapped: list[str], first_load: bool) -> None:
    recover_swaps(cur, swapped)
    if first_load:
        run_sql_file(cur, SQL_DIR / "07_retail_rollback.sql")
    else:
        run_sql_file(cur, SQL_DIR / "05_retail_views.sql")


def publish_staging(cur: Any, publish_replace: bool) -> dict[str, str]:
    actions: dict[str, str] = {}
    published_nonempty = [
        str(spec["published"])
        for spec in LOAD_TABLES
        if published_count(cur, str(spec["published"])) > 0
    ]
    first_load = not published_nonempty
    prev_nonempty = [
        str(spec["published"])
        for spec in LOAD_TABLES
        if previous_count(cur, str(spec["published"])) > 0
    ]
    published_complete = all(
        published_count(cur, str(spec["published"])) == spec["expected_rows"]
        for spec in LOAD_TABLES
    )
    if prev_nonempty and not published_complete:
        raise RetailLoadError(
            "Recovery copies exist and published tables are incomplete. "
            "Run scripts/recover_olist_retail.py before another publish attempt."
        )
    if published_nonempty and not publish_replace:
        raise RetailLoadError(
            "Published RAW_RETAIL tables already contain data: "
            + ", ".join(published_nonempty)
            + ". Staging was loaded and validated. Re-run with --publish-replace "
            "only after reviewing the staged validation report."
        )

    swapped: list[str] = []
    try:
        for spec in LOAD_TABLES:
            table = str(spec["published"])
            if published_count(cur, table) > 0:
                if previous_count(cur, table) > 0 and not published_complete:
                    raise RetailLoadError(f"Refusing to overwrite recovery copy {table}_PREV.")
                execute(
                    cur,
                    f"CREATE OR REPLACE TABLE {RAW_SCHEMA}.{table}_PREV CLONE {RAW_SCHEMA}.{table}",
                )
                actions[table] = "cloned_previous_and_swapped"
            else:
                actions[table] = "swapped_into_empty_published"
            execute(cur, f"ALTER TABLE {RAW_SCHEMA}.{table} SWAP WITH {RAW_SCHEMA}.{table}_STG")
            swapped.append(table)
            published_rows = published_count(cur, table)
            if published_rows != spec["expected_rows"]:
                raise RetailLoadError(
                    f"Published {table} row count {published_rows} != expected {spec['expected_rows']}"
                )
    except Exception:
        recover_swaps(cur, swapped)
        raise
    actions["swapped_tables"] = ",".join(swapped)
    actions["first_load"] = "true" if first_load else "false"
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
    return parser.parse_args()


def complete_publication(
    conn: Any,
    connection: str,
    reviewed_setup: bool,
    swapped: list[str],
    first_load: bool,
) -> None:
    try:
        reconcile = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts" / "reconcile_olist_retail.py"),
                "--connection",
                connection,
                *(["--reviewed-setup"] if reviewed_setup else []),
            ],
            cwd=ROOT,
            check=False,
        )
    except OSError as exc:
        with conn.cursor() as recover_cur:
            rollback_publication(recover_cur, swapped, first_load)
        raise RetailLoadError(
            "Post-publication reconciliation failed to start. "
            "Published retail tables were swapped back."
        ) from exc
    if reconcile.returncode != 0:
        with conn.cursor() as recover_cur:
            rollback_publication(recover_cur, swapped, first_load)
        raise RetailLoadError(
            "Post-publication reconciliation failed. Published retail tables were swapped back."
        )


def main() -> None:
    args = parse_args()
    if args.connection == "servicing_app":
        raise SystemExit("Use a setup connection, not the application connection servicing_app.")
    run_preflight()

    conn = snowflake.connector.connect(connection_name=args.connection)
    try:
        with conn.cursor() as cur:
            role = require_setup_session(cur, args.reviewed_setup)
            run_sql_file(cur, SQL_DIR / "04_retail_setup.sql")
            staged = load_staging(cur)
            staging_report = validate_retail_tables(cur, "_STG")
            if not staging_report["ok"]:
                raise RetailLoadError(
                    "Staging validation failed; published tables were not changed: "
                    + "; ".join(staging_report["failures"])
                )
            actions = publish_staging(cur, args.publish_replace)
            swapped = [name for name in actions.get("swapped_tables", "").split(",") if name]
            first_load = actions.get("first_load") == "true"
            try:
                run_sql_file(cur, SQL_DIR / "05_retail_views.sql")
            except Exception:
                rollback_publication(cur, swapped, first_load)
                raise
        result = {
            "role": role,
            "staged_rows": staged,
            "staging_validation": staging_report,
            "publish_actions": actions,
            "views_created": True,
        }
        print(json.dumps(result, indent=2, default=str))
        complete_publication(
            conn,
            args.connection,
            args.reviewed_setup,
            swapped,
            first_load,
        )
    finally:
        conn.close()


def cli() -> None:
    try:
        main()
    except RetailLoadError as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    cli()
