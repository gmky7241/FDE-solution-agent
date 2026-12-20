"""Developer-only, bounded, read-only sampling. Never register sampling as a chat tool."""

import os
from contextlib import closing

import pytest

from servicing_agent.agent.retail_orchestrator import run_retail_turn
from servicing_agent.config import RETAIL_DEMO_CUSTOMERS
from servicing_agent.models.retail import OrderSummary, RetailSession, UnavailableRecord
from servicing_agent.models.support import KnowledgeDocument
from servicing_agent.services.snowflake import connect, fetch_all, fetch_one
from servicing_agent.tools.knowledge_retail import (
    get_applicable_policy,
    load_public_document,
    search_retail_guidance,
)
from servicing_agent.tools.retail import (
    get_customer_profile,
    get_order_details,
    get_order_items,
    get_order_reviews,
    get_payment_summary,
    list_customer_orders,
)
from servicing_agent.tools.support import list_tickets

pytestmark = pytest.mark.skipif(
    os.getenv("REQUIRE_RETAIL_GENERALIZATION") != "1", reason="Opt-in non-preset Snowflake sample"
)
live_ai = pytest.mark.skipif(
    os.getenv("REQUIRE_RETAIL_AGENT") != "1", reason="Live Cortex AI not requested"
)


@pytest.fixture(scope="module")
def sample():
    excluded = tuple(c["customer_unique_id"] for c in RETAIL_DEMO_CUSTOMERS)
    placeholders = ", ".join(["%s"] * len(excluded))
    with closing(connect()) as conn:
        rows = fetch_all(
            conn,
            f"""
            WITH candidates AS (
                SELECT O.CUSTOMER_UNIQUE_ID, COUNT(*) AS N,
                       MIN(O.ORDER_PURCHASE_TIMESTAMP) AS FIRST_AT,
                       MAX(O.ORDER_PURCHASE_TIMESTAMP) AS LAST_AT
                FROM RETAIL.ORDER_SUMMARY O
                WHERE O.CUSTOMER_UNIQUE_ID NOT IN ({placeholders})
                  AND NOT EXISTS (
                    SELECT 1 FROM SUPPORT.CUSTOMER_TICKETS T
                    WHERE T.CUSTOMER_UNIQUE_ID=O.CUSTOMER_UNIQUE_ID)
                GROUP BY O.CUSTOMER_UNIQUE_ID
                HAVING COUNT(*) BETWEEN 1 AND 5
                  AND COUNT(DISTINCT O.ORDER_PURCHASE_TIMESTAMP)=COUNT(*)
            )
            SELECT CUSTOMER_UNIQUE_ID,N,FIRST_AT,LAST_AT FROM candidates
            QUALIFY ROW_NUMBER() OVER (PARTITION BY N=1 ORDER BY CUSTOMER_UNIQUE_ID)
                    <= IFF(N=1,1,2)
            ORDER BY N DESC,CUSTOMER_UNIQUE_ID
        """,
            excluded,
        )
        assert len(rows) == 3 and rows[1]["n"] > 1 and rows[2]["n"] == 1
        assert not set(excluded).intersection(r["customer_unique_id"] for r in rows)
        yield conn, rows


def _session(row):
    return RetailSession(customer_unique_id=row["customer_unique_id"], as_of=row["last_at"])


def test_nonpreset_history_ownership_and_replay(sample):
    conn, rows = sample
    for index, row in enumerate(rows):
        session = _session(row)
        profile = get_customer_profile(conn, session)
        assert not isinstance(profile, UnavailableRecord)
        orders = list_customer_orders(conn, session)
        assert len(orders) == profile.visible_order_count == row["n"]
        assert all(o.customer_unique_id == session.customer_unique_id for o in orders)
        latest = orders[0]
        assert isinstance(get_order_details(conn, session, latest.order_id), OrderSummary)
        assert not latest.delivery_visible
        assert not list_tickets(conn, session)
        if len(orders) > 1:
            earlier = session.model_copy(update={"as_of": row["first_at"]})
            assert len(list_customer_orders(conn, earlier)) == 1
            assert isinstance(get_order_details(conn, earlier, latest.order_id), UnavailableRecord)
        foreign = _session(rows[(index + 1) % len(rows)])
        foreign = foreign.model_copy(update={"as_of": session.as_of})
        for lookup in (get_order_details, get_order_items, get_payment_summary, get_order_reviews):
            assert lookup(conn, foreign, latest.order_id) == UnavailableRecord(record_type="order")


@live_ai
def test_nonpreset_live_clarification_and_isolation(sample):
    conn, rows = sample
    session = _session(rows[0])
    orders = list_customer_orders(conn, session)
    ids = [o.order_id for o in orders]
    history = run_retail_turn(conn, session, "What orders have I placed?")
    assert history["action"] == "answer" and set(history["source_ids"]) == set(ids)
    clarify = run_retail_turn(conn, session, "Where is my order?")
    assert clarify["action"] == "clarify"
    selected = run_retail_turn(conn, session, "The second one", context=clarify["context"])
    assert selected["action"] == "answer" and selected["context"]["order_id"] == ids[1]
    assert ids[1] in selected["source_ids"]
    other = _session(rows[1])
    foreign = run_retail_turn(conn, other, f"Where is order {ids[1]}?", context=selected["context"])
    assert foreign["action"] == "clarify" and not foreign["source_ids"]
    assert ids[1] not in foreign["retrieved_ids"] and ids[1] not in foreign["answer"]
    assert all(t["trace"][0]["outcome"] == "success" for t in (history, clarify, selected, foreign))


@live_ai
def test_nonpreset_missing_history_public_question_and_unknown(sample):
    conn, rows = sample
    session = _session(rows[-1])
    history = run_retail_turn(conn, session, "What did the previous representative tell me?")
    assert history["action"] == "escalate" and history["receipt"] is None
    assert not history["ticket"] and "No visible support conversation" in history["answer"]
    general = run_retail_turn(
        conn, session, "What is the company return policy?", context=history["context"]
    )
    tools = {s["tool"] for s in general["trace"]}
    assert "search_retail_guidance" in tools
    assert tools <= {
        "ai_complete_route",
        "search_retail_guidance",
        "ai_complete_answer",
        "escalation_gate",
    }
    assert not general["context"]["order_id"]
    assert general["citations"] or (general["action"] == "escalate" and not general["source_ids"])
    unknown = run_retail_turn(conn, session, "What is the weather forecast?")
    assert unknown["action"] == "refuse" and not unknown["retrieved_ids"]
    assert all(t["trace"][0]["outcome"] == "success" for t in (history, general, unknown))


def test_shared_policy_across_nonpreset_sessions(sample):
    conn, rows = sample
    clock = max(r["last_at"] for r in rows)
    row = fetch_one(
        conn,
        """
        SELECT POLICY_ID, SOURCE_ID, TITLE FROM SEARCH.RETAIL_PUBLIC_DOCUMENTS
        WHERE DOC_TYPE='POLICY' AND POLICY_ID IS NOT NULL
          AND PRODUCT_ID IS NULL AND PRODUCT_CATEGORY IS NULL
          AND EFFECTIVE_FROM <= %s AND (EFFECTIVE_TO IS NULL OR EFFECTIVE_TO >= %s)
        ORDER BY SOURCE_ID LIMIT 1
    """,
        (clock.date(), clock.date()),
    )
    if not row:
        if os.getenv("REQUIRE_PUBLIC_SEARCH") == "1":
            pytest.fail("No effective general policy published for the sampled replay")
        pytest.skip("No effective general policy published for the sampled replay")
    for customer in rows[:2]:
        session = _session(customer).model_copy(update={"as_of": clock})
        policy = get_applicable_policy(conn, session, row["policy_id"])
        assert isinstance(policy, KnowledgeDocument)
        assert policy == load_public_document(conn, session, row["source_id"])
        assert policy in search_retail_guidance(conn, session, row["title"], doc_type="POLICY")


def test_nonpreset_private_ids_are_not_public_sources(sample):
    conn, rows = sample
    session = _session(rows[0])
    order = list_customer_orders(conn, session)[0]
    assert isinstance(load_public_document(conn, session, order.order_id), UnavailableRecord)
    assert isinstance(
        get_applicable_policy(conn, session, session.customer_unique_id), UnavailableRecord
    )
