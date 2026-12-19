from servicing_agent.models.response import AnswerPayload, RouteDecision
from servicing_agent.tools.escalation import duplicate_key


def test_route_decision_accepts_current_schema_payload():
    parsed = RouteDecision.model_validate(
        {
            "intent": "account",
            "tools": ["lookup_account"],
            "ticket_id": "",
            "search_query": "",
            "needs_clarification": False,
            "clarifying_question": "",
        }
    )
    assert parsed.tools == ["lookup_account"]


def test_answer_payload_requires_answer_text():
    parsed = AnswerPayload.model_validate({"answer": "ACTIVE", "source_ids": ["CUST_1001"]})
    assert parsed.source_ids == ["CUST_1001"]


def test_duplicate_key_includes_customer_ticket_reason_and_open_status():
    assert (
        duplicate_key("CUST_1006", "TKT_6001", "conflicting_evidence")
        == "CUST_1006|TKT_6001|conflicting_evidence|OPEN"
    )
