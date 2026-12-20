"""Contract tokens only. No company rules or customer content."""

from datetime import datetime

import pytest

from servicing_agent.agent import grounding, retail_orchestrator
from servicing_agent.models.retail import RetailSession, UnavailableRecord
from servicing_agent.models.support import KnowledgeDocument
from servicing_agent.tools import knowledge_retail as knowledge
from support_knowledge import load_knowledge_documents, validate_knowledge_documents


@pytest.mark.parametrize(
    ("question", "kind"),
    [
        ("What is your delivery policy?", "POLICY"),
        ("What is the return policy for an order?", "POLICY"),
        ("Please explain the cancellation policy.", "POLICY"),
        ("What are your refund policies?", "POLICY"),
        ("What warranty coverage is offered?", "POLICY"),
        ("Where is the FAQ about delivery?", "FAQ"),
        ("What is the customer-facing procedure for returns?", "PROCEDURE"),
    ],
)
def test_company_question_never_needs_a_private_lookup(monkeypatch, question, kind):
    session = RetailSession(customer_unique_id="test-only", as_of=datetime(2001, 1, 31))
    context = {
        "scope": (session.customer_unique_id, session.as_of.isoformat()),
        "order_id": "previous-order",
        "ticket_id": "previous-ticket",
        "verified_refs": ["previous-source"],
    }
    doc = KnowledgeDocument.model_validate(
        {
            "source_id": "S",
            "doc_type": kind,
            "policy_id": "P",
            "title": "T",
            "version": "V",
            "effective_from": "2001-01-01",
            "visibility": "PUBLIC",
            "chunk_text": "fixture-token",
        }
    )

    def route(*_):
        return {
            "intent": "policy",
            "tools": ["get_customer_profile", "get_order_details", "get_ticket"],
            "order_id": "previous-order",
            "ticket_id": "previous-ticket",
            "customer_unique_id": "untrusted",
        }

    def search(_conn, bound, _query, **kwargs):
        assert bound == session and kwargs["doc_type"] == kind and not kwargs["items"]
        return [doc]

    def select(_conn, payload, _schema):
        assert "previous-order" not in payload and "previous-ticket" not in payload
        return {
            "conflict": False,
            "insufficient": False,
            "quotes": [{"source_id": "S", "excerpt": doc.chunk_text}],
        }

    monkeypatch.setattr(retail_orchestrator, "complete_json", route)
    monkeypatch.setattr(retail_orchestrator, "search_retail_guidance", search)
    monkeypatch.setattr(grounding, "complete_json", select)
    result = retail_orchestrator.run_retail_turn(None, session, question, context=context)
    assert result["action"] == "answer" and result["source_ids"] == ["S"]
    assert result["citations"] == [knowledge.customer_citation(doc).model_dump()]
    assert result["retrieved_ids"] == ["S"] and result["context"]["verified_refs"] == ["S"]
    assert [t["tool"] for t in result["trace"]] == [
        "ai_complete_route",
        "search_retail_guidance",
        "ai_complete_answer",
    ]


def test_named_public_policy_is_sql_only_and_absence_is_not_a_claim(monkeypatch):
    session = RetailSession(customer_unique_id="test-only", as_of=datetime(2001, 1, 31))
    monkeypatch.setattr(
        retail_orchestrator,
        "complete_json",
        lambda *_: {"intent": "policy", "tools": [], "policy_id": "P_TOKEN"},
    )
    monkeypatch.setattr(knowledge, "fetch_all", lambda *_: [])
    result = retail_orchestrator.run_retail_turn(None, session, "What is policy P_TOKEN?")
    assert result["action"] == "escalate" and not result["receipt"] and not result["citations"]
    assert [t["tool"] for t in result["trace"]] == [
        "ai_complete_route",
        "get_applicable_policy",
        "escalation_gate",
    ]


def test_route_failure_off_topic_and_public_fallback_do_not_load_orders(monkeypatch):
    def offline(*_):
        raise TimeoutError

    session = RetailSession(customer_unique_id="test-only", as_of=datetime(2001, 1, 31))
    monkeypatch.setattr(retail_orchestrator, "complete_json", offline)
    monkeypatch.setattr(retail_orchestrator, "search_retail_guidance", lambda *_, **__: [])
    unknown = retail_orchestrator.run_retail_turn(None, session, "Unrelated question")
    assert unknown["action"] == "refuse" and len(unknown["trace"]) == 1
    public = retail_orchestrator.run_retail_turn(None, session, "What is the delivery policy?")
    assert public["action"] == "escalate" and not public["retrieved_ids"]
    assert public["diagnostics"]["sql_ms"] == 0


@pytest.mark.parametrize("kind", ["POLICY", "PRODUCT_GUIDE", "FAQ", "PROCEDURE"])
def test_public_families_and_effective_windows(tmp_path, kind, monkeypatch):
    category = "category-token" if kind == "PRODUCT_GUIDE" else ""
    meta = f"""---
source_id: source-token
doc_type: {kind}
policy_id: family-token
title: title-token
version: v1
effective_from: 2001-01-01
effective_to: 2001-01-31
product_category: {category}
visibility: PUBLIC
data_origin: SYNTHETIC
---
body-token"""
    (tmp_path / "doc.md").write_text(meta)
    (doc,) = load_knowledge_documents(tmp_path)
    assert not validate_knowledge_documents([doc])
    other = doc.model_copy(update={"source_id": "another-source", "version": "v2"})
    assert validate_knowledge_documents([doc, other])
    assert validate_knowledge_documents([doc.model_copy(update={"chunk_text": "transcript_text"})])
    session = RetailSession(customer_unique_id="test-only", as_of=datetime(2001, 1, 31))
    monkeypatch.setattr(knowledge, "fetch_value", lambda *_: [doc.model_dump()])
    monkeypatch.setattr(knowledge, "fetch_all", lambda *_: [doc.model_dump()])
    assert knowledge.search_retail_guidance(None, session, "token", category or None) == [doc]
    assert knowledge.customer_citation(doc).doc_type == kind
    for day in (datetime(2000, 12, 31), datetime(2001, 2, 1)):
        assert not knowledge.search_retail_guidance(
            None, session.model_copy(update={"as_of": day}), "token", category or None
        )
    (tmp_path / "doc.md").write_text(meta.replace("title:", "customer_unique_id:"))
    with pytest.raises(ValueError):
        load_knowledge_documents(tmp_path)


def test_product_policy_needs_a_single_matching_item(monkeypatch):
    row = {
        "source_id": "S",
        "doc_type": "POLICY",
        "policy_id": "P",
        "version": "V",
        "title": "T",
        "effective_from": "2001-01-01",
        "visibility": "PUBLIC",
        "data_origin": "SYNTHETIC",
        "chunk_text": "token",
        "product_id": "item-one",
        "product_category": "category-two",
    }
    monkeypatch.setattr(knowledge, "fetch_value", lambda *_: [row])
    monkeypatch.setattr(knowledge, "fetch_all", lambda *_: [row])
    session = RetailSession(customer_unique_id="test-only", as_of=datetime(2001, 1, 1))
    items = [
        {"product_id": "item-one", "product_category_name": "category-one"},
        {"product_id": "item-two", "product_category_name": "category-two"},
    ]
    for scope in (None, items):
        assert not knowledge.search_retail_guidance(None, session, "token", items=scope)
        assert isinstance(
            knowledge.get_applicable_policy(None, session, "P", items=scope), UnavailableRecord
        )
        assert isinstance(
            knowledge.load_public_document(None, session, "S", items=scope), UnavailableRecord
        )
    items[0]["product_category_name_english"] = "category-two"
    assert knowledge.search_retail_guidance(None, session, "token", items=items)
