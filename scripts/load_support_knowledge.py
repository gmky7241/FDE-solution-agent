"""Load candidate-authored support fixtures and public knowledge documents.

Default loads are incremental and transactional. Full table replacement requires
explicit confirmation. Does not create SEARCH.RETAIL_POLICY_SEARCH.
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
    validate_journey_completeness,
    validate_knowledge_documents,
    validate_support_fixtures,
)


class SupportLoadError(Exception):
    """Fixture publication failed and the previous Snowflake rows were restored."""


SUPPORT_TABLES = (
    "SUPPORT.TICKETS",
    "SUPPORT.TICKET_EVENTS",
    "SUPPORT.TRANSCRIPTS",
    "SUPPORT.CASE_NOTES",
)
KNOWLEDGE_TABLES = (
    "SEARCH.RETAIL_POLICY_DOCUMENTS",
    "SEARCH.RETAIL_PUBLIC_CORPUS",
)


def validate_order_ownership(cur: Any, fixtures: Any) -> list[str]:
    failures: list[str] = []
    for ticket in fixtures.tickets:
        cur.execute(
            "SELECT CUSTOMER_UNIQUE_ID, ORDER_PURCHASE_TIMESTAMP FROM RETAIL.ORDER_SUMMARY WHERE ORDER_ID = %s",
            (ticket.order_id,),
        )
        row = cur.fetchone()
        if not row:
            failures.append(f"ticket {ticket.ticket_id} references missing order")
        elif row[0] != ticket.customer_unique_id:
            failures.append(f"ticket {ticket.ticket_id} order owner mismatch")
        elif not row[1] or row[1] > ticket.opened_at:
            failures.append(f"ticket {ticket.ticket_id} predates its order")
        cur.execute(
            "SELECT COUNT(*) FROM SUPPORT.TICKETS WHERE TICKET_ID = %s AND (CUSTOMER_UNIQUE_ID <> %s OR ORDER_ID <> %s)",
            (ticket.ticket_id, ticket.customer_unique_id, ticket.order_id),
        )
        if cur.fetchone()[0]:
            failures.append(f"ticket {ticket.ticket_id} cannot be reassigned")
    return failures


def _placeholders(count: int) -> str:
    return ", ".join(["%s"] * count)


def delete_ids(cur: Any, table: str, column: str, values: list[str]) -> None:
    if not values:
        return
    cur.execute(
        f"DELETE FROM {table} WHERE {column} IN ({_placeholders(len(values))})",
        tuple(values),
    )


def insert_rows(
    cur: Any, table: str, columns: tuple[str, ...], rows: list[tuple[Any, ...]]
) -> None:
    if not rows:
        return
    cur.executemany(
        f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({_placeholders(len(columns))})",
        rows,
    )


def replace_all_rows(
    cur: Any, table: str, columns: tuple[str, ...], rows: list[tuple[Any, ...]]
) -> None:
    cur.execute(f"DELETE FROM {table}")
    insert_rows(cur, table, columns, rows)


def ticket_rows(fixtures: Any) -> list[tuple[Any, ...]]:
    return [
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
    ]


def event_rows(fixtures: Any) -> list[tuple[Any, ...]]:
    return [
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
    ]


def transcript_rows(fixtures: Any) -> list[tuple[Any, ...]]:
    return [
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
    ]


def note_rows(fixtures: Any) -> list[tuple[Any, ...]]:
    return [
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
    ]


def knowledge_rows(documents: list[Any]) -> list[tuple[Any, ...]]:
    return [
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


TICKET_COLUMNS = (
    "TICKET_ID",
    "CUSTOMER_UNIQUE_ID",
    "ORDER_ID",
    "CATEGORY",
    "SUBJECT",
    "OPENED_AT",
    "DATA_ORIGIN",
)
EVENT_COLUMNS = (
    "EVENT_ID",
    "TICKET_ID",
    "CUSTOMER_UNIQUE_ID",
    "OCCURRED_AT",
    "STATUS",
    "EVENT_TYPE",
    "CUSTOMER_SUMMARY",
    "DATA_ORIGIN",
)
TRANSCRIPT_COLUMNS = (
    "INTERACTION_ID",
    "TICKET_ID",
    "CUSTOMER_UNIQUE_ID",
    "INTERACTION_TS",
    "TRANSCRIPT_TEXT",
    "VISIBILITY",
    "DATA_ORIGIN",
)
NOTE_COLUMNS = (
    "NOTE_ID",
    "TICKET_ID",
    "CUSTOMER_UNIQUE_ID",
    "NOTE_TS",
    "NOTE_TEXT",
    "VISIBILITY",
    "DATA_ORIGIN",
)
KNOWLEDGE_COLUMNS = (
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


def load_support_rows(cur: Any, fixtures: Any, replace_all: bool) -> None:
    tickets = ticket_rows(fixtures)
    events = event_rows(fixtures)
    transcripts = transcript_rows(fixtures)
    notes = note_rows(fixtures)
    if replace_all:
        replace_all_rows(cur, "SUPPORT.CASE_NOTES", NOTE_COLUMNS, notes)
        replace_all_rows(cur, "SUPPORT.TRANSCRIPTS", TRANSCRIPT_COLUMNS, transcripts)
        replace_all_rows(cur, "SUPPORT.TICKET_EVENTS", EVENT_COLUMNS, events)
        replace_all_rows(cur, "SUPPORT.TICKETS", TICKET_COLUMNS, tickets)
        return
    ticket_ids = [ticket.ticket_id for ticket in fixtures.tickets]
    delete_ids(cur, "SUPPORT.CASE_NOTES", "TICKET_ID", ticket_ids)
    delete_ids(cur, "SUPPORT.TRANSCRIPTS", "TICKET_ID", ticket_ids)
    delete_ids(cur, "SUPPORT.TICKET_EVENTS", "TICKET_ID", ticket_ids)
    delete_ids(cur, "SUPPORT.TICKETS", "TICKET_ID", ticket_ids)
    insert_rows(cur, "SUPPORT.TICKETS", TICKET_COLUMNS, tickets)
    insert_rows(cur, "SUPPORT.TICKET_EVENTS", EVENT_COLUMNS, events)
    insert_rows(cur, "SUPPORT.TRANSCRIPTS", TRANSCRIPT_COLUMNS, transcripts)
    insert_rows(cur, "SUPPORT.CASE_NOTES", NOTE_COLUMNS, notes)


def load_knowledge_rows(cur: Any, documents: list[Any], replace_all: bool) -> None:
    if validate_knowledge_documents(documents):
        raise SupportLoadError("Invalid public knowledge; run the local validator.")
    rows = knowledge_rows(documents)
    if replace_all:
        replace_all_rows(cur, "SEARCH.RETAIL_PUBLIC_CORPUS", KNOWLEDGE_COLUMNS, rows)
        replace_all_rows(cur, "SEARCH.RETAIL_POLICY_DOCUMENTS", KNOWLEDGE_COLUMNS, rows)
        return
    source_ids = [document.source_id for document in documents]
    # A source ID names one version. Permit corrections, not reassignment.
    for doc in documents:
        cur.execute(
            """
            SELECT COUNT(*) FROM SEARCH.RETAIL_POLICY_DOCUMENTS
            WHERE SOURCE_ID = %s AND (DOC_TYPE <> %s OR VERSION <> %s
              OR COALESCE(POLICY_ID, TITLE) <> %s
              OR PRODUCT_CATEGORY IS DISTINCT FROM %s OR PRODUCT_ID IS DISTINCT FROM %s)
        """,
            (
                doc.source_id,
                doc.doc_type,
                doc.version,
                doc.policy_id or doc.title,
                doc.product_category,
                doc.product_id,
            ),
        )
        if cur.fetchone()[0]:
            raise SupportLoadError("Source ID already belongs to a different version or scope")
    delete_ids(cur, "SEARCH.RETAIL_PUBLIC_CORPUS", "SOURCE_ID", source_ids)
    delete_ids(cur, "SEARCH.RETAIL_POLICY_DOCUMENTS", "SOURCE_ID", source_ids)
    insert_rows(cur, "SEARCH.RETAIL_POLICY_DOCUMENTS", KNOWLEDGE_COLUMNS, rows)
    insert_rows(cur, "SEARCH.RETAIL_PUBLIC_CORPUS", KNOWLEDGE_COLUMNS, rows)


def as_int(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        raise SupportLoadError(f"Expected a numeric query result, got {value!r}")
    return int(value)


def existing_row_count(cur: Any) -> int:
    total = 0
    for table in SUPPORT_TABLES + KNOWLEDGE_TABLES:
        total += as_int(fetch_value(cur, f"SELECT COUNT(*) FROM {table}") or 0)
    return total


def publish_fixtures(
    conn: Any,
    cur: Any,
    fixtures: Any,
    documents: list[Any],
    replace_all: bool,
) -> dict[str, object]:
    try:
        if fixtures is not None:
            load_support_rows(cur, fixtures, replace_all)
        elif replace_all:
            raise SupportLoadError("Knowledge-only loads must be incremental")
        load_knowledge_rows(cur, documents, replace_all)
        # Include versions retained by incremental loads, not only incoming files.
        cur.execute("""
            SELECT COUNT(*) FROM SEARCH.RETAIL_POLICY_DOCUMENTS a
            JOIN SEARCH.RETAIL_POLICY_DOCUMENTS b ON a.DOC_TYPE = b.DOC_TYPE
              AND COALESCE(a.POLICY_ID,a.TITLE) = COALESCE(b.POLICY_ID,b.TITLE)
              AND a.PRODUCT_ID IS NOT DISTINCT FROM b.PRODUCT_ID
              AND a.PRODUCT_CATEGORY IS NOT DISTINCT FROM b.PRODUCT_CATEGORY
              AND a.SOURCE_ID < b.SOURCE_ID
            WHERE a.VERSION = b.VERSION OR (
              (a.EFFECTIVE_TO IS NULL OR b.EFFECTIVE_FROM <= a.EFFECTIVE_TO)
              AND (b.EFFECTIVE_TO IS NULL OR a.EFFECTIVE_FROM <= b.EFFECTIVE_TO))
        """)
        if cur.fetchone()[0]:
            raise SupportLoadError("Duplicate or overlapping stored document versions")
        counts = {
            "tickets": fetch_value(cur, "SELECT COUNT(*) FROM SUPPORT.TICKETS")
            if fixtures is not None
            else None,
            "knowledge_documents": fetch_value(
                cur, "SELECT COUNT(*) FROM SEARCH.RETAIL_PUBLIC_DOCUMENTS"
            ),
            "replace_all": replace_all,
        }
        conn.commit()
    except Exception as exc:
        conn.rollback()
        raise SupportLoadError(
            "Support fixture load failed and the previous rows were restored."
        ) from exc
    return counts


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--knowledge-only",
        action="store_true",
        help="Incremental public documents only; do not load private support records",
    )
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
        "--replace-all",
        action="store_true",
        help="Replace every support and knowledge row. Requires --confirm-replace.",
    )
    parser.add_argument(
        "--confirm-replace",
        action="store_true",
        help="Required with --replace-all after reviewing the current loaded journeys.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.knowledge_only and args.replace_all:
        raise SystemExit("Knowledge-only publication does not permit --replace-all.")
    if args.connection == "servicing_app":
        raise SystemExit("Support load cannot use the servicing_app connection.")
    if args.replace_all and not args.confirm_replace:
        raise SystemExit("Full replacement requires --replace-all and --confirm-replace.")
    if args.confirm_replace and not args.replace_all:
        raise SystemExit("--confirm-replace is valid only with --replace-all.")
    try:
        fixtures = None if args.knowledge_only else load_support_fixtures()
        documents = load_knowledge_documents()
    except (OSError, ValueError, ValidationError, json.JSONDecodeError) as exc:
        raise SystemExit(str(exc)) from exc
    if (fixtures is not None and not fixtures.tickets) or not documents:
        raise SystemExit(
            "Candidate-authored support fixtures and knowledge documents are still pending."
        )
    failures = validate_knowledge_documents(documents)
    if fixtures is not None:
        failures += validate_support_fixtures(fixtures) + validate_journey_completeness(fixtures)
    if failures:
        raise SystemExit(json.dumps({"ok": False, "failures": failures}, indent=2))
    conn = snowflake.connector.connect(connection_name=args.connection, autocommit=False)
    try:
        with conn.cursor() as cur:
            require_setup_session(cur, args.reviewed_setup)
            ownership_failures = (
                validate_order_ownership(cur, fixtures) if fixtures is not None else []
            )
            if ownership_failures:
                raise SystemExit(
                    json.dumps({"ok": False, "failures": ownership_failures}, indent=2)
                )
            if args.replace_all and existing_row_count(cur) and not args.confirm_replace:
                raise SystemExit("Full replacement requires --confirm-replace.")
            counts = publish_fixtures(conn, cur, fixtures, documents, args.replace_all)
    except SupportLoadError as exc:
        raise SystemExit(str(exc)) from exc
    except Exception:
        conn.rollback()
        raise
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
