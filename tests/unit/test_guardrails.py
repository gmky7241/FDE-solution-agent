from servicing_agent.agent.guardrails import validate_source_ids
from servicing_agent.models.response import AnswerPayload, EnterpriseRouteDecision


def test_validate_source_ids_keeps_only_allowed_citations():
    assert validate_source_ids(["ART-021", "TKT-1", "ART-055"], ["ART-021", "TKT-1"]) == [
        "ART-021",
        "TKT-1",
    ]


def test_enterprise_route_and_answer_payloads_accept_current_schema():
    route = EnterpriseRouteDecision.model_validate(
        {
            "intent": "product_guidance",
            "tools": ["search_product_guidance"],
            "ticket_id": "",
            "article_id": "",
            "search_query": "refund",
            "ticket_status": "",
            "needs_clarification": False,
            "clarifying_question": "",
        }
    )
    answer = AnswerPayload.model_validate(
        {"answer": "Use the dashboard.", "source_ids": ["ART-021"]}
    )
    assert route.tools == ["search_product_guidance"]
    assert answer.source_ids == ["ART-021"]
