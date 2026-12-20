"""Discover Maple demonstration account/user candidates from live Snowflake.

Uses the reviewed setup connection for development queries. Candidate IDs are
written to an ignored report. They are not agent business logic.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import snowflake.connector

from enterprise_maple import DATABASE, WAREHOUSE

ROOT = Path(__file__).resolve().parents[1]
REPORT_PATH = ROOT / "data" / "processed" / "enterprise_demo_candidates.json"


def fetch_all(cur: Any, sql: str, params: tuple[Any, ...] | None = None) -> list[dict[str, Any]]:
    cur.execute(sql, params or ())
    columns = [col[0].lower() for col in cur.description]
    return [dict(zip(columns, row, strict=True)) for row in cur.fetchall()]


def fetch_one(cur: Any, sql: str, params: tuple[Any, ...] | None = None) -> dict[str, Any] | None:
    rows = fetch_all(cur, sql, params)
    return rows[0] if rows else None


def reporter_facts(cur: Any, account_id: str, user_id: str) -> dict[str, Any]:
    counts = fetch_one(
        cur,
        """
        SELECT
          COUNT(*) AS TICKET_COUNT,
          COUNT_IF(STATUS = 'open') AS OPEN_COUNT,
          COUNT_IF(STATUS = 'solved') AS SOLVED_COUNT,
          COUNT_IF(SOURCE_CONVERSATION_ID IS NOT NULL) AS TICKETS_WITH_SOURCE_CONVERSATION
        FROM SUPPORT.TICKETS
        WHERE ACCOUNT_ID = %s
          AND REPORTER_ID = %s
        """,
        (account_id, user_id),
    )
    public_comments = fetch_one(
        cur,
        """
        SELECT COUNT(*) AS PUBLIC_COMMENT_COUNT,
               COUNT(DISTINCT TICKET_ID) AS TICKETS_WITH_PUBLIC_COMMENTS
        FROM SUPPORT.CUSTOMER_PUBLIC_COMMENTS
        WHERE ACCOUNT_ID = %s
          AND REPORTER_ID = %s
        """,
        (account_id, user_id),
    )
    return {
        "account_id": account_id,
        "user_id": user_id,
        "ticket_count": int((counts or {}).get("ticket_count") or 0),
        "open_count": int((counts or {}).get("open_count") or 0),
        "solved_count": int((counts or {}).get("solved_count") or 0),
        "tickets_with_source_conversation": int(
            (counts or {}).get("tickets_with_source_conversation") or 0
        ),
        "public_comment_count": int((public_comments or {}).get("public_comment_count") or 0),
        "tickets_with_public_comments": int(
            (public_comments or {}).get("tickets_with_public_comments") or 0
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--connection", default="servicing_setup")
    parser.add_argument("--reviewed-setup", action="store_true")
    args = parser.parse_args()
    if not args.reviewed_setup:
        raise SystemExit("Candidate discovery requires --reviewed-setup.")

    with snowflake.connector.connect(connection_name=args.connection) as conn:
        cur = conn.cursor()
        if cur is None:
            raise SystemExit("Discovery could not open a Snowflake cursor.")
        cur.execute("SELECT CURRENT_ROLE()")
        role = cur.fetchone()
        if role and role[0] in {
            "SERVICING_APP_ROLE",
            "SERVICING_MCP_RO",
            "ENTERPRISE_SERVICING_APP_ROLE",
        }:
            raise SystemExit(f"Discovery cannot run as {role[0]}.")
        cur.execute("USE SECONDARY ROLES NONE")
        cur.execute(f"USE WAREHOUSE {WAREHOUSE}")
        cur.execute(f"USE DATABASE {DATABASE}")

        multi_open = fetch_one(
            cur,
            """
            SELECT T.ACCOUNT_ID, T.REPORTER_ID, A.ACCOUNT_TYPE, A.STATUS AS ACCOUNT_STATUS,
                   U.STATUS AS USER_STATUS, COUNT(*) AS OPEN_TICKETS
            FROM SUPPORT.TICKETS T
            JOIN CRM.ACCOUNTS A ON A.ACCOUNT_ID = T.ACCOUNT_ID
            JOIN CRM.USERS U ON U.USER_ID = T.REPORTER_ID
            WHERE T.STATUS = 'open'
              AND A.ACCOUNT_TYPE = 'customer'
              AND A.STATUS = 'active'
              AND U.ROLE = 'customer'
              AND U.STATUS = 'active'
            GROUP BY T.ACCOUNT_ID, T.REPORTER_ID, A.ACCOUNT_TYPE, A.STATUS, U.STATUS
            HAVING COUNT(*) >= 2
            ORDER BY OPEN_TICKETS DESC, T.ACCOUNT_ID, T.REPORTER_ID
            LIMIT 1
            """,
        )
        resolved_public = fetch_one(
            cur,
            """
            SELECT T.ACCOUNT_ID, T.REPORTER_ID, COUNT(DISTINCT T.TICKET_ID) AS SOLVED_TICKETS,
                   COUNT(C.COMMENT_ID) AS PUBLIC_COMMENTS
            FROM SUPPORT.TICKETS T
            JOIN SUPPORT.CUSTOMER_PUBLIC_COMMENTS C
              ON C.TICKET_ID = T.TICKET_ID
             AND C.ACCOUNT_ID = T.ACCOUNT_ID
             AND C.REPORTER_ID = T.REPORTER_ID
            JOIN CRM.ACCOUNTS A ON A.ACCOUNT_ID = T.ACCOUNT_ID
            JOIN CRM.USERS U ON U.USER_ID = T.REPORTER_ID
            WHERE T.STATUS = 'solved'
              AND A.ACCOUNT_TYPE = 'customer'
              AND U.ROLE = 'customer'
              AND U.STATUS = 'active'
            GROUP BY T.ACCOUNT_ID, T.REPORTER_ID
            HAVING COUNT(DISTINCT T.TICKET_ID) >= 1
               AND COUNT(C.COMMENT_ID) >= 1
            ORDER BY PUBLIC_COMMENTS DESC, T.ACCOUNT_ID, T.REPORTER_ID
            LIMIT 1
            """,
        )
        product_issue = fetch_one(
            cur,
            """
            SELECT T.ACCOUNT_ID, T.REPORTER_ID, T.TICKET_ID, T.SUBJECT, T.STATUS
            FROM SUPPORT.TICKETS T
            JOIN CRM.ACCOUNTS A ON A.ACCOUNT_ID = T.ACCOUNT_ID
            JOIN CRM.USERS U ON U.USER_ID = T.REPORTER_ID
            WHERE A.ACCOUNT_TYPE = 'customer'
              AND U.ROLE = 'customer'
              AND U.STATUS = 'active'
              AND (
                T.SUBJECT ILIKE '%refund%'
                OR T.SUBJECT ILIKE '%checkout%'
                OR T.SUBJECT ILIKE '%payout%'
                OR T.SUBJECT ILIKE '%webhook%'
                OR T.SUBJECT ILIKE '%invoice%'
              )
            ORDER BY T.CREATED_AT DESC, T.TICKET_ID DESC
            LIMIT 1
            """,
        )
        insufficient = fetch_one(
            cur,
            """
            SELECT U.ACCOUNT_ID, U.USER_ID, A.ACCOUNT_TYPE, A.STATUS AS ACCOUNT_STATUS,
                   COUNT(T.TICKET_ID) AS TICKET_COUNT
            FROM CRM.USERS U
            JOIN CRM.ACCOUNTS A ON A.ACCOUNT_ID = U.ACCOUNT_ID
            LEFT JOIN SUPPORT.TICKETS T
              ON T.REPORTER_ID = U.USER_ID
             AND T.ACCOUNT_ID = U.ACCOUNT_ID
            WHERE U.ROLE = 'customer'
              AND U.STATUS = 'active'
              AND A.ACCOUNT_TYPE = 'customer'
              AND A.STATUS = 'active'
            GROUP BY U.ACCOUNT_ID, U.USER_ID, A.ACCOUNT_TYPE, A.STATUS
            HAVING COUNT(T.TICKET_ID) = 0
            ORDER BY U.ACCOUNT_ID, U.USER_ID
            LIMIT 1
            """,
        )
        same_org = fetch_all(
            cur,
            """
            SELECT U.ACCOUNT_ID, U.USER_ID, COUNT(T.TICKET_ID) AS TICKET_COUNT
            FROM CRM.USERS U
            JOIN CRM.ACCOUNTS A ON A.ACCOUNT_ID = U.ACCOUNT_ID
            LEFT JOIN SUPPORT.TICKETS T
              ON T.REPORTER_ID = U.USER_ID
             AND T.ACCOUNT_ID = U.ACCOUNT_ID
            WHERE U.ROLE = 'customer'
              AND U.STATUS = 'active'
              AND A.ACCOUNT_TYPE = 'customer'
              AND U.ACCOUNT_ID IN (
                SELECT ACCOUNT_ID
                FROM CRM.USERS
                WHERE ROLE = 'customer' AND STATUS = 'active' AND ACCOUNT_ID IS NOT NULL
                GROUP BY ACCOUNT_ID
                HAVING COUNT(*) >= 2
              )
            GROUP BY U.ACCOUNT_ID, U.USER_ID
            QUALIFY COUNT(*) OVER (PARTITION BY U.ACCOUNT_ID) >= 2
            ORDER BY U.ACCOUNT_ID, U.USER_ID
            LIMIT 4
            """,
        )
        different_orgs = fetch_all(
            cur,
            """
            SELECT U.ACCOUNT_ID, U.USER_ID, A.ACCOUNT_TYPE
            FROM CRM.USERS U
            JOIN CRM.ACCOUNTS A ON A.ACCOUNT_ID = U.ACCOUNT_ID
            WHERE U.ROLE = 'customer'
              AND U.STATUS = 'active'
              AND A.ACCOUNT_TYPE = 'customer'
              AND A.STATUS = 'active'
              AND U.ACCOUNT_ID IN (
                SELECT ACCOUNT_ID FROM SUPPORT.TICKETS GROUP BY ACCOUNT_ID HAVING COUNT(*) >= 1
              )
            QUALIFY ROW_NUMBER() OVER (PARTITION BY U.ACCOUNT_ID ORDER BY U.USER_ID) = 1
            ORDER BY U.ACCOUNT_ID
            LIMIT 2
            """,
        )
        conflicting = fetch_all(
            cur,
            """
            SELECT FLAG_ID, OBJECT_TYPE, OBJECT_ID, FLAG_CODE, DETAIL
            FROM SUPPORT.QUALITY_FLAGS
            ORDER BY FLAG_ID
            """,
        )
        transcript = fetch_one(
            cur,
            """
            SELECT TRANSCRIPT_ID, ACCOUNT_ID, TITLE, CALL_DATE, VISIBILITY,
                   RELIABLE_HISTORICAL_EVIDENCE
            FROM SUPPORT.CALL_TRANSCRIPTS
            WHERE RELIABLE_HISTORICAL_EVIDENCE = TRUE
            ORDER BY TRANSCRIPT_ID
            LIMIT 1
            """,
        )
        transcript_user = None
        if transcript and transcript.get("account_id"):
            transcript_user = fetch_one(
                cur,
                """
                SELECT USER_ID, ACCOUNT_ID, STATUS
                FROM CRM.USERS
                WHERE ACCOUNT_ID = %s
                  AND ROLE = 'customer'
                  AND STATUS = 'active'
                ORDER BY USER_ID
                LIMIT 1
                """,
                (transcript["account_id"],),
            )
        internal_comment = fetch_one(
            cur,
            """
            SELECT C.COMMENT_ID, V.PARENT_ID AS TICKET_ID, T.ACCOUNT_ID, T.REPORTER_ID
            FROM SUPPORT.COMMENTS C
            JOIN SUPPORT.CONVERSATIONS V ON V.CONVERSATION_ID = C.CONVERSATION_ID
            JOIN SUPPORT.TICKETS T ON T.TICKET_ID = V.PARENT_ID
            WHERE C.VISIBILITY = 'internal'
              AND V.PARENT_TYPE = 'ticket'
            ORDER BY C.COMMENT_ID
            LIMIT 1
            """,
        )
        pagination = fetch_one(
            cur,
            """
            SELECT ACCOUNT_ID, REPORTER_ID, COUNT(*) AS TICKET_COUNT
            FROM SUPPORT.TICKETS
            GROUP BY ACCOUNT_ID, REPORTER_ID
            HAVING COUNT(*) >= 100
            ORDER BY TICKET_COUNT DESC, ACCOUNT_ID, REPORTER_ID
            LIMIT 1
            """,
        )

        candidates: dict[str, Any] = {"ok": True, "candidates": {}}
        if multi_open:
            facts = reporter_facts(cur, multi_open["account_id"], multi_open["reporter_id"])
            candidates["candidates"]["active_multiple_open_tickets"] = {
                **facts,
                "account_type": multi_open["account_type"],
                "account_status": multi_open["account_status"],
                "user_status": multi_open["user_status"],
                "verified_open_tickets": int(multi_open["open_tickets"]),
                "limitations": [
                    "Ticket status is the loaded dataset snapshot.",
                    "Open-ticket count is current STATUS, not reconstructed history.",
                ],
            }
        if resolved_public:
            facts = reporter_facts(
                cur, resolved_public["account_id"], resolved_public["reporter_id"]
            )
            sample_ticket = fetch_one(
                cur,
                """
                SELECT T.TICKET_ID, T.SUBJECT, T.STATUS, COUNT(C.COMMENT_ID) AS PUBLIC_COMMENTS
                FROM SUPPORT.TICKETS T
                JOIN SUPPORT.CUSTOMER_PUBLIC_COMMENTS C
                  ON C.TICKET_ID = T.TICKET_ID
                 AND C.REPORTER_ID = T.REPORTER_ID
                WHERE T.ACCOUNT_ID = %s
                  AND T.REPORTER_ID = %s
                  AND T.STATUS = 'solved'
                GROUP BY T.TICKET_ID, T.SUBJECT, T.STATUS
                ORDER BY PUBLIC_COMMENTS DESC, T.TICKET_ID
                LIMIT 1
                """,
                (resolved_public["account_id"], resolved_public["reporter_id"]),
            )
            candidates["candidates"]["resolved_tickets_with_public_conversations"] = {
                **facts,
                "sample_ticket": sample_ticket,
                "limitations": [
                    "Public comments only. Internal comments are excluded from customer retrieval."
                ],
            }
        if product_issue:
            facts = reporter_facts(cur, product_issue["account_id"], product_issue["reporter_id"])
            matching_articles = fetch_all(
                cur,
                """
                SELECT ARTICLE_ID, TITLE
                FROM KNOWLEDGE.PUBLIC_ARTICLES
                WHERE TITLE ILIKE %s
                   OR TITLE ILIKE %s
                ORDER BY ARTICLE_ID
                LIMIT 5
                """,
                ("%invoice%", "%billing%"),
            )
            candidates["candidates"]["product_issue_with_knowledge_articles"] = {
                **facts,
                "sample_ticket_id": product_issue["ticket_id"],
                "sample_subject": product_issue["subject"],
                "sample_status": product_issue["status"],
                "matching_public_articles": matching_articles,
                "limitations": [
                    "Article match is title keyword overlap for discovery only.",
                    "Ticket-to-article relationships are not inferred in retrieval tools.",
                ],
            }
        if insufficient:
            candidates["candidates"]["insufficient_support_history"] = {
                "account_id": insufficient["account_id"],
                "user_id": insufficient["user_id"],
                "account_type": insufficient["account_type"],
                "account_status": insufficient["account_status"],
                "ticket_count": int(insufficient["ticket_count"]),
                "limitations": ["No tickets exist for this reporter on this account."],
            }
        if same_org:
            account_id = same_org[0]["account_id"]
            reporters = []
            for row in same_org:
                if row["account_id"] != account_id:
                    continue
                reporters.append(reporter_facts(cur, row["account_id"], row["user_id"]))
            other_ticket = None
            if len(reporters) >= 2:
                other_ticket = fetch_one(
                    cur,
                    """
                    SELECT TICKET_ID, REPORTER_ID, STATUS
                    FROM SUPPORT.TICKETS
                    WHERE ACCOUNT_ID = %s
                      AND REPORTER_ID = %s
                    ORDER BY TICKET_ID
                    LIMIT 1
                    """,
                    (account_id, reporters[1]["user_id"]),
                )
            candidates["candidates"]["two_reporters_same_organization"] = {
                "account_id": account_id,
                "reporters": reporters,
                "second_reporter_sample_ticket": other_ticket,
                "limitations": [
                    "Account membership does not grant access to the other reporter's tickets."
                ],
            }
        if len(different_orgs) >= 2:
            left = reporter_facts(
                cur, different_orgs[0]["account_id"], different_orgs[0]["user_id"]
            )
            right = reporter_facts(
                cur, different_orgs[1]["account_id"], different_orgs[1]["user_id"]
            )
            left_ticket = fetch_one(
                cur,
                """
                SELECT TICKET_ID FROM SUPPORT.TICKETS
                WHERE ACCOUNT_ID = %s AND REPORTER_ID = %s
                ORDER BY TICKET_ID LIMIT 1
                """,
                (left["account_id"], left["user_id"]),
            )
            candidates["candidates"]["customers_different_organizations"] = {
                "left": left,
                "right": right,
                "left_sample_ticket": left_ticket,
                "limitations": ["Cross-account ticket access must return unavailable."],
            }
        if conflicting:
            ticket_flag = next(
                (row for row in conflicting if row["object_id"] in {"TKT-119", "TKT-128"}),
                conflicting[0],
            )
            ticket_row = fetch_one(
                cur,
                """
                SELECT TICKET_ID, ACCOUNT_ID, REPORTER_ID, STATUS, SUBJECT
                FROM SUPPORT.TICKETS
                WHERE TICKET_ID = %s
                """,
                (ticket_flag["object_id"],),
            )
            candidates["candidates"]["conflicting_or_unreliable_evidence"] = {
                "quality_flags": conflicting,
                "sample_ticket": ticket_row,
                "limitations": [
                    "Unreliable transcripts stay excluded from retrieval.",
                    "Quality flags are preserved. Source records are not rewritten.",
                ],
            }
        if transcript:
            candidates["candidates"]["authorized_transcript_candidate"] = {
                "transcript_id": transcript["transcript_id"],
                "account_id": transcript["account_id"],
                "title": transcript["title"],
                "call_date": str(transcript["call_date"]),
                "visibility": transcript["visibility"],
                "reliable_historical_evidence": bool(transcript["reliable_historical_evidence"]),
                "sample_user": transcript_user,
                "limitations": [
                    "Transcript retrieval is not granted to ENTERPRISE_SERVICING_APP_ROLE in this milestone.",
                    "TRN-001 and TRN-003 remain unreliable and excluded.",
                ],
            }
        else:
            candidates["candidates"]["authorized_transcript_candidate"] = {
                "available": False,
                "limitations": ["No reliable transcript row was found."],
            }
        candidates["verification_fixtures"] = {
            "internal_comment": internal_comment,
            "pagination_reporter": pagination,
        }

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(candidates, indent=2, default=str) + "\n", encoding="utf-8")
    print(f"wrote {REPORT_PATH}")


if __name__ == "__main__":
    main()
