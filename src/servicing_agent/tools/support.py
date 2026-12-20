"""Customer-scoped synthetic support retrieval.

Ticket ownership is enforced in SQL. Customer tools return only CUSTOMER-visible
records at or before the session as-of time. Unauthorized ticket IDs are unavailable.
"""

from __future__ import annotations

from typing import Any

from servicing_agent.models.retail import RetailSession, UnavailableRecord
from servicing_agent.models.support import SupportInteraction, SupportTicket, TicketEvent
from servicing_agent.services.snowflake import fetch_all, fetch_one

UNAVAILABLE_TICKET = UnavailableRecord(record_type="ticket")

TICKET_SELECT = """
SELECT
  T.TICKET_ID,
  T.CUSTOMER_UNIQUE_ID,
  T.ORDER_ID,
  T.CATEGORY,
  T.SUBJECT,
  T.OPENED_AT,
  E.STATUS AS VISIBLE_STATUS,
  E.OCCURRED_AT AS VISIBLE_STATUS_AT,
  T.DATA_ORIGIN
FROM SUPPORT.CUSTOMER_TICKETS T
JOIN RETAIL.ORDER_SUMMARY O
  ON O.ORDER_ID = T.ORDER_ID
 AND O.CUSTOMER_UNIQUE_ID = T.CUSTOMER_UNIQUE_ID
LEFT JOIN (
  SELECT TICKET_ID, STATUS, OCCURRED_AT
  FROM SUPPORT.CUSTOMER_TICKET_EVENTS
  WHERE CUSTOMER_UNIQUE_ID = %s
    AND OCCURRED_AT <= %s
  QUALIFY ROW_NUMBER() OVER (
    PARTITION BY TICKET_ID ORDER BY OCCURRED_AT DESC, EVENT_ID DESC
  ) = 1
) E
  ON E.TICKET_ID = T.TICKET_ID
"""


def _owned_visible_ticket(
    conn: Any, session: RetailSession, ticket_id: str
) -> dict[str, Any] | None:
    return fetch_one(
        conn,
        TICKET_SELECT
        + """
        WHERE T.TICKET_ID = %s
          AND T.CUSTOMER_UNIQUE_ID = %s
          AND T.OPENED_AT <= %s
          AND O.ORDER_PURCHASE_TIMESTAMP <= %s
        """,
        (
            session.customer_unique_id,
            session.as_of,
            ticket_id,
            session.customer_unique_id,
            session.as_of,
            session.as_of,
        ),
    )


def list_tickets(
    conn: Any, session: RetailSession, order_id: str | None = None
) -> list[SupportTicket]:
    rows = fetch_all(
        conn,
        TICKET_SELECT
        + """
        WHERE T.CUSTOMER_UNIQUE_ID = %s
          AND T.OPENED_AT <= %s
          AND O.ORDER_PURCHASE_TIMESTAMP <= %s
          AND (%s IS NULL OR T.ORDER_ID = %s)
        ORDER BY T.OPENED_AT DESC, T.TICKET_ID
        """,
        (
            session.customer_unique_id,
            session.as_of,
            session.customer_unique_id,
            session.as_of,
            session.as_of,
            order_id,
            order_id,
        ),
    )
    return [SupportTicket.model_validate(row) for row in rows]


def get_ticket(
    conn: Any, session: RetailSession, ticket_id: str
) -> SupportTicket | UnavailableRecord:
    row = _owned_visible_ticket(conn, session, ticket_id)
    if row is None:
        return UNAVAILABLE_TICKET
    return SupportTicket.model_validate(row)


def get_ticket_events(
    conn: Any, session: RetailSession, ticket_id: str
) -> list[TicketEvent] | UnavailableRecord:
    if _owned_visible_ticket(conn, session, ticket_id) is None:
        return UNAVAILABLE_TICKET
    rows = fetch_all(
        conn,
        """
        SELECT EVENT_ID, TICKET_ID, CUSTOMER_UNIQUE_ID, OCCURRED_AT, STATUS,
               EVENT_TYPE, CUSTOMER_SUMMARY, DATA_ORIGIN
        FROM SUPPORT.CUSTOMER_TICKET_EVENTS
        WHERE TICKET_ID = %s
          AND CUSTOMER_UNIQUE_ID = %s
          AND OCCURRED_AT <= %s
        ORDER BY OCCURRED_AT, EVENT_ID
        """,
        (ticket_id, session.customer_unique_id, session.as_of),
    )
    return [TicketEvent.model_validate(row) for row in rows]


def get_interactions(
    conn: Any, session: RetailSession, ticket_id: str
) -> list[SupportInteraction] | UnavailableRecord:
    if _owned_visible_ticket(conn, session, ticket_id) is None:
        return UNAVAILABLE_TICKET
    transcripts = fetch_all(
        conn,
        """
        SELECT INTERACTION_ID AS RECORD_ID, TICKET_ID, CUSTOMER_UNIQUE_ID,
               INTERACTION_TS AS OCCURRED_AT, TRANSCRIPT_TEXT AS TEXT,
               VISIBILITY, DATA_ORIGIN
        FROM SUPPORT.CUSTOMER_TRANSCRIPTS
        WHERE TICKET_ID = %s
          AND CUSTOMER_UNIQUE_ID = %s
          AND VISIBILITY = 'CUSTOMER'
          AND INTERACTION_TS <= %s
        """,
        (ticket_id, session.customer_unique_id, session.as_of),
    )
    notes = fetch_all(
        conn,
        """
        SELECT NOTE_ID AS RECORD_ID, TICKET_ID, CUSTOMER_UNIQUE_ID,
               NOTE_TS AS OCCURRED_AT, NOTE_TEXT AS TEXT, VISIBILITY, DATA_ORIGIN
        FROM SUPPORT.CUSTOMER_CASE_NOTES
        WHERE TICKET_ID = %s
          AND CUSTOMER_UNIQUE_ID = %s
          AND VISIBILITY = 'CUSTOMER'
          AND NOTE_TS <= %s
        """,
        (ticket_id, session.customer_unique_id, session.as_of),
    )
    interactions = [
        SupportInteraction.model_validate({**row, "record_type": "transcript"})
        for row in transcripts
    ]
    interactions.extend(
        SupportInteraction.model_validate({**row, "record_type": "case_note"}) for row in notes
    )
    interactions.sort(key=lambda item: (item.occurred_at, item.record_id))
    return interactions
