"""Reporter-scoped Maple retrieval tools.

Session identity comes from EnterpriseSession. Tools never accept or override
account_id, user_id, or authorization scope. Organization membership does not
grant access to every ticket in the account.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from servicing_agent.models.enterprise import (
    AccountProfile,
    EnterpriseSession,
    LatestTicketUpdate,
    PublicComment,
    SessionRejected,
    TicketConversation,
    TicketDetails,
    TicketPage,
    TicketSummary,
    UnavailableRecord,
)
from servicing_agent.services.snowflake import fetch_all, fetch_one, fetch_value

UNAVAILABLE_TICKET = UnavailableRecord(record_type="ticket")
UNAVAILABLE_ACCOUNT = UnavailableRecord(record_type="account")
REJECTED_SESSION = SessionRejected()

DEFAULT_PAGE_SIZE = 10
MAX_PAGE_SIZE = 25
ACCOUNT_REF = re.compile(r"\bACC-\d+\b")
TICKET_REF = re.compile(r"\bTKT-\d+\b")
SNAPSHOT_LIMITATION = (
    "Ticket status is the loaded dataset snapshot. Historical status events are not available."
)


def _page_bounds(page: int, page_size: int) -> tuple[int, int]:
    safe_page = max(page, 1)
    safe_size = min(max(page_size, 1), MAX_PAGE_SIZE)
    return safe_page, safe_size


def session_is_authorized(conn: Any, session: EnterpriseSession) -> bool:
    if session.authorization_scope != "reporter":
        return False
    row = fetch_one(
        conn,
        """
        SELECT USER_ID, ACCOUNT_ID, ROLE, STATUS
        FROM CRM.CUSTOMER_USER_MEMBERSHIP
        WHERE USER_ID = %s
          AND ACCOUNT_ID = %s
          AND ROLE = 'customer'
          AND STATUS = 'active'
        """,
        (session.user_id, session.account_id),
    )
    return row is not None


def _as_of_clause(column: str, session: EnterpriseSession) -> tuple[str, tuple[Any, ...]]:
    if session.as_of is None:
        return "", ()
    return f" AND {column} <= %s", (session.as_of,)


def _owned_ticket_row(
    conn: Any, session: EnterpriseSession, ticket_id: str
) -> dict[str, Any] | None:
    if not ticket_id or not session_is_authorized(conn, session):
        return None
    as_of_sql, as_of_params = _as_of_clause("CREATED_AT", session)
    return fetch_one(
        conn,
        f"""
        SELECT TICKET_ID, ACCOUNT_ID, REPORTER_ID, SUBJECT, DESCRIPTION, PRIORITY,
               STATUS, TICKET_TYPE, CHANNEL, CREATED_AT, RESOLVED_AT, SOURCE_CONVERSATION_ID
        FROM SUPPORT.CUSTOMER_TICKETS
        WHERE TICKET_ID = %s
          AND ACCOUNT_ID = %s
          AND REPORTER_ID = %s
          {as_of_sql}
        """,
        (ticket_id, session.account_id, session.user_id, *as_of_params),
    )


def _quality_flags(conn: Any, object_type: str, object_id: str) -> list[str]:
    rows = fetch_all(
        conn,
        """
        SELECT FLAG_CODE
        FROM SUPPORT.CUSTOMER_QUALITY_FLAGS
        WHERE OBJECT_TYPE = %s
          AND OBJECT_ID = %s
        ORDER BY FLAG_CODE
        """,
        (object_type, object_id),
    )
    return [str(row["flag_code"]) for row in rows]


def _owned_ticket_ids(conn: Any, session: EnterpriseSession, ticket_ids: set[str]) -> set[str]:
    if not ticket_ids:
        return set()
    placeholders = ", ".join(["%s"] * len(ticket_ids))
    rows = fetch_all(
        conn,
        f"""
        SELECT TICKET_ID
        FROM SUPPORT.CUSTOMER_TICKETS
        WHERE ACCOUNT_ID = %s
          AND REPORTER_ID = %s
          AND TICKET_ID IN ({placeholders})
        """,
        (session.account_id, session.user_id, *sorted(ticket_ids)),
    )
    return {str(row["ticket_id"]) for row in rows}


def sanitize_customer_text(
    conn: Any, session: EnterpriseSession, text: str | None
) -> tuple[str | None, list[str]]:
    if text is None:
        return None, []
    limitations: list[str] = []
    cleaned = text
    foreign_accounts = {
        match.group(0)
        for match in ACCOUNT_REF.finditer(text)
        if match.group(0) != session.account_id
    }
    if foreign_accounts:
        for account_id in sorted(foreign_accounts):
            cleaned = cleaned.replace(account_id, "[redacted-account]")
        limitations.append("cross_account_reference_redacted")
    cited_tickets = {match.group(0) for match in TICKET_REF.finditer(text)}
    owned = _owned_ticket_ids(conn, session, cited_tickets)
    foreign_tickets = cited_tickets - owned
    if foreign_tickets:
        for ticket_id in sorted(foreign_tickets):
            cleaned = cleaned.replace(ticket_id, "[redacted-ticket]")
        limitations.append("unauthorized_ticket_reference_redacted")
    return cleaned, limitations


def get_account_profile(
    conn: Any, session: EnterpriseSession
) -> AccountProfile | UnavailableRecord | SessionRejected:
    if not session_is_authorized(conn, session):
        return REJECTED_SESSION
    row = fetch_one(
        conn,
        """
        SELECT ACCOUNT_ID, ACCOUNT_NAME, ACCOUNT_TYPE, INDUSTRY, COUNTRY, REGION, STATUS
        FROM CRM.CUSTOMER_ACCOUNT_PROFILE
        WHERE ACCOUNT_ID = %s
        """,
        (session.account_id,),
    )
    if row is None:
        return UNAVAILABLE_ACCOUNT
    return AccountProfile.model_validate(row)


def list_my_tickets(
    conn: Any,
    session: EnterpriseSession,
    *,
    page: int = 1,
    page_size: int = DEFAULT_PAGE_SIZE,
    status: str | None = None,
    priority: str | None = None,
) -> TicketPage | SessionRejected:
    if not session_is_authorized(conn, session):
        return REJECTED_SESSION
    page, page_size = _page_bounds(page, page_size)
    as_of_sql, as_of_params = _as_of_clause("CREATED_AT", session)
    filters = ""
    filter_params: list[Any] = []
    if status:
        filters += " AND STATUS = %s"
        filter_params.append(status)
    if priority:
        filters += " AND PRIORITY = %s"
        filter_params.append(priority)
    params: tuple[Any, ...] = (
        session.account_id,
        session.user_id,
        *as_of_params,
        *filter_params,
    )
    total = int(
        fetch_value(
            conn,
            f"""
            SELECT COUNT(*)
            FROM SUPPORT.CUSTOMER_TICKETS
            WHERE ACCOUNT_ID = %s
              AND REPORTER_ID = %s
              {as_of_sql}
              {filters}
            """,
            params,
        )
        or 0
    )
    offset = (page - 1) * page_size
    rows = fetch_all(
        conn,
        f"""
        SELECT TICKET_ID, ACCOUNT_ID, REPORTER_ID, SUBJECT, PRIORITY, STATUS,
               TICKET_TYPE, CHANNEL, CREATED_AT, RESOLVED_AT
        FROM SUPPORT.CUSTOMER_TICKETS
        WHERE ACCOUNT_ID = %s
          AND REPORTER_ID = %s
          {as_of_sql}
          {filters}
        ORDER BY CREATED_AT DESC, TICKET_ID DESC
        LIMIT %s OFFSET %s
        """,
        (*params, page_size, offset),
    )
    tickets = []
    for row in rows:
        subject, _ = sanitize_customer_text(conn, session, row.get("subject"))
        tickets.append(
            TicketSummary(
                ticket_id=row["ticket_id"],
                account_id=row["account_id"],
                reporter_id=row["reporter_id"],
                subject=subject,
                priority=row.get("priority"),
                status=row.get("status"),
                ticket_type=row.get("ticket_type"),
                channel=row.get("channel"),
                created_at=row.get("created_at"),
                resolved_at=row.get("resolved_at"),
            )
        )
    return TicketPage(
        tickets=tickets,
        page=page,
        page_size=page_size,
        total_count=total,
        has_more=offset + len(tickets) < total,
    )


def get_ticket_details(
    conn: Any, session: EnterpriseSession, ticket_id: str
) -> TicketDetails | UnavailableRecord | SessionRejected:
    if not session_is_authorized(conn, session):
        return REJECTED_SESSION
    row = _owned_ticket_row(conn, session, ticket_id)
    if row is None:
        return UNAVAILABLE_TICKET
    subject, subject_limits = sanitize_customer_text(conn, session, row.get("subject"))
    description, description_limits = sanitize_customer_text(conn, session, row.get("description"))
    flags = _quality_flags(conn, "TICKET", ticket_id)
    limitations = [SNAPSHOT_LIMITATION, *subject_limits, *description_limits]
    if flags:
        limitations.append("quality_flags_present")
    return TicketDetails(
        ticket_id=row["ticket_id"],
        account_id=row["account_id"],
        reporter_id=row["reporter_id"],
        subject=subject,
        description=description,
        priority=row.get("priority"),
        status=row.get("status"),
        ticket_type=row.get("ticket_type"),
        channel=row.get("channel"),
        created_at=row.get("created_at"),
        resolved_at=row.get("resolved_at"),
        source_conversation_id=row.get("source_conversation_id"),
        quality_flags=flags,
        limitations=limitations,
    )


def get_ticket_conversation(
    conn: Any,
    session: EnterpriseSession,
    ticket_id: str,
    *,
    page: int = 1,
    page_size: int = DEFAULT_PAGE_SIZE,
) -> TicketConversation | UnavailableRecord | SessionRejected:
    if not session_is_authorized(conn, session):
        return REJECTED_SESSION
    if _owned_ticket_row(conn, session, ticket_id) is None:
        return UNAVAILABLE_TICKET
    page, page_size = _page_bounds(page, page_size)
    as_of_sql, as_of_params = _as_of_clause("CREATED_AT", session)
    params: tuple[Any, ...] = (ticket_id, session.account_id, session.user_id, *as_of_params)
    total = int(
        fetch_value(
            conn,
            f"""
            SELECT COUNT(*)
            FROM SUPPORT.CUSTOMER_PUBLIC_COMMENTS
            WHERE TICKET_ID = %s
              AND ACCOUNT_ID = %s
              AND REPORTER_ID = %s
              {as_of_sql}
            """,
            params,
        )
        or 0
    )
    offset = (page - 1) * page_size
    rows = fetch_all(
        conn,
        f"""
        SELECT COMMENT_ID, CONVERSATION_ID, TICKET_ID, AUTHOR_ID, BODY, CREATED_AT
        FROM SUPPORT.CUSTOMER_PUBLIC_COMMENTS
        WHERE TICKET_ID = %s
          AND ACCOUNT_ID = %s
          AND REPORTER_ID = %s
          {as_of_sql}
        ORDER BY CREATED_AT ASC, COMMENT_ID ASC
        LIMIT %s OFFSET %s
        """,
        (*params, page_size, offset),
    )
    comments = []
    for row in rows:
        body, limitations = sanitize_customer_text(conn, session, row.get("body"))
        comments.append(
            PublicComment(
                comment_id=row["comment_id"],
                conversation_id=row["conversation_id"],
                ticket_id=row["ticket_id"],
                author_id=row.get("author_id"),
                body=body,
                created_at=row.get("created_at"),
                limitations=limitations,
            )
        )
    return TicketConversation(
        ticket_id=ticket_id,
        comments=comments,
        page=page,
        page_size=page_size,
        total_count=total,
        has_more=offset + len(comments) < total,
    )


def get_latest_ticket_update(
    conn: Any, session: EnterpriseSession, ticket_id: str
) -> LatestTicketUpdate | UnavailableRecord | SessionRejected:
    if not session_is_authorized(conn, session):
        return REJECTED_SESSION
    ticket = _owned_ticket_row(conn, session, ticket_id)
    if ticket is None:
        return UNAVAILABLE_TICKET
    as_of_sql, as_of_params = _as_of_clause("CREATED_AT", session)
    comment = fetch_one(
        conn,
        f"""
        SELECT COMMENT_ID, BODY, CREATED_AT
        FROM SUPPORT.CUSTOMER_PUBLIC_COMMENTS
        WHERE TICKET_ID = %s
          AND ACCOUNT_ID = %s
          AND REPORTER_ID = %s
          {as_of_sql}
        ORDER BY CREATED_AT DESC, COMMENT_ID DESC
        LIMIT 1
        """,
        (ticket_id, session.account_id, session.user_id, *as_of_params),
    )
    limitations = [SNAPSHOT_LIMITATION]
    if comment is not None:
        body, text_limits = sanitize_customer_text(conn, session, comment.get("body"))
        limitations.extend(text_limits)
        return LatestTicketUpdate(
            ticket_id=ticket_id,
            update_kind="public_comment",
            occurred_at=comment.get("created_at"),
            summary=body,
            limitations=limitations,
        )
    subject, text_limits = sanitize_customer_text(conn, session, ticket.get("subject"))
    limitations.extend(text_limits)
    limitations.append("no_public_comment_history")
    occurred = ticket.get("created_at")
    if isinstance(occurred, datetime) or occurred is None:
        occurred_at = occurred
    else:
        occurred_at = None
    return LatestTicketUpdate(
        ticket_id=ticket_id,
        update_kind="ticket_snapshot",
        occurred_at=occurred_at,
        summary=subject,
        limitations=limitations,
    )
