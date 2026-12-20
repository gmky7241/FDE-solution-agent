from __future__ import annotations

import os
from datetime import datetime

import pytest
import snowflake.connector

from servicing_agent.models.retail import RetailSession, UnavailableRecord
from servicing_agent.services.snowflake import connect, fetch_value
from servicing_agent.tools.knowledge_retail import get_applicable_policy
from servicing_agent.tools.support import get_interactions, get_ticket, list_tickets

pytestmark = pytest.mark.skipif(
    os.environ.get("REQUIRE_SUPPORT_APP") != "1",
    reason="Support retrieval tests run after reviewed SUPPORT grants",
)

CUSTOMER_A = "8d50f5eadf50201ccdcedfb9e2ac8455"


def test_app_role_reads_customer_views_and_cannot_read_private_tables():
    conn = connect()
    try:
        session = RetailSession(
            customer_unique_id=CUSTOMER_A,
            as_of=datetime(2018, 8, 21, 0, 0, 0),
        )
        tickets = list_tickets(conn, session)
        assert tickets == []
        missing = get_ticket(conn, session, "missing-ticket")
        foreign = get_ticket(conn, session, "also-missing")
        assert missing == foreign == UnavailableRecord(record_type="ticket")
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
