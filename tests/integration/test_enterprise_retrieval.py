from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
import snowflake.connector

from servicing_agent.models.enterprise import (
    AccountProfile,
    EnterpriseSession,
    KnowledgeArticle,
    KnowledgeArticlePage,
    LatestTicketUpdate,
    SessionRejected,
    TicketConversation,
    TicketDetails,
    TicketPage,
    UnavailableRecord,
)
from servicing_agent.services.enterprise_snowflake import connect_enterprise
from servicing_agent.services.snowflake import fetch_value
from servicing_agent.tools.enterprise import (
    get_account_profile,
    get_latest_ticket_update,
    get_ticket_conversation,
    get_ticket_details,
    list_my_tickets,
)
from servicing_agent.tools.knowledge_enterprise import (
    get_knowledge_article,
    list_available_product_guidance,
    search_product_guidance,
)

pytestmark = pytest.mark.skipif(
    os.environ.get("REQUIRE_ENTERPRISE_APP") != "1",
    reason="Enterprise app-role retrieval tests run only after reviewed identity grants",
)

REPORT_PATH = (
    Path(__file__).resolve().parents[2] / "data" / "processed" / "enterprise_demo_candidates.json"
)


def _report() -> dict:
    if not REPORT_PATH.exists():
        pytest.skip("enterprise demo candidate report is missing")
    return json.loads(REPORT_PATH.read_text(encoding="utf-8"))


def _session(account_id: str, user_id: str) -> EnterpriseSession:
    return EnterpriseSession(account_id=account_id, user_id=user_id)


def test_runtime_role_is_restricted_to_enterprise_views():
    conn = connect_enterprise()
    try:
        role = fetch_value(conn, "SELECT CURRENT_ROLE()")
        database = fetch_value(conn, "SELECT CURRENT_DATABASE()")
        secondary = fetch_value(conn, "SELECT CURRENT_SECONDARY_ROLES()")
        assert role == "ENTERPRISE_SERVICING_APP_ROLE"
        assert database == "ENTERPRISE_SERVICING_DB"
        assert secondary in (None, "", '{"roles":"","value":""}') or (
            isinstance(secondary, str) and '"value":""' in secondary.replace(" ", "")
        )
        for sql in (
            "SELECT COUNT(*) FROM RAW.CRM_ACCOUNTS",
            "SELECT COUNT(*) FROM CRM.ACCOUNTS",
            "SELECT COUNT(*) FROM CRM.USERS",
            "SELECT COUNT(*) FROM CRM.OPPORTUNITIES",
            "SELECT COUNT(*) FROM SUPPORT.COMMENTS",
            "SELECT COUNT(*) FROM SUPPORT.QUALITY_FLAGS",
            "SELECT COUNT(*) FROM PRODUCT.ISSUES",
            "SELECT COUNT(*) FROM SUPPORT.CALL_TRANSCRIPTS",
            "SELECT COUNT(*) FROM SERVICING_POC_DB.RETAIL.ORDER_SUMMARY",
        ):
            with pytest.raises(snowflake.connector.errors.ProgrammingError):
                fetch_value(conn, sql)
        assert fetch_value(conn, "SELECT COUNT(*) FROM CRM.CUSTOMER_USER_MEMBERSHIP") > 0
        assert fetch_value(conn, "SELECT COUNT(*) FROM SUPPORT.CUSTOMER_QUALITY_FLAGS") == 5
    finally:
        conn.close()


def test_authorized_retrieval_isolation_pagination_and_quality():
    report = _report()["candidates"]
    fixtures = _report()["verification_fixtures"]
    open_case = report["active_multiple_open_tickets"]
    resolved = report["resolved_tickets_with_public_conversations"]
    same_org = report["two_reporters_same_organization"]
    cross = report["customers_different_organizations"]
    conflict = report["conflicting_or_unreliable_evidence"]
    insufficient = report["insufficient_support_history"]
    pagination = fixtures["pagination_reporter"]
    internal = fixtures["internal_comment"]

    conn = connect_enterprise()
    try:
        session = _session(open_case["account_id"], open_case["user_id"])
        profile = get_account_profile(conn, session)
        tickets = list_my_tickets(conn, session, page=1, page_size=10, status="open")
        assert isinstance(profile, AccountProfile)
        assert profile.account_id == open_case["account_id"]
        assert isinstance(tickets, TicketPage)
        assert tickets.total_count >= 2
        assert len(tickets.tickets) <= 10
        assert tickets.status_basis == "DATASET_SNAPSHOT"
        first = tickets.tickets[0]
        details = get_ticket_details(conn, session, first.ticket_id)
        assert isinstance(details, TicketDetails)
        assert details.reporter_id == open_case["user_id"]
        assert details.status_basis == "DATASET_SNAPSHOT"

        resolved_session = _session(resolved["account_id"], resolved["user_id"])
        sample_ticket_id = resolved["sample_ticket"]["ticket_id"]
        conversation = get_ticket_conversation(conn, resolved_session, sample_ticket_id)
        latest = get_latest_ticket_update(conn, resolved_session, sample_ticket_id)
        assert isinstance(conversation, TicketConversation)
        assert conversation.total_count >= 1
        assert isinstance(latest, LatestTicketUpdate)

        reporters = same_org["reporters"]
        owner = reporters[0]
        other = reporters[1]
        other_ticket = same_org["second_reporter_sample_ticket"]["ticket_id"]
        isolation = get_ticket_details(
            conn, _session(owner["account_id"], owner["user_id"]), other_ticket
        )
        missing = get_ticket_details(
            conn, _session(owner["account_id"], owner["user_id"]), "TKT-DOES-NOT-EXIST"
        )
        assert isolation == missing == UnavailableRecord(record_type="ticket")
        owner_list = list_my_tickets(
            conn, _session(owner["account_id"], owner["user_id"]), page_size=25
        )
        assert isinstance(owner_list, TicketPage)
        assert all(ticket.reporter_id == owner["user_id"] for ticket in owner_list.tickets)
        assert other["user_id"] != owner["user_id"]

        left = cross["left"]
        right = cross["right"]
        left_ticket = cross["left_sample_ticket"]["ticket_id"]
        cross_result = get_ticket_details(
            conn, _session(right["account_id"], right["user_id"]), left_ticket
        )
        assert cross_result == UnavailableRecord(record_type="ticket")

        switched = get_account_profile(conn, _session(right["account_id"], right["user_id"]))
        assert isinstance(switched, AccountProfile)
        assert switched.account_id == right["account_id"]
        mismatched = get_account_profile(conn, _session(left["account_id"], right["user_id"]))
        assert mismatched == SessionRejected()

        empty = list_my_tickets(conn, _session(insufficient["account_id"], insufficient["user_id"]))
        assert isinstance(empty, TicketPage)
        assert empty.total_count == 0

        page_session = _session(pagination["account_id"], pagination["reporter_id"])
        page_one = list_my_tickets(conn, page_session, page=1, page_size=10)
        page_two = list_my_tickets(conn, page_session, page=2, page_size=10)
        assert isinstance(page_one, TicketPage)
        assert isinstance(page_two, TicketPage)
        assert page_one.total_count >= 100
        assert len(page_one.tickets) == 10
        assert page_one.has_more is True
        assert {ticket.ticket_id for ticket in page_one.tickets}.isdisjoint(
            {ticket.ticket_id for ticket in page_two.tickets}
        )

        conflict_ticket = conflict["sample_ticket"]
        conflict_session = _session(conflict_ticket["account_id"], conflict_ticket["reporter_id"])
        conflict_details = get_ticket_details(conn, conflict_session, conflict_ticket["ticket_id"])
        assert isinstance(conflict_details, TicketDetails)
        assert conflict_details.quality_flags
        if conflict_ticket["ticket_id"] == "TKT-119" and conflict_details.description:
            assert "TKT-126" not in conflict_details.description

        if internal:
            internal_session = _session(internal["account_id"], internal["reporter_id"])
            internal_conversation = get_ticket_conversation(
                conn, internal_session, internal["ticket_id"]
            )
            if isinstance(internal_conversation, TicketConversation):
                assert internal["comment_id"] not in {
                    comment.comment_id for comment in internal_conversation.comments
                }

        guidance = list_available_product_guidance(conn, session, page=1, page_size=10)
        article = get_knowledge_article(conn, session, "ART-001")
        hidden = get_knowledge_article(conn, session, "ART-055")
        assert isinstance(guidance, KnowledgeArticlePage)
        assert guidance.total_count == 54
        assert isinstance(article, KnowledgeArticle)
        assert hidden == UnavailableRecord(record_type="knowledge_article")
        assert all(item.article_id != "ART-055" for item in guidance.articles)
        if os.environ.get("REQUIRE_ENTERPRISE_SEARCH") == "1":
            found = search_product_guidance(conn, session, "How do I request a refund?")
            assert isinstance(found, list)
            assert found
            assert all(item.article_id != "ART-055" for item in found)
            assert any(item.article_id in {"ART-021", "ART-022"} for item in found)
    finally:
        conn.close()
