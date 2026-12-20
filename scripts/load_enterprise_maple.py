"""Load verified Maple JSON into ENTERPRISE_SERVICING_DB.

This script is for a reviewed setup session. It refuses application and
read-only MCP roles. It does not modify SERVICING_POC_DB retail or telecom
objects, and it refuses to replace previously populated published tables.
"""

from __future__ import annotations

import argparse
import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import snowflake.connector

from enterprise_maple import (
    DATABASE,
    FILE_FORMAT,
    FORBIDDEN_RUNTIME_ROLES,
    LOAD_SOURCES,
    PROCESSED_DIR,
    RAW_SCHEMA,
    SQL_DIR,
    STAGE,
    WAREHOUSE,
    split_sql,
)
from preflight_enterprise_load import main as run_preflight
from stage_enterprise_maple import build_manifest

ROOT = Path(__file__).resolve().parents[1]


class EnterpriseLoadError(Exception):
    """Raised when a reviewed Maple load cannot continue."""


def execute(cur: Any, sql: str) -> None:
    cur.execute(sql)


def fetch_value(cur: Any, sql: str) -> object:
    cur.execute(sql)
    row = cur.fetchone()
    return None if row is None else row[0]


def as_int(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int | float | str | Decimal):
        raise EnterpriseLoadError(f"Expected a numeric query result, got {value!r}")
    return int(value)


def run_sql_file(cur: Any, path: Path) -> None:
    for statement in split_sql(path.read_text(encoding="utf-8")):
        execute(cur, statement)


def require_setup_session(
    cur: snowflake.connector.cursor.SnowflakeCursor, reviewed_setup: bool
) -> str:
    role = str(fetch_value(cur, "SELECT CURRENT_ROLE()"))
    if role in FORBIDDEN_RUNTIME_ROLES:
        raise SystemExit(f"Enterprise setup cannot run as {role}.")
    if role == "ACCOUNTADMIN" and not reviewed_setup:
        raise SystemExit(
            "ACCOUNTADMIN setup requires --reviewed-setup after manual review. "
            "Do not use this connection for application runtime."
        )
    execute(cur, "USE SECONDARY ROLES NONE")
    execute(cur, f"USE WAREHOUSE {WAREHOUSE}")
    return role


def published_row_count(cur: Any, table_name: str) -> int:
    execute(
        cur, f"SHOW TABLES LIKE '{table_name.split('.')[-1]}' IN SCHEMA {table_name.split('.')[0]}"
    )
    if cur.fetchone() is None:
        return 0
    return as_int(fetch_value(cur, f"SELECT COUNT(*) FROM {table_name}") or 0)


def refuse_if_published(cur: Any) -> None:
    populated = []
    for table_name in (
        "CRM.ACCOUNTS",
        "CRM.USERS",
        "SUPPORT.TICKETS",
        "SUPPORT.COMMENTS",
        "KNOWLEDGE.ARTICLES",
    ):
        count = published_row_count(cur, table_name)
        if count:
            populated.append(f"{table_name}={count}")
    if populated:
        raise EnterpriseLoadError(
            "Published enterprise tables already contain rows; refusing destructive replacement: "
            + ", ".join(populated)
        )


def load_raw_json(cur: Any) -> dict[str, int]:
    loaded: dict[str, int] = {}
    execute(cur, f"REMOVE @{STAGE}")
    for spec in LOAD_SOURCES:
        path = PROCESSED_DIR / spec["source"]
        table = str(spec["raw_table"])
        execute(cur, f"TRUNCATE TABLE {RAW_SCHEMA}.{table}")
        put_uri = path.resolve().as_uri()
        execute(cur, f"PUT {put_uri} @{STAGE} OVERWRITE=TRUE AUTO_COMPRESS=TRUE")
        staged_name = f"{path.name}.gz"
        execute(
            cur,
            (
                f"COPY INTO {RAW_SCHEMA}.{table} "
                f"FROM @{STAGE}/{staged_name} "
                f"FILE_FORMAT = (FORMAT_NAME = {FILE_FORMAT}) "
                "ON_ERROR = ABORT_STATEMENT "
                "FORCE = TRUE"
            ),
        )
        count = as_int(fetch_value(cur, f"SELECT COUNT(*) FROM {RAW_SCHEMA}.{table}") or 0)
        if count != spec["expected_rows"]:
            raise EnterpriseLoadError(
                f"{table} row count {count} != expected {spec['expected_rows']}"
            )
        loaded[table] = count
    return loaded


def load_documents(cur: Any, manifest: dict[str, object]) -> None:
    execute(cur, "TRUNCATE TABLE RAW.KNOWLEDGE_DOCUMENTS")
    execute(cur, "TRUNCATE TABLE RAW.CALL_TRANSCRIPT_DOCUMENTS")
    execute(cur, "TRUNCATE TABLE RAW.DRIVE_SUPPORT_OPS")
    execute(cur, "TRUNCATE TABLE RAW.LOAD_QUALITY_FLAGS")

    articles = json.loads(
        (PROCESSED_DIR / "maple_kb" / "articles.json").read_text(encoding="utf-8")
    )
    for article in articles:
        text = (PROCESSED_DIR / "maple_kb" / article["content_file"]).read_text(encoding="utf-8")
        cur.execute(
            """
            INSERT INTO RAW.KNOWLEDGE_DOCUMENTS (ARTICLE_ID, CONTENT_FILE, CONTENT_TEXT)
            VALUES (%s, %s, %s)
            """,
            (article["article_id"], article["content_file"], text),
        )

    transcripts = json.loads(
        (PROCESSED_DIR / "transcripts" / "transcripts.json").read_text(encoding="utf-8")
    )
    for record in transcripts:
        text = (PROCESSED_DIR / "transcripts" / record["content_file"]).read_text(encoding="utf-8")
        cur.execute(
            """
            INSERT INTO RAW.CALL_TRANSCRIPT_DOCUMENTS (TRANSCRIPT_ID, CONTENT_FILE, CONTENT_TEXT)
            VALUES (%s, %s, %s)
            """,
            (record["transcript_id"], record["content_file"], text),
        )

    for item in manifest["drive_support_ops"]:  # type: ignore[index]
        relative = str(item["source_path"])
        text = (PROCESSED_DIR / relative).read_text(encoding="utf-8")
        cur.execute(
            """
            INSERT INTO RAW.DRIVE_SUPPORT_OPS (SOURCE_PATH, CONTENT_TEXT)
            VALUES (%s, %s)
            """,
            (relative, text),
        )

    flags = (
        (
            "FLAG-TKT-119",
            "TICKET",
            "TKT-119",
            "TEMPORAL_TRANSCRIPT",
            "TRN-001 dated before ticket creation",
        ),
        (
            "FLAG-TKT-128",
            "TICKET",
            "TKT-128",
            "TEMPORAL_TRANSCRIPT",
            "TRN-003 dated before ticket creation",
        ),
        (
            "FLAG-TRN-001",
            "TRANSCRIPT",
            "TRN-001",
            "UNRELIABLE_HISTORY",
            "Exclude from historical evidence",
        ),
        (
            "FLAG-TRN-003",
            "TRANSCRIPT",
            "TRN-003",
            "UNRELIABLE_HISTORY",
            "Exclude from historical evidence",
        ),
        (
            "FLAG-TKT-119-CITE",
            "TICKET",
            "TKT-119",
            "CROSS_TICKET_CITATION",
            "Description cites TKT-126 on ACC-005",
        ),
    )
    for flag in flags:
        cur.execute(
            """
            INSERT INTO RAW.LOAD_QUALITY_FLAGS
              (FLAG_ID, OBJECT_TYPE, OBJECT_ID, FLAG_CODE, DETAIL)
            VALUES (%s, %s, %s, %s, %s)
            """,
            flag,
        )


def publish_documents(cur: Any, manifest: dict[str, object]) -> None:
    execute(cur, "TRUNCATE TABLE KNOWLEDGE.ARTICLES")
    execute(cur, "TRUNCATE TABLE SUPPORT.CALL_TRANSCRIPTS")
    execute(cur, "TRUNCATE TABLE SUPPORT.CALENDAR_TRANSCRIPTS")
    execute(cur, "TRUNCATE TABLE SEARCH.PUBLIC_KNOWLEDGE_CANDIDATES")
    execute(cur, "TRUNCATE TABLE SUPPORT.QUALITY_FLAGS")
    execute(
        cur,
        """
        INSERT INTO SUPPORT.QUALITY_FLAGS
          (FLAG_ID, OBJECT_TYPE, OBJECT_ID, FLAG_CODE, DETAIL)
        SELECT FLAG_ID, OBJECT_TYPE, OBJECT_ID, FLAG_CODE, DETAIL
        FROM RAW.LOAD_QUALITY_FLAGS
        """,
    )

    articles = {
        row["article_id"]: row
        for row in json.loads(
            (PROCESSED_DIR / "maple_kb" / "articles.json").read_text(encoding="utf-8")
        )
    }
    cur.execute("SELECT ARTICLE_ID, CONTENT_FILE, CONTENT_TEXT FROM RAW.KNOWLEDGE_DOCUMENTS")
    for article_id, content_file, content_text in cur.fetchall():
        meta = articles[article_id]
        cur.execute(
            """
            INSERT INTO KNOWLEDGE.ARTICLES (
              ARTICLE_ID, STATUS, AUDIENCE, TITLE, CONTENT_FILE, CONTENT_TEXT,
              AUTHOR_ID, CREATED_AT, MODIFIED_AT, REVIEWED_FOR_SEARCH
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, FALSE)
            """,
            (
                article_id,
                meta["status"],
                meta["audience"],
                meta["title"],
                content_file,
                content_text,
                meta["author_id"],
                meta["created_at"],
                meta["modified_at"],
            ),
        )

    reliability = {
        item["transcript_id"]: item["reliable_historical_evidence"]
        for item in manifest["call_transcripts"]  # type: ignore[index]
    }
    transcripts = {
        row["transcript_id"]: row
        for row in json.loads(
            (PROCESSED_DIR / "transcripts" / "transcripts.json").read_text(encoding="utf-8")
        )
    }
    cur.execute(
        "SELECT TRANSCRIPT_ID, CONTENT_FILE, CONTENT_TEXT FROM RAW.CALL_TRANSCRIPT_DOCUMENTS"
    )
    for transcript_id, content_file, content_text in cur.fetchall():
        meta = transcripts[transcript_id]
        cur.execute(
            """
            INSERT INTO SUPPORT.CALL_TRANSCRIPTS (
              TRANSCRIPT_ID, ACCOUNT_ID, OPPORTUNITY_ID, TITLE, CALL_TYPE, CALL_DATE,
              VISIBILITY, CONTENT_FILE, CONTENT_TEXT, RELIABLE_HISTORICAL_EVIDENCE
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                transcript_id,
                meta.get("account_id"),
                meta.get("opportunity_id"),
                meta.get("title"),
                meta.get("call_type"),
                meta.get("date"),
                meta.get("visibility"),
                content_file,
                content_text,
                bool(reliability[transcript_id]),
            ),
        )

    calendar_rows = json.loads(
        (PROCESSED_DIR / "calendar_json_data" / "transcripts.json").read_text(encoding="utf-8")
    )
    for row in calendar_rows:
        cur.execute(
            """
            INSERT INTO SUPPORT.CALENDAR_TRANSCRIPTS
              (FILE_ID, EVENT_ID, KIND, TITLE, CONTENT_TEXT)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (row["file_id"], row["event_id"], row["kind"], row["title"], row["text"]),
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--connection", required=True)
    parser.add_argument("--reviewed-setup", action="store_true")
    parser.add_argument(
        "--execute-load",
        action="store_true",
        help="Required together with --reviewed-setup. Profiling phase must omit this flag.",
    )
    args = parser.parse_args()
    if not args.execute_load:
        raise SystemExit(
            "Refusing to load. Re-run only after review with --reviewed-setup --execute-load."
        )

    run_preflight()
    manifest = build_manifest()
    with snowflake.connector.connect(connection_name=args.connection) as connection:
        cur = connection.cursor()
        require_setup_session(cur, args.reviewed_setup)
        run_sql_file(cur, SQL_DIR / "01_database_setup.sql")
        execute(cur, f"USE DATABASE {DATABASE}")
        run_sql_file(cur, SQL_DIR / "02_raw_tables.sql")
        refuse_if_published(cur)
        loaded = load_raw_json(cur)
        load_documents(cur, manifest)
        run_sql_file(cur, SQL_DIR / "03_curated_objects.sql")
        publish_documents(cur, manifest)
        run_sql_file(cur, SQL_DIR / "04_customer_views.sql")
        run_sql_file(cur, SQL_DIR / "08_app_grants.sql")
        print(json.dumps({"loaded": loaded, "database": DATABASE}, indent=2))


if __name__ == "__main__":
    main()
