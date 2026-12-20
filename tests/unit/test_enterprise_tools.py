from datetime import datetime
from inspect import signature
from typing import Any

from servicing_agent.models.enterprise import (
    EnterpriseSession,
    SessionRejected,
    TicketPage,
    UnavailableRecord,
)
from servicing_agent.tools import enterprise, knowledge_enterprise


class RecordingConn:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...]]] = []


def _session() -> EnterpriseSession:
    return EnterpriseSession(account_id="ACC-TEST", user_id="USER-TEST")


def test_session_model_keeps_identity_outside_tool_arguments():
    for tool in (
        enterprise.get_account_profile,
        enterprise.list_my_tickets,
        enterprise.get_ticket_details,
        enterprise.get_ticket_conversation,
        enterprise.get_latest_ticket_update,
        knowledge_enterprise.list_available_product_guidance,
        knowledge_enterprise.get_knowledge_article,
    ):
        params = signature(tool).parameters
        assert "account_id" not in params
        assert "user_id" not in params
        assert "authorization_scope" not in params
        assert "session" in params


def test_ticket_lookup_binds_session_account_and_reporter(monkeypatch):
    conn = RecordingConn()

    def fake_fetch_one(_conn: Any, sql: str, params: tuple[Any, ...] | None = None):
        conn.calls.append((sql, params or ()))
        if "CUSTOMER_USER_MEMBERSHIP" in sql:
            return {"user_id": "USER-TEST", "account_id": "ACC-TEST"}
        return None

    monkeypatch.setattr(enterprise, "fetch_one", fake_fetch_one)
    result = enterprise.get_ticket_details(conn, _session(), "TKT-MISSING")
    assert result == UnavailableRecord(record_type="ticket")
    ticket_calls = [call for call in conn.calls if "SUPPORT.CUSTOMER_TICKETS" in call[0]]
    assert ticket_calls
    ticket_sql, ticket_params = ticket_calls[0]
    assert "ACCOUNT_ID = %s" in ticket_sql
    assert "REPORTER_ID = %s" in ticket_sql
    assert ticket_params[:3] == ("TKT-MISSING", "ACC-TEST", "USER-TEST")


def test_foreign_and_missing_tickets_share_unavailable_response(monkeypatch):
    monkeypatch.setattr(
        enterprise,
        "fetch_one",
        lambda _conn, sql, params=None: (
            {"user_id": "USER-TEST"} if "CUSTOMER_USER_MEMBERSHIP" in sql else None
        ),
    )
    session = _session()
    missing = enterprise.get_ticket_details(object(), session, "TKT-MISSING")
    foreign = enterprise.get_ticket_details(object(), session, "TKT-OTHER")
    assert missing == foreign == UnavailableRecord(record_type="ticket")


def test_invalid_membership_rejects_session(monkeypatch):
    monkeypatch.setattr(enterprise, "fetch_one", lambda *args, **kwargs: None)
    result = enterprise.get_account_profile(object(), _session())
    assert result == SessionRejected()


def test_list_my_tickets_caps_page_size(monkeypatch):
    conn = RecordingConn()

    def fake_fetch_one(_conn: Any, sql: str, params: tuple[Any, ...] | None = None):
        return {"user_id": "USER-TEST"}

    def fake_fetch_value(_conn: Any, sql: str, params: tuple[Any, ...] | None = None):
        conn.calls.append((sql, params or ()))
        return 120

    def fake_fetch_all(_conn: Any, sql: str, params: tuple[Any, ...] | None = None):
        conn.calls.append((sql, params or ()))
        return []

    monkeypatch.setattr(enterprise, "fetch_one", fake_fetch_one)
    monkeypatch.setattr(enterprise, "fetch_value", fake_fetch_value)
    monkeypatch.setattr(enterprise, "fetch_all", fake_fetch_all)
    page = enterprise.list_my_tickets(conn, _session(), page=1, page_size=500)
    assert isinstance(page, TicketPage)
    assert page.page_size == enterprise.MAX_PAGE_SIZE
    assert page.total_count == 120
    list_sql, list_params = conn.calls[-1]
    assert "LIMIT %s OFFSET %s" in list_sql
    assert list_params[-2] == enterprise.MAX_PAGE_SIZE


def test_as_of_filters_created_at_without_claiming_status_history(monkeypatch):
    conn = RecordingConn()
    as_of = datetime(2026, 3, 1, 0, 0, 0)
    session = EnterpriseSession(account_id="ACC-TEST", user_id="USER-TEST", as_of=as_of)

    monkeypatch.setattr(
        enterprise,
        "fetch_one",
        lambda _conn, sql, params=None: {"user_id": "USER-TEST"},
    )

    def fake_fetch_value(_conn: Any, sql: str, params: tuple[Any, ...] | None = None):
        conn.calls.append((sql, params or ()))
        return 0

    monkeypatch.setattr(enterprise, "fetch_value", fake_fetch_value)
    monkeypatch.setattr(enterprise, "fetch_all", lambda *args, **kwargs: [])
    page = enterprise.list_my_tickets(conn, session)
    assert isinstance(page, TicketPage)
    assert page.status_basis == "DATASET_SNAPSHOT"
    sql, params = conn.calls[0]
    assert "CREATED_AT <= %s" in sql
    assert as_of in params


def test_knowledge_article_excludes_internal_id(monkeypatch):
    monkeypatch.setattr(
        knowledge_enterprise,
        "session_is_authorized",
        lambda *args, **kwargs: True,
    )
    result = knowledge_enterprise.get_knowledge_article(object(), _session(), "ART-055")
    assert result == UnavailableRecord(record_type="knowledge_article")
