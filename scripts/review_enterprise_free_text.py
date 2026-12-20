"""Scan customer-visible Maple free text for cross-account and sensitive references.

Uses the reviewed setup connection. Findings stay in an ignored report.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import snowflake.connector

from enterprise_maple import DATABASE, WAREHOUSE

ROOT = Path(__file__).resolve().parents[1]
REPORT_PATH = ROOT / "data" / "processed" / "enterprise_free_text_review.json"


def fetch_all(cur: Any, sql: str) -> list[dict[str, Any]]:
    cur.execute(sql)
    columns = [col[0].lower() for col in cur.description]
    return [dict(zip(columns, row, strict=True)) for row in cur.fetchall()]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--connection", default="servicing_setup")
    parser.add_argument("--reviewed-setup", action="store_true")
    args = parser.parse_args()
    if not args.reviewed_setup:
        raise SystemExit("Free-text review requires --reviewed-setup.")

    with snowflake.connector.connect(connection_name=args.connection) as conn:
        cur = conn.cursor()
        if cur is None:
            raise SystemExit("Free-text review could not open a Snowflake cursor.")
        cur.execute("USE SECONDARY ROLES NONE")
        cur.execute(f"USE WAREHOUSE {WAREHOUSE}")
        cur.execute(f"USE DATABASE {DATABASE}")
        ticket_account_refs = fetch_all(
            cur,
            """
            SELECT TICKET_ID, ACCOUNT_ID, REPORTER_ID
            FROM SUPPORT.TICKETS
            WHERE DESCRIPTION LIKE '%ACC-%'
               OR SUBJECT LIKE '%ACC-%'
            ORDER BY TICKET_ID
            LIMIT 50
            """,
        )
        ticket_ticket_refs = fetch_all(
            cur,
            """
            SELECT TICKET_ID, ACCOUNT_ID, REPORTER_ID, SUBJECT
            FROM SUPPORT.TICKETS
            WHERE DESCRIPTION LIKE '%TKT-%'
               OR SUBJECT LIKE '%TKT-%'
            ORDER BY TICKET_ID
            LIMIT 50
            """,
        )
        comment_account_refs = fetch_all(
            cur,
            """
            SELECT COMMENT_ID, TICKET_ID, ACCOUNT_ID, REPORTER_ID
            FROM SUPPORT.CUSTOMER_PUBLIC_COMMENTS
            WHERE BODY LIKE '%ACC-%'
            ORDER BY COMMENT_ID
            LIMIT 50
            """,
        )
        comment_ticket_refs = fetch_all(
            cur,
            """
            SELECT COMMENT_ID, TICKET_ID, ACCOUNT_ID, REPORTER_ID
            FROM SUPPORT.CUSTOMER_PUBLIC_COMMENTS
            WHERE BODY LIKE '%TKT-%'
            ORDER BY COMMENT_ID
            LIMIT 50
            """,
        )
        commercial_refs = fetch_all(
            cur,
            """
            SELECT TICKET_ID, ACCOUNT_ID
            FROM SUPPORT.TICKETS
            WHERE DESCRIPTION ILIKE '% ARR %'
               OR DESCRIPTION ILIKE '% MRR %'
               OR DESCRIPTION ILIKE '%opportunity%'
            ORDER BY TICKET_ID
            LIMIT 50
            """,
        )
        contract_wording = fetch_all(
            cur,
            """
            SELECT COUNT(*) AS HIT_COUNT
            FROM SUPPORT.TICKETS
            WHERE DESCRIPTION ILIKE '%contract%'
            """,
        )

    payload = {
        "ok": True,
        "ticket_account_references": ticket_account_refs,
        "ticket_ticket_references": ticket_ticket_refs,
        "public_comment_account_references": comment_account_refs,
        "public_comment_ticket_references": comment_ticket_refs,
        "ticket_commercial_keyword_hits": commercial_refs,
        "ticket_contract_wording_count": int((contract_wording[0] or {}).get("hit_count") or 0)
        if contract_wording
        else 0,
        "retrieval_handling": (
            "Customer tools redact foreign ACC- identifiers and ticket identifiers "
            "the session reporter does not own. Customer ticket wording that mentions "
            "contracts is retained; CRM contract objects stay ungranted."
        ),
    }
    REPORT_PATH.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")
    print(f"wrote {REPORT_PATH}")
    print(
        f"ticket_account_refs={len(ticket_account_refs)} "
        f"ticket_ticket_refs={len(ticket_ticket_refs)} "
        f"comment_account_refs={len(comment_account_refs)} "
        f"comment_ticket_refs={len(comment_ticket_refs)} "
        f"commercial_hits={len(commercial_refs)}"
    )


if __name__ == "__main__":
    main()
