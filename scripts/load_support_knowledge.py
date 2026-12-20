"""Load candidate-authored support fixtures and public knowledge documents.

Refuses empty pending content. Does not create SEARCH.RETAIL_POLICY_SEARCH.
"""

from __future__ import annotations

import argparse
import json
from typing import Any

import snowflake.connector
from pydantic import ValidationError

from setup_support_knowledge import fetch_value, require_setup_session
from support_knowledge import (
    load_knowledge_documents,
    load_support_fixtures,
    pending_business_content,
    validate_knowledge_documents,
    validate_support_fixtures,
)


def _order_owner(cur: Any, order_id: str) -> str | None:
    cur.execute(
        "SELECT CUSTOMER_UNIQUE_ID FROM RETAIL.ORDER_SUMMARY WHERE ORDER_ID = %s",
        (order_id,),
    )
    row = cur.fetchone()
    return None if row is None else str(row[0])


def validate_order_ownership(cur: Any, fixtures: Any) -> list[str]:
    failures: list[str] = []
    for ticket in fixtures.tickets:
        owner = _order_owner(cur, ticket.order_id)
        if owner is None:
            failures.append(f"ticket {ticket.ticket_id} references missing order")
        elif owner != ticket.customer_unique_id:
            failures.append(f"ticket {ticket.ticket_id} order owner mismatch")
    return failures


def replace_rows(
    cur: Any, table: str, columns: tuple[str, ...], rows: list[tuple[Any, ...]]
) -> None:
    cur.execute(f"DELETE FROM {table}")
    if not rows:
        return
    placeholders = ", ".join(["%s"] * len(columns))
    cur.executemany(
        f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})",
        rows,
    )


def load_support_rows(cur: Any, fixtures: Any) -> None:
    replace_rows(
        cur,
        "SUPPORT.TICKETS",
        (
            "TICKET_ID",
            "CUSTOMER_UNIQUE_ID",
            "ORDER_ID",
            "CATEGORY",
            "SUBJECT",
            "OPENED_AT",
            "DATA_ORIGIN",
        ),
        [
            (
                ticket.ticket_id,
                ticket.customer_unique_id,
                ticket.order_id,
                ticket.category,
                ticket.subject,
                ticket.opened_at,
                ticket.data_origin,
            )
            for ticket in fixtures.tickets
        ],
    )
    replace_rows(
        cur,
        "SUPPORT.TICKET_EVENTS",
        (
            "EVENT_ID",
            "TICKET_ID",
            "CUSTOMER_UNIQUE_ID",
            "OCCURRED_AT",
            "STATUS",
            "EVENT_TYPE",
            "CUSTOMER_SUMMARY",
            "DATA_ORIGIN",
        ),
        [
            (
                event.event_id,
                event.ticket_id,
                event.customer_unique_id,
                event.occurred_at,
                event.status,
                event.event_type,
                event.customer_summary,
                event.data_origin,
            )
            for event in fixtures.ticket_events
        ],
    )
    replace_rows(
        cur,
        "SUPPORT.TRANSCRIPTS",
        (
            "INTERACTION_ID",
            "TICKET_ID",
            "CUSTOMER_UNIQUE_ID",
            "INTERACTION_TS",
            "TRANSCRIPT_TEXT",
            "VISIBILITY",
            "DATA_ORIGIN",
        ),
        [
            (
                transcript.interaction_id,
                transcript.ticket_id,
                transcript.customer_unique_id,
                transcript.interaction_ts,
                transcript.transcript_text,
                transcript.visibility,
                transcript.data_origin,
            )
            for transcript in fixtures.transcripts
        ],
    )
    replace_rows(
        cur,
        "SUPPORT.CASE_NOTES",
        (
            "NOTE_ID",
            "TICKET_ID",
            "CUSTOMER_UNIQUE_ID",
            "NOTE_TS",
            "NOTE_TEXT",
            "VISIBILITY",
            "DATA_ORIGIN",
        ),
        [
            (
                note.note_id,
                note.ticket_id,
                note.customer_unique_id,
                note.note_ts,
                note.note_text,
                note.visibility,
                note.data_origin,
            )
            for note in fixtures.case_notes
        ],
    )


def load_knowledge_rows(cur: Any, documents: list[Any]) -> None:
    columns = (
        "SOURCE_ID",
        "DOC_TYPE",
        "POLICY_ID",
        "TITLE",
        "VERSION",
        "EFFECTIVE_FROM",
        "EFFECTIVE_TO",
        "VISIBILITY",
        "PRODUCT_CATEGORY",
        "PRODUCT_ID",
        "CHUNK_TEXT",
        "DATA_ORIGIN",
    )
    rows = [
        (
            document.source_id,
            document.doc_type,
            document.policy_id,
            document.title,
            document.version,
            document.effective_from,
            document.effective_to,
            document.visibility,
            document.product_category,
            document.product_id,
            document.chunk_text,
            document.data_origin,
        )
        for document in documents
        if document.visibility == "PUBLIC"
    ]
    replace_rows(cur, "SEARCH.RETAIL_POLICY_DOCUMENTS", columns, rows)
    replace_rows(cur, "SEARCH.RETAIL_PUBLIC_CORPUS", columns, rows)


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
        raise SystemExit("Support load cannot use the servicing_app connection.")
    pending = pending_business_content()
    if pending["support_fixtures_pending"] or pending["knowledge_documents_pending"]:
        raise SystemExit(
            "Candidate-authored support fixtures and knowledge documents are still pending."
        )
    try:
        fixtures = load_support_fixtures()
        documents = load_knowledge_documents()
    except (OSError, ValueError, ValidationError, json.JSONDecodeError) as exc:
        raise SystemExit(str(exc)) from exc
    failures = validate_support_fixtures(fixtures) + validate_knowledge_documents(documents)
    if failures:
        raise SystemExit(json.dumps({"ok": False, "failures": failures}, indent=2))
    conn = snowflake.connector.connect(connection_name=args.connection)
    try:
        with conn.cursor() as cur:
            require_setup_session(cur, args.reviewed_setup)
            ownership_failures = validate_order_ownership(cur, fixtures)
            if ownership_failures:
                raise SystemExit(
                    json.dumps({"ok": False, "failures": ownership_failures}, indent=2)
                )
            load_support_rows(cur, fixtures)
            load_knowledge_rows(cur, documents)
            counts = {
                "tickets": fetch_value(cur, "SELECT COUNT(*) FROM SUPPORT.TICKETS"),
                "knowledge_documents": fetch_value(
                    cur, "SELECT COUNT(*) FROM SEARCH.RETAIL_PUBLIC_DOCUMENTS"
                ),
            }
    finally:
        conn.close()
    print(
        json.dumps(
            {"ok": True, "created_search_service": False, "counts": counts},
            indent=2,
            default=str,
        )
    )


if __name__ == "__main__":
    main()
