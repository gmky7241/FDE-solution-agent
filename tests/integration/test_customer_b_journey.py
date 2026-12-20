"""Explicit release gate. The last step persists a runtime handoff only with approval."""

import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime

import pytest

from servicing_agent.agent.retail_orchestrator import run_retail_turn
from servicing_agent.config import RETAIL_DEMO_CUSTOMERS
from servicing_agent.models.retail import RetailSession
from servicing_agent.models.support import KnowledgeDocument
from servicing_agent.services.snowflake import connect, fetch_value
from servicing_agent.tools import escalation_retail as handoff
from servicing_agent.tools.knowledge_retail import get_applicable_policy
from servicing_agent.tools.support import get_interactions
from support_knowledge import (
    KNOWLEDGE_DIR,
    load_knowledge_documents,
    load_support_fixtures,
    parse_knowledge_markdown,
    validate_customer_b,
)


@pytest.mark.skipif(
    os.getenv("REQUIRE_B_JOURNEY") != "1", reason="Requires reviewed B content and live Search"
)
def test_customer_b_end_to_end():
    fixtures = load_support_fixtures()
    assert not validate_customer_b(fixtures, load_knowledge_documents())
    doc = parse_knowledge_markdown(KNOWLEDGE_DIR / "policies/delivery.md")
    assert doc and doc["policy_id"]
    demo = next(c for c in RETAIL_DEMO_CUSTOMERS if c["key"] == "B")
    session = RetailSession(
        customer_unique_id=demo["customer_unique_id"],
        as_of=datetime.fromisoformat(demo["as_of_options"][0]),
    )
    order = "a3ba21f961c9d61f7502766974371616"
    tickets = [
        t
        for t in fixtures.tickets
        if t.order_id == order
        and t.opened_at <= session.as_of
        and t.customer_unique_id == session.customer_unique_id
    ]
    ticket = min(tickets, key=lambda t: (t.opened_at, t.ticket_id))
    with closing(connect()) as conn:
        context = {}
        history = []

        def ask(text):
            nonlocal context
            turn = run_retail_turn(
                conn, session, text, history=history, context=context, displayed_order_ids=[order]
            )
            history.append({"role": "user", "content": text})
            context = turn["context"]
            assert turn["receipt"] is None and not turn["invalid_citations"]
            assert not turn["diagnostics"]["fallback"]
            assert "2018-04-17" not in turn["answer"]
            assert context["order_id"] == order
            return turn

        tracking = ask("Where is my order?")
        assert tracking["action"] == "answer" and order in tracking["source_ids"]
        prior = ask(f"What did the previous representative tell me on ticket {ticket.ticket_id}?")
        assert prior["ticket"]["ticket_id"] == ticket.ticket_id
        interactions = get_interactions(conn, session, ticket.ticket_id)
        assert isinstance(interactions, list)
        assert {i.record_id for i in interactions}.intersection(prior["source_ids"])
        policy = get_applicable_policy(conn, session, doc["policy_id"])
        assert isinstance(policy, KnowledgeDocument)
        guidance = ask("What delivery policy applies to my delayed order?")
        assert policy.source_id in {c["source_id"] for c in guidance["citations"]}
        combined = ask("What should I do next?")
        assert {order, ticket.ticket_id, policy.source_id} <= set(combined["source_ids"])
        assert {i.record_id for i in interactions}.intersection(combined["source_ids"])
        assert any(
            s["tool"] == "search_retail_guidance" and s["outcome"] == "success"
            for s in combined["trace"]
        )
        request = ask("Please escalate this to a human.")
        assert request["action"] == "escalate"
        if not handoff.enabled() or os.getenv("CONFIRM_B_HANDOFF") != "1":
            pytest.skip("Read-only journey passed; persisted handoff not authorized")
        offer = handoff.prepare_offer(session, request)
        assert offer and offer.order == order and offer.ticket == ticket.ticket_id
        assert policy.source_id in offer.evidence

        def submit(_):
            return handoff.confirm(session, offer, confirmed_token=offer.token)

        with ThreadPoolExecutor(max_workers=2) as workers:
            first, second = workers.map(submit, range(2))
        assert first and first == second and first["status"] == "OPEN"
    with closing(connect()) as verifier:
        reference = first["escalation_id"]
        assert handoff.status(verifier, session, reference) == first
        other = RETAIL_DEMO_CUSTOMERS[0]
        foreign = RetailSession(customer_unique_id=other["customer_unique_id"], as_of=session.as_of)
        assert handoff.status(verifier, foreign, reference) is None
        assert (
            fetch_value(
                verifier,
                """SELECT COUNT(*) FROM SERVICING_POC_DB.RETAIL_HANDOFF.ESCALATIONS
            WHERE CUSTOMER_UNIQUE_ID=%s AND DUPLICATE_KEY=%s AND STATUS='OPEN'""",
                (session.customer_unique_id, offer.key),
            )
            == 1
        )
