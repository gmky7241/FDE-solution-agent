"""Customer-scoped ticket and history tools."""

from __future__ import annotations

from typing import Any

from servicing_agent.models.ticket import Ticket
from servicing_agent.services.snowflake import fetch_all, fetch_one
from servicing_agent.tools.customer import assert_session_customer


def lookup_tickets(conn: Any, customer_id: str) -> list[dict[str, Any]]:
    customer_id = assert_session_customer(customer_id)
    return fetch_all(
        conn,
        """
        SELECT TICKET_ID, STATUS, CATEGORY, SUBJECT, OPENED_AT, LAST_UPDATED, DATA_ORIGIN
        FROM CORE.TICKETS
        WHERE CUSTOMER_ID = %s
        ORDER BY LAST_UPDATED DESC
        """,
        (customer_id,),
    )


def lookup_ticket(conn: Any, customer_id: str, ticket_id: str) -> dict[str, Any] | None:
    customer_id = assert_session_customer(customer_id)
    row = fetch_one(
        conn,
        """
        SELECT TICKET_ID, STATUS, CATEGORY, SUBJECT, OPENED_AT, LAST_UPDATED, DATA_ORIGIN
        FROM CORE.TICKETS
        WHERE CUSTOMER_ID = %s AND TICKET_ID = %s
        """,
        (customer_id, ticket_id),
    )
    return Ticket.model_validate(row).model_dump() if row else None


def lookup_history(conn: Any, customer_id: str, ticket_id: str | None = None) -> dict[str, Any]:
    customer_id = assert_session_customer(customer_id)
    transcript_sql = """
        SELECT INTERACTION_ID, TICKET_ID, INTERACTION_TS, TRANSCRIPT_TEXT, VISIBILITY, DATA_ORIGIN
        FROM CORE.TRANSCRIPTS
        WHERE CUSTOMER_ID = %s
    """
    note_sql = """
        SELECT NOTE_ID, TICKET_ID, NOTE_TS, NOTE_TEXT, VISIBILITY, DATA_ORIGIN
        FROM CORE.CASE_NOTES
        WHERE CUSTOMER_ID = %s
    """
    params: list[Any] = [customer_id]
    if ticket_id:
        transcript_sql += " AND TICKET_ID = %s"
        note_sql += " AND TICKET_ID = %s"
        params.append(ticket_id)
    transcript_sql += " ORDER BY INTERACTION_TS"
    note_sql += " ORDER BY NOTE_TS"
    return {
        "transcripts": fetch_all(conn, transcript_sql, tuple(params)),
        "case_notes": fetch_all(conn, note_sql, tuple(params)),
    }
