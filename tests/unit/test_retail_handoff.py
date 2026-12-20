from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier, Lock
from unittest.mock import Mock

import pytest

from servicing_agent.models.retail import RetailSession, UnavailableRecord
from servicing_agent.tools import escalation_retail as handoff

SESSION = RetailSession(
    customer_unique_id="7c9413ff10fed052fb495b0ad0cec637", as_of=datetime(2018, 4, 1, 12)
)


@pytest.fixture
def offer(monkeypatch):
    monkeypatch.setenv("RETAIL_HANDOFF_ENABLED", "1")
    monkeypatch.setattr(handoff, "connect", Mock())
    monkeypatch.setattr(handoff, "get_customer_profile", lambda *_: SESSION)
    result = {
        "action": "escalate",
        "reason": "human_requested",
        "context": {"scope": (SESSION.customer_unique_id, SESSION.as_of.isoformat())},
    }
    return handoff.prepare_offer(SESSION, result)


def test_confirm_requires_matching_session_token_and_flag(monkeypatch, offer):
    connection = Mock()
    monkeypatch.setattr(handoff, "connect", connection)
    assert handoff.confirm(SESSION, offer, confirmed_token="") is None
    for change in (
        {"customer_unique_id": "8d50f5eadf50201ccdcedfb9e2ac8455"},
        {"as_of": datetime(2018, 4, 18)},
    ):
        assert (
            handoff.confirm(SESSION.model_copy(update=change), offer, confirmed_token=offer.token)
            is None
        )
    monkeypatch.delenv("RETAIL_HANDOFF_ENABLED")
    assert handoff.confirm(SESSION, offer, confirmed_token=offer.token) is None
    connection.assert_not_called()


def test_failed_write_never_returns_receipt(monkeypatch, offer):
    monkeypatch.setattr(handoff, "fetch_one", lambda *_: None)
    monkeypatch.setattr(handoff, "execute", Mock(side_effect=[TimeoutError(), None]))
    assert handoff.confirm(SESSION, offer, confirmed_token=offer.token) is None
    monkeypatch.setattr(
        handoff, "get_customer_profile", lambda *_: UnavailableRecord(record_type="customer")
    )
    with pytest.raises(LookupError):
        handoff.confirm(SESSION, offer, confirmed_token=offer.token)


def test_concurrent_duplicate_and_lost_acknowledgement(monkeypatch, offer):
    rows = {}
    lock = Lock()
    barrier = Barrier(2, timeout=5)

    def fetch(_conn, sql, params):
        assert "CUSTOMER_UNIQUE_ID = %s AND REPLAY_AT" in sql
        return rows.get(params)

    def execute(_conn, sql, params=None):
        if "INSERT" not in sql:
            return
        assert params is not None
        barrier.wait()
        with lock:
            key = (params[2], params[8], params[1])
            if key in rows:
                raise ValueError("unique constraint")
            rows[key] = {
                "escalation_id": params[0],
                "created_at": datetime.now(),
                "summary": params[6],
                "reason": params[5],
                "status": "OPEN",
            }
            raise TimeoutError("lost acknowledgement")

    monkeypatch.setattr(handoff, "fetch_one", fetch)
    monkeypatch.setattr(handoff, "execute", execute)

    def submit(_):
        return handoff.confirm(SESSION, offer, confirmed_token=offer.token)

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = pool.map(submit, range(2))
    assert first and first == second == submit(3) and len(rows) == 1
    assert first["status"] == "OPEN"
