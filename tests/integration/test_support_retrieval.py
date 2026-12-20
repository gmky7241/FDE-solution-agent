from __future__ import annotations

import os
from datetime import datetime

import pytest
import snowflake.connector

from servicing_agent.models.retail import RetailSession, UnavailableRecord
from servicing_agent.models.support import SupportTicket
from servicing_agent.services.snowflake import connect, fetch_value
from servicing_agent.tools.knowledge_retail import get_applicable_policy
from servicing_agent.tools.support import (
    get_interactions,
    get_ticket,
    get_ticket_events,
    list_tickets,
)
from support_knowledge import load_support_fixtures

pytestmark = pytest.mark.skipif(
    os.environ.get("REQUIRE_SUPPORT_APP") != "1",
    reason="Support retrieval tests run after reviewed SUPPORT grants",
)

CUSTOMER_A = "8d50f5eadf50201ccdcedfb9e2ac8455"
CUSTOMER_B = "7c9413ff10fed052fb495b0ad0cec637"


def test_app_role_reads_customer_views_and_cannot_read_private_tables():
    conn = connect()
    try:
        session = RetailSession(
            customer_unique_id=CUSTOMER_A,
            as_of=datetime(2018, 8, 21, 0, 0, 0),
        )
        tickets = list_tickets(conn, session)
        assert isinstance(tickets, list)
        missing = get_ticket(conn, session, "missing-ticket")
        foreign_missing = get_ticket(conn, session, "also-missing")
        assert missing == foreign_missing == UnavailableRecord(record_type="ticket")
        assert get_interactions(conn, session, "missing-ticket") == UnavailableRecord(
            record_type="ticket"
        )
        assert get_applicable_policy(conn, session, "POL_PENDING") == UnavailableRecord(
            record_type="policy"
        )
        with pytest.raises(snowflake.connector.errors.ProgrammingError):
            fetch_value(conn, "SELECT COUNT(*) FROM RAW_RETAIL.ORDERS")
        with pytest.raises(snowflake.connector.errors.ProgrammingError):
            fetch_value(conn, "SELECT COUNT(*) FROM SUPPORT.CASE_NOTES")
        with pytest.raises(snowflake.connector.errors.ProgrammingError):
            fetch_value(conn, "SELECT COUNT(*) FROM SUPPORT.INTERNAL_CASE_NOTES")
        with pytest.raises(snowflake.connector.errors.ProgrammingError):
            fetch_value(conn, "SELECT COUNT(*) FROM SEARCH.RETAIL_PUBLIC_CORPUS")
    finally:
        conn.close()


def test_customer_a_cannot_read_customer_b_support_history():
    fixtures = load_support_fixtures()
    customer_b_tickets = [
        ticket for ticket in fixtures.tickets if ticket.customer_unique_id == CUSTOMER_B
    ]
    if not customer_b_tickets:
        pytest.skip("Customer B support fixtures are not authored yet")
    ticket = customer_b_tickets[0]
    conn = connect()
    try:
        owner = RetailSession(customer_unique_id=CUSTOMER_B, as_of=ticket.opened_at)
        visible = get_ticket(conn, owner, ticket.ticket_id)
        if visible == UnavailableRecord(record_type="ticket"):
            pytest.skip("Customer B support fixtures are not loaded yet")
        assert isinstance(visible, SupportTicket)
        events = get_ticket_events(conn, owner, ticket.ticket_id)
        interactions = get_interactions(conn, owner, ticket.ticket_id)
        assert isinstance(events, list)
        assert isinstance(interactions, list)
        foreign = RetailSession(customer_unique_id=CUSTOMER_A, as_of=ticket.opened_at)
        unavailable = UnavailableRecord(record_type="ticket")
        assert get_ticket(conn, foreign, ticket.ticket_id) == unavailable
        assert get_ticket_events(conn, foreign, ticket.ticket_id) == unavailable
        assert get_interactions(conn, foreign, ticket.ticket_id) == unavailable
        foreign_tickets = list_tickets(conn, foreign)
        assert all(item.ticket_id != ticket.ticket_id for item in foreign_tickets)
        owner_interactions = [item for item in interactions if item.ticket_id == ticket.ticket_id]
        foreign_interactions = get_interactions(conn, foreign, ticket.ticket_id)
        assert foreign_interactions == unavailable
        assert all(item.customer_unique_id == CUSTOMER_B for item in owner_interactions)
    finally:
        conn.close()
