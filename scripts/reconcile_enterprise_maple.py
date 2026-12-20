"""Reconcile ENTERPRISE_SERVICING_DB against the verified local Maple profile.

Uses the reviewed setup connection. Does not modify SERVICING_POC_DB.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import snowflake.connector

from enterprise_maple import DATABASE, REFERENCE_COUNTS, WAREHOUSE
from validate_enterprise_bench import validate

ROOT = Path(__file__).resolve().parents[1]
REPORT_PATH = ROOT / "data" / "processed" / "enterprise_maple_snowflake_reconciliation.json"

EXPECTED_COUNTS = {
    "RAW.CRM_ACCOUNTS": 155656,
    "RAW.CRM_USERS": 257186,
    "RAW.CRM_OPPORTUNITIES": 33340,
    "RAW.SUPPORT_TICKETS": 377053,
    "RAW.SUPPORT_CONVERSATIONS": 122209,
    "RAW.SUPPORT_COMMENTS": 134069,
    "RAW.PRODUCT_USERS": 102,
    "RAW.PRODUCT_ISSUES": 35840,
    "RAW.PRODUCT_PARTS": 43,
    "RAW.KNOWLEDGE_ARTICLES": 55,
    "RAW.CALL_TRANSCRIPTS": 3,
    "RAW.CALENDAR_EVENTS": 1404,
    "RAW.CALENDAR_TRANSCRIPTS": 16,
    "RAW.KNOWLEDGE_DOCUMENTS": 55,
    "RAW.CALL_TRANSCRIPT_DOCUMENTS": 3,
    "RAW.DRIVE_SUPPORT_OPS": 9,
    "CRM.ACCOUNTS": 155656,
    "CRM.USERS": 257186,
    "CRM.OPPORTUNITIES": 33340,
    "SUPPORT.TICKETS": 377053,
    "SUPPORT.CONVERSATIONS": 122209,
    "SUPPORT.COMMENTS": 134069,
    "SUPPORT.CALL_TRANSCRIPTS": 3,
    "SUPPORT.CALENDAR_TRANSCRIPTS": 16,
    "SUPPORT.QUALITY_FLAGS": 5,
    "KNOWLEDGE.ARTICLES": 55,
    "PRODUCT.PARTS": 43,
    "PRODUCT.ISSUES": 35840,
    "PRODUCT.USERS": 102,
    "DISTINCT_TICKET_ACCOUNTS": REFERENCE_COUNTS["distinct_accounts_with_tickets"],
    "TICKET_CONVERSATIONS": REFERENCE_COUNTS["ticket_related_conversations"],
    "PUBLIC_COMMENTS": REFERENCE_COUNTS["public_comments"],
    "INTERNAL_COMMENTS": REFERENCE_COUNTS["internal_comments"],
    "PUBLIC_KNOWLEDGE": REFERENCE_COUNTS["public_knowledge_articles"],
    "SEARCH_CANDIDATES": 0,
    "CUSTOMER_PUBLIC_COMMENTS": 134043,
    "PUBLIC_ARTICLES_VIEW": 54,
    "UNRELIABLE_CALL_TRANSCRIPTS": 2,
    "RELIABLE_CALL_TRANSCRIPTS": 1,
}


def fetch_all(cur: Any, sql: str) -> list[tuple[Any, ...]]:
    cur.execute(sql)
    return list(cur.fetchall())


def fetch_value(cur: Any, sql: str) -> Any:
    rows = fetch_all(cur, sql)
    return None if not rows else rows[0][0]


def count_map(cur: Any) -> dict[str, int]:
    queries = {
        "RAW.CRM_ACCOUNTS": "SELECT COUNT(*) FROM RAW.CRM_ACCOUNTS",
        "RAW.CRM_USERS": "SELECT COUNT(*) FROM RAW.CRM_USERS",
        "RAW.CRM_OPPORTUNITIES": "SELECT COUNT(*) FROM RAW.CRM_OPPORTUNITIES",
        "RAW.SUPPORT_TICKETS": "SELECT COUNT(*) FROM RAW.SUPPORT_TICKETS",
        "RAW.SUPPORT_CONVERSATIONS": "SELECT COUNT(*) FROM RAW.SUPPORT_CONVERSATIONS",
        "RAW.SUPPORT_COMMENTS": "SELECT COUNT(*) FROM RAW.SUPPORT_COMMENTS",
        "RAW.PRODUCT_USERS": "SELECT COUNT(*) FROM RAW.PRODUCT_USERS",
        "RAW.PRODUCT_ISSUES": "SELECT COUNT(*) FROM RAW.PRODUCT_ISSUES",
        "RAW.PRODUCT_PARTS": "SELECT COUNT(*) FROM RAW.PRODUCT_PARTS",
        "RAW.KNOWLEDGE_ARTICLES": "SELECT COUNT(*) FROM RAW.KNOWLEDGE_ARTICLES",
        "RAW.CALL_TRANSCRIPTS": "SELECT COUNT(*) FROM RAW.CALL_TRANSCRIPTS",
        "RAW.CALENDAR_EVENTS": "SELECT COUNT(*) FROM RAW.CALENDAR_EVENTS",
        "RAW.CALENDAR_TRANSCRIPTS": "SELECT COUNT(*) FROM RAW.CALENDAR_TRANSCRIPTS",
        "RAW.KNOWLEDGE_DOCUMENTS": "SELECT COUNT(*) FROM RAW.KNOWLEDGE_DOCUMENTS",
        "RAW.CALL_TRANSCRIPT_DOCUMENTS": "SELECT COUNT(*) FROM RAW.CALL_TRANSCRIPT_DOCUMENTS",
        "RAW.DRIVE_SUPPORT_OPS": "SELECT COUNT(*) FROM RAW.DRIVE_SUPPORT_OPS",
        "CRM.ACCOUNTS": "SELECT COUNT(*) FROM CRM.ACCOUNTS",
        "CRM.USERS": "SELECT COUNT(*) FROM CRM.USERS",
        "CRM.OPPORTUNITIES": "SELECT COUNT(*) FROM CRM.OPPORTUNITIES",
        "SUPPORT.TICKETS": "SELECT COUNT(*) FROM SUPPORT.TICKETS",
        "SUPPORT.CONVERSATIONS": "SELECT COUNT(*) FROM SUPPORT.CONVERSATIONS",
        "SUPPORT.COMMENTS": "SELECT COUNT(*) FROM SUPPORT.COMMENTS",
        "SUPPORT.CALL_TRANSCRIPTS": "SELECT COUNT(*) FROM SUPPORT.CALL_TRANSCRIPTS",
        "SUPPORT.CALENDAR_TRANSCRIPTS": "SELECT COUNT(*) FROM SUPPORT.CALENDAR_TRANSCRIPTS",
        "SUPPORT.QUALITY_FLAGS": "SELECT COUNT(*) FROM SUPPORT.QUALITY_FLAGS",
        "KNOWLEDGE.ARTICLES": "SELECT COUNT(*) FROM KNOWLEDGE.ARTICLES",
        "PRODUCT.PARTS": "SELECT COUNT(*) FROM PRODUCT.PARTS",
        "PRODUCT.ISSUES": "SELECT COUNT(*) FROM PRODUCT.ISSUES",
        "PRODUCT.USERS": "SELECT COUNT(*) FROM PRODUCT.USERS",
        "DISTINCT_TICKET_ACCOUNTS": "SELECT COUNT(DISTINCT ACCOUNT_ID) FROM SUPPORT.TICKETS",
        "TICKET_CONVERSATIONS": (
            "SELECT COUNT(*) FROM SUPPORT.CONVERSATIONS WHERE PARENT_TYPE = 'ticket'"
        ),
        "PUBLIC_COMMENTS": "SELECT COUNT(*) FROM SUPPORT.COMMENTS WHERE VISIBILITY = 'public'",
        "INTERNAL_COMMENTS": "SELECT COUNT(*) FROM SUPPORT.COMMENTS WHERE VISIBILITY = 'internal'",
        "PUBLIC_KNOWLEDGE": "SELECT COUNT(*) FROM KNOWLEDGE.ARTICLES WHERE AUDIENCE = 'public'",
        "SEARCH_CANDIDATES": "SELECT COUNT(*) FROM SEARCH.PUBLIC_KNOWLEDGE_CANDIDATES",
        "CUSTOMER_PUBLIC_COMMENTS": "SELECT COUNT(*) FROM SUPPORT.CUSTOMER_PUBLIC_COMMENTS",
        "PUBLIC_ARTICLES_VIEW": "SELECT COUNT(*) FROM KNOWLEDGE.PUBLIC_ARTICLES",
        "UNRELIABLE_CALL_TRANSCRIPTS": (
            "SELECT COUNT(*) FROM SUPPORT.CALL_TRANSCRIPTS WHERE RELIABLE_HISTORICAL_EVIDENCE = FALSE"
        ),
        "RELIABLE_CALL_TRANSCRIPTS": "SELECT COUNT(*) FROM SUPPORT.RELIABLE_CALL_TRANSCRIPTS",
    }
    return {name: int(fetch_value(cur, sql) or 0) for name, sql in queries.items()}


def relationship_checks(cur: Any) -> dict[str, int]:
    checks = {
        "tickets_missing_account": """
            SELECT COUNT(*) FROM SUPPORT.TICKETS T
            LEFT JOIN CRM.ACCOUNTS A ON A.ACCOUNT_ID = T.ACCOUNT_ID
            WHERE A.ACCOUNT_ID IS NULL
        """,
        "ticket_conversations_missing_ticket": """
            SELECT COUNT(*) FROM SUPPORT.CONVERSATIONS V
            LEFT JOIN SUPPORT.TICKETS T ON T.TICKET_ID = V.PARENT_ID
            WHERE V.PARENT_TYPE = 'ticket' AND T.TICKET_ID IS NULL
        """,
        "issue_conversations_missing_issue": """
            SELECT COUNT(*) FROM SUPPORT.CONVERSATIONS V
            LEFT JOIN PRODUCT.ISSUES I ON I.ISSUE_ID = V.PARENT_ID
            WHERE V.PARENT_TYPE = 'issue' AND I.ISSUE_ID IS NULL
        """,
        "comments_missing_conversation": """
            SELECT COUNT(*) FROM SUPPORT.COMMENTS C
            LEFT JOIN SUPPORT.CONVERSATIONS V ON V.CONVERSATION_ID = C.CONVERSATION_ID
            WHERE V.CONVERSATION_ID IS NULL
        """,
        "ticket_conversation_parent_mismatch": """
            SELECT COUNT(*) FROM SUPPORT.TICKETS T
            JOIN SUPPORT.CONVERSATIONS V ON V.CONVERSATION_ID = T.SOURCE_CONVERSATION_ID
            WHERE T.SOURCE_CONVERSATION_ID IS NOT NULL
              AND (V.PARENT_TYPE <> 'ticket' OR V.PARENT_ID <> T.TICKET_ID)
        """,
        "reporter_missing_user": """
            SELECT COUNT(*) FROM SUPPORT.TICKETS T
            LEFT JOIN CRM.USERS U ON U.USER_ID = T.REPORTER_ID
            WHERE U.USER_ID IS NULL
        """,
        "reporter_account_mismatch": """
            SELECT COUNT(*) FROM SUPPORT.TICKETS T
            JOIN CRM.USERS U ON U.USER_ID = T.REPORTER_ID
            WHERE U.ROLE = 'customer' AND U.ACCOUNT_ID <> T.ACCOUNT_ID
        """,
        "comment_author_unresolved": """
            SELECT COUNT(*) FROM SUPPORT.COMMENTS C
            LEFT JOIN CRM.USERS CU ON CU.USER_ID = C.AUTHOR_ID
            LEFT JOIN PRODUCT.USERS PU ON PU.USER_ID = C.AUTHOR_ID
            WHERE CU.USER_ID IS NULL AND PU.USER_ID IS NULL
        """,
        "customer_comment_wrong_account": """
            SELECT COUNT(*) FROM SUPPORT.COMMENTS C
            JOIN SUPPORT.CONVERSATIONS V ON V.CONVERSATION_ID = C.CONVERSATION_ID
            JOIN SUPPORT.TICKETS T ON T.TICKET_ID = V.PARENT_ID
            JOIN CRM.USERS U ON U.USER_ID = C.AUTHOR_ID
            WHERE V.PARENT_TYPE = 'ticket'
              AND U.ROLE = 'customer'
              AND U.ACCOUNT_ID <> T.ACCOUNT_ID
        """,
        "calendar_transcripts_missing_event": """
            SELECT COUNT(*) FROM RAW.CALENDAR_TRANSCRIPTS C
            LEFT JOIN RAW.CALENDAR_EVENTS E ON E.SRC:id::VARCHAR = C.SRC:event_id::VARCHAR
            WHERE E.SRC IS NULL
        """,
        "knowledge_missing_content": """
            SELECT COUNT(*) FROM KNOWLEDGE.ARTICLES
            WHERE CONTENT_TEXT IS NULL OR CONTENT_TEXT = ''
        """,
        "internal_article_in_public_view": """
            SELECT COUNT(*) FROM KNOWLEDGE.PUBLIC_ARTICLES WHERE ARTICLE_ID = 'ART-055'
        """,
        "customer_profile_commercial_columns": """
            SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_CATALOG = 'ENTERPRISE_SERVICING_DB'
              AND TABLE_SCHEMA = 'CRM'
              AND TABLE_NAME = 'CUSTOMER_ACCOUNT_PROFILE'
              AND COLUMN_NAME IN ('ARR', 'MRR', 'TIER', 'OWNER_ID', 'SLA_TIER')
        """,
        "duplicate_account_ids": """
            SELECT COUNT(*) FROM (
              SELECT ACCOUNT_ID FROM CRM.ACCOUNTS GROUP BY ACCOUNT_ID HAVING COUNT(*) > 1
            )
        """,
        "duplicate_ticket_ids": """
            SELECT COUNT(*) FROM (
              SELECT TICKET_ID FROM SUPPORT.TICKETS GROUP BY TICKET_ID HAVING COUNT(*) > 1
            )
        """,
        "search_services": """
            SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLES
            WHERE TABLE_CATALOG = 'ENTERPRISE_SERVICING_DB'
              AND TABLE_SCHEMA = 'SEARCH'
              AND TABLE_NAME LIKE '%SEARCH%'
        """,
    }
    return {name: int(fetch_value(cur, sql) or 0) for name, sql in checks.items()}


def quality_checks(cur: Any) -> dict[str, Any]:
    flags = [
        {
            "flag_id": row[0],
            "object_type": row[1],
            "object_id": row[2],
            "flag_code": row[3],
            "detail": row[4],
        }
        for row in fetch_all(
            cur,
            """
            SELECT FLAG_ID, OBJECT_TYPE, OBJECT_ID, FLAG_CODE, DETAIL
            FROM SUPPORT.QUALITY_FLAGS
            ORDER BY FLAG_ID
            """,
        )
    ]
    preserved = {
        "TKT-119": fetch_all(
            cur,
            """
            SELECT TICKET_ID, ACCOUNT_ID, CREATED_AT, STATUS, SOURCE_CONVERSATION_ID
            FROM SUPPORT.TICKETS WHERE TICKET_ID = 'TKT-119'
            """,
        ),
        "TKT-128": fetch_all(
            cur,
            """
            SELECT TICKET_ID, ACCOUNT_ID, CREATED_AT, STATUS, SOURCE_CONVERSATION_ID
            FROM SUPPORT.TICKETS WHERE TICKET_ID = 'TKT-128'
            """,
        ),
        "TRN-001": fetch_all(
            cur,
            """
            SELECT TRANSCRIPT_ID, ACCOUNT_ID, CALL_DATE, RELIABLE_HISTORICAL_EVIDENCE
            FROM SUPPORT.CALL_TRANSCRIPTS WHERE TRANSCRIPT_ID = 'TRN-001'
            """,
        ),
        "TRN-003": fetch_all(
            cur,
            """
            SELECT TRANSCRIPT_ID, ACCOUNT_ID, CALL_DATE, RELIABLE_HISTORICAL_EVIDENCE
            FROM SUPPORT.CALL_TRANSCRIPTS WHERE TRANSCRIPT_ID = 'TRN-003'
            """,
        ),
    }
    return {"flags": flags, "preserved_source_values": preserved}


def inventory(cur: Any) -> dict[str, list[str]]:
    schemas = [
        row[1]
        for row in fetch_all(cur, "SHOW SCHEMAS IN DATABASE ENTERPRISE_SERVICING_DB")
        if row[1] != "INFORMATION_SCHEMA"
    ]
    objects: dict[str, list[str]] = {"schemas": schemas, "tables": [], "views": []}
    for schema in schemas:
        objects["tables"].extend(
            f"{schema}.{row[1]}"
            for row in fetch_all(cur, f"SHOW TABLES IN SCHEMA ENTERPRISE_SERVICING_DB.{schema}")
        )
        objects["views"].extend(
            f"{schema}.{row[1]}"
            for row in fetch_all(cur, f"SHOW VIEWS IN SCHEMA ENTERPRISE_SERVICING_DB.{schema}")
        )
    return objects


def grant_checks(cur: Any) -> dict[str, Any]:
    cur.execute("SHOW GRANTS TO ROLE ENTERPRISE_SERVICING_APP_ROLE")
    grants = [
        {
            "privilege": row[1],
            "granted_on": row[2],
            "name": row[3],
        }
        for row in cur.fetchall()
    ]
    forbidden_names = {
        "ENTERPRISE_SERVICING_DB.CRM.ACCOUNTS",
        "ENTERPRISE_SERVICING_DB.CRM.USERS",
        "ENTERPRISE_SERVICING_DB.CRM.OPPORTUNITIES",
        "ENTERPRISE_SERVICING_DB.SUPPORT.TICKETS",
        "ENTERPRISE_SERVICING_DB.SUPPORT.COMMENTS",
        "ENTERPRISE_SERVICING_DB.SUPPORT.CONVERSATIONS",
        "ENTERPRISE_SERVICING_DB.SUPPORT.CALL_TRANSCRIPTS",
        "ENTERPRISE_SERVICING_DB.SUPPORT.CALENDAR_TRANSCRIPTS",
        "ENTERPRISE_SERVICING_DB.SUPPORT.QUALITY_FLAGS",
        "ENTERPRISE_SERVICING_DB.KNOWLEDGE.ARTICLES",
    }
    forbidden_hits = [
        grant
        for grant in grants
        if grant["privilege"] == "SELECT"
        and (
            str(grant["name"]) in forbidden_names
            or str(grant["name"]).startswith("ENTERPRISE_SERVICING_DB.RAW.")
            or str(grant["name"]).startswith("ENTERPRISE_SERVICING_DB.PRODUCT.")
            or str(grant["name"]).startswith("ENTERPRISE_SERVICING_DB.SEARCH.")
        )
    ]
    retail_schemas = [row[1] for row in fetch_all(cur, "SHOW SCHEMAS IN DATABASE SERVICING_POC_DB")]
    return {
        "enterprise_app_role_grants": grants,
        "forbidden_select_hits": forbidden_hits,
        "retail_database_schemas": retail_schemas,
        "servicing_poc_db_present": "SERVICING_POC_DB"
        in [row[1] for row in fetch_all(cur, "SHOW DATABASES LIKE 'SERVICING_POC_DB'")],
    }


def samples(cur: Any) -> dict[str, Any]:
    account = fetch_all(
        cur,
        """
        SELECT ACCOUNT_ID, ACCOUNT_NAME, ACCOUNT_TYPE, COUNTRY, STATUS
        FROM CRM.CUSTOMER_ACCOUNT_PROFILE
        WHERE ACCOUNT_ID = 'ACC-001'
        """,
    )
    ticket = fetch_all(
        cur,
        """
        SELECT TICKET_ID, ACCOUNT_ID, REPORTER_ID, STATUS, CREATED_AT
        FROM SUPPORT.CUSTOMER_TICKETS
        WHERE TICKET_ID = 'TKT-001'
        """,
    )
    article = fetch_all(
        cur,
        """
        SELECT ARTICLE_ID, TITLE, AUDIENCE, STATUS
        FROM KNOWLEDGE.PUBLIC_ARTICLES
        WHERE ARTICLE_ID = 'ART-001'
        """,
    )
    return {
        "account": account,
        "ticket": ticket,
        "public_article": article,
    }


def reconcile(connection_name: str) -> dict[str, Any]:
    local = validate()
    with snowflake.connector.connect(connection_name=connection_name) as connection:
        cur = connection.cursor()
        cur.execute("USE SECONDARY ROLES NONE")
        cur.execute(f"USE WAREHOUSE {WAREHOUSE}")
        cur.execute(f"USE DATABASE {DATABASE}")
        counts = count_map(cur)
        relationships = relationship_checks(cur)
        quality = quality_checks(cur)
        objects = inventory(cur)
        grants = grant_checks(cur)
        sample_rows = samples(cur)
        search_services = fetch_all(
            cur, "SHOW CORTEX SEARCH SERVICES IN DATABASE ENTERPRISE_SERVICING_DB"
        )

    count_mismatches = {
        name: {"expected": expected, "observed": counts.get(name)}
        for name, expected in EXPECTED_COUNTS.items()
        if counts.get(name) != expected
    }
    zero_required = {
        name: value
        for name, value in relationships.items()
        if name != "search_services" and value != 0
    }
    report = {
        "ok": local["ok"]
        and not count_mismatches
        and not zero_required
        and not grants["forbidden_select_hits"]
        and not search_services,
        "local_ok": local["ok"],
        "counts": counts,
        "count_mismatches": count_mismatches,
        "relationships": relationships,
        "relationship_failures": zero_required,
        "quality": quality,
        "inventory": objects,
        "grants": grants,
        "samples": sample_rows,
        "cortex_search_services": search_services,
    }
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--connection", default="servicing_setup")
    parser.add_argument("--reviewed-setup", action="store_true")
    args = parser.parse_args()
    if not args.reviewed_setup:
        raise SystemExit("Reconciliation requires --reviewed-setup.")
    report = reconcile(args.connection)
    REPORT_PATH.write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
    print(f"report={REPORT_PATH}")
    print(f"ok={report['ok']}")
    if not report["ok"]:
        raise SystemExit("Enterprise Snowflake reconciliation failed.")


if __name__ == "__main__":
    main()
