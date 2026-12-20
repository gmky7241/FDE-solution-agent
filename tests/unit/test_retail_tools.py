from datetime import datetime
from typing import Any

from servicing_agent.models.retail import RetailSession, UnavailableRecord
from servicing_agent.tools import retail


class RecordingConn:
    def __init__(self, rows: list[dict[str, Any]] | None = None) -> None:
        self.rows = rows or []
        self.calls: list[tuple[str, tuple[Any, ...]]] = []


def _session() -> RetailSession:
    return RetailSession(
        customer_unique_id="7c9413ff10fed052fb495b0ad0cec637",
        as_of=datetime(2018, 4, 1, 12, 0, 0),
    )


def test_order_lookup_binds_session_customer_and_as_of(monkeypatch):
    conn = RecordingConn()

    def fake_fetch_one(_conn: Any, sql: str, params: tuple[Any, ...] | None = None):
        conn.calls.append((sql, params or ()))

    monkeypatch.setattr(retail, "fetch_one", fake_fetch_one)
    result = retail.get_order_details(conn, _session(), "a3ba21f961c9d61f7502766974371616")
    assert result == UnavailableRecord(record_type="order")
    sql, params = conn.calls[0]
    assert "CUSTOMER_UNIQUE_ID = %s" in sql
    assert "ORDER_PURCHASE_TIMESTAMP <= %s" in sql
    assert "SOURCE_ORDER_STATUS" not in sql
    assert params == (params[0], params[0], _session().customer_unique_id, _session().as_of)
    assert params[0] == "a3ba21f961c9d61f7502766974371616"
    assert retail.get_order_details(conn, _session(), "") == result
    assert len(conn.calls) == 1


def test_foreign_and_missing_orders_share_unavailable_response(monkeypatch):
    monkeypatch.setattr(retail, "fetch_one", lambda *args, **kwargs: None)
    session = _session()
    missing = retail.get_order_details(object(), session, "missing-order")
    foreign = retail.get_order_details(object(), session, "a3ba21f961c9d61f7502766974371616")
    assert missing == foreign == UnavailableRecord(record_type="order")
