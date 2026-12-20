"""Bounded retail servicing agent.

Cortex AI_COMPLETE selects tools and writes the grounded reply.
Python owns session identity, as-of time, tool execution, clarification,
source citation checks, and the handoff gate. Escalation writes stay in
the later controlled-escalation milestone.
"""

from __future__ import annotations

import time
from typing import Any

from servicing_agent.agent.guardrails import (
    is_high_risk,
    mentioned_order_ids,
    retail_needs_reconciliation,
    validate_source_ids,
    wants_human,
)
from servicing_agent.agent.prompts import retail_answer_prompt, retail_routing_prompt
from servicing_agent.agent.state import evidence_ids, trace_step, turn_result
from servicing_agent.config import RETAIL_ALLOWED_TOOLS, RETAIL_MAX_TOOL_CALLS
from servicing_agent.models.response import (
    ANSWER_SCHEMA,
    RETAIL_ROUTE_SCHEMA,
    AnswerPayload,
    RetailRouteDecision,
)
from servicing_agent.models.retail import RetailSession, UnavailableRecord
from servicing_agent.models.support import KnowledgeDocument
from servicing_agent.services.cortex_ai import complete_json
from servicing_agent.tools.knowledge_retail import (
    customer_citation,
    get_applicable_policy,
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
from servicing_agent.tools.support import (
    get_interactions,
    get_ticket,
    get_ticket_events,
    list_tickets,
)


def run_retail_turn(
    conn: Any,
    session: RetailSession,
    prompt: str,
    history: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    started = time.perf_counter()
    trace: list[dict[str, Any]] = []
    history = history or []
    prompt = (prompt or "").strip()
    if not prompt:
        return turn_result("Please enter a servicing question.", "clarify", trace, started)

    route = _route(conn, session, prompt, history, trace)
    tools = [tool for tool in route.get("tools", []) if tool in RETAIL_ALLOWED_TOOLS]
    if not tools:
        tools = _fallback_tools(prompt)
    tools = _ensure_required_tools(prompt, tools)

    order_ids = mentioned_order_ids(prompt)
    order_id = _clean_id(route.get("order_id")) or (order_ids[0] if len(order_ids) == 1 else None)
    ticket_id = _clean_id(route.get("ticket_id"))
    policy_id = _clean_id(route.get("policy_id"))
    search_query = route.get("search_query") or prompt
    evidence = _run_tools(conn, session, tools, order_id, ticket_id, policy_id, search_query, trace)

    orders = evidence.get("orders") or []
    tickets = evidence.get("tickets") or []
    if not order_id and len(orders) == 1:
        order_id = orders[0]["order_id"]
        evidence["order"] = orders[0]
    if not ticket_id and len(tickets) == 1:
        ticket_id = tickets[0]["ticket_id"]
        evidence["ticket"] = tickets[0]

    if _needs_order_clarification(prompt, order_id, orders):
        question = (
            "Which order should I check: " + ", ".join(order["order_id"] for order in orders) + "?"
        )
        return turn_result(question, "clarify", trace, started, evidence)
    if _needs_ticket_clarification(prompt, ticket_id, tickets):
        question = (
            "Which support request should I check: "
            + ", ".join(ticket["ticket_id"] for ticket in tickets)
            + "?"
        )
        return turn_result(question, "clarify", trace, started, evidence)

    if order_id and _unavailable(evidence.get("order")):
        return turn_result(
            "I could not find that order for the selected customer.",
            "clarify",
            trace,
            started,
            evidence,
        )
    if ticket_id and _unavailable(evidence.get("ticket")):
        return turn_result(
            "I could not find that support request for the selected customer.",
            "clarify",
            trace,
            started,
            evidence,
        )

    if wants_human(prompt) or is_high_risk(prompt):
        trace.append(trace_step("escalation_gate", "pending", {"reason": "handoff_required"}))
        return turn_result(
            "This request needs a person to review it. A handoff record is not created yet.",
            "escalate",
            trace,
            started,
            evidence,
        )

    if route.get("needs_clarification") and route.get("clarifying_question"):
        return turn_result(route["clarifying_question"], "clarify", trace, started, evidence)

    answer, source_ids = _answer(conn, prompt, evidence, history, trace)
    return turn_result(answer, "answer", trace, started, evidence, source_ids=source_ids)


def _route(
    conn: Any,
    session: RetailSession,
    prompt: str,
    history: list[dict[str, str]],
    trace: list[dict[str, Any]],
) -> dict[str, Any]:
    try:
        parsed = RetailRouteDecision.model_validate(
            complete_json(
                conn,
                retail_routing_prompt(
                    session.customer_unique_id,
                    session.as_of.isoformat(sep=" "),
                    prompt,
                    history,
                ),
                RETAIL_ROUTE_SCHEMA,
            )
        )
        trace.append(
            trace_step("ai_complete_route", "ok", {"intent": parsed.intent, "tools": parsed.tools})
        )
        return parsed.model_dump()
    except Exception as exc:  # noqa: BLE001
        trace.append(trace_step("ai_complete_route", "error", {"error": type(exc).__name__}))
        return {
            "intent": "fallback",
            "tools": _fallback_tools(prompt),
            "order_id": "",
            "ticket_id": "",
            "policy_id": "",
            "search_query": prompt,
            "needs_clarification": False,
            "clarifying_question": "",
        }


def _run_tools(
    conn: Any,
    session: RetailSession,
    tools: list[str],
    order_id: str | None,
    ticket_id: str | None,
    policy_id: str | None,
    search_query: str,
    trace: list[dict[str, Any]],
) -> dict[str, Any]:
    evidence: dict[str, Any] = {
        "session": {
            "customer_unique_id": session.customer_unique_id,
            "as_of": session.as_of.isoformat(sep=" "),
        }
    }
    calls = 0
    for tool in tools:
        if calls >= RETAIL_MAX_TOOL_CALLS:
            break
        started = time.perf_counter()
        try:
            _execute_tool(
                conn, session, tool, order_id, ticket_id, policy_id, search_query, evidence
            )
            calls += 1
            trace.append(
                trace_step(tool, "ok", {"ms": int((time.perf_counter() - started) * 1000)})
            )
        except Exception as exc:  # noqa: BLE001
            calls += 1
            trace.append(trace_step(tool, "error", {"error": type(exc).__name__}))
            evidence.setdefault("tool_errors", []).append(tool)
    if "profile" not in evidence:
        try:
            evidence["profile"] = _dump(get_customer_profile(conn, session))
            trace.append(trace_step("get_customer_profile", "ok", {"forced": True}))
        except Exception as exc:  # noqa: BLE001
            trace.append(trace_step("get_customer_profile", "error", {"error": type(exc).__name__}))
            evidence["profile"] = None
    return evidence


def _execute_tool(
    conn: Any,
    session: RetailSession,
    tool: str,
    order_id: str | None,
    ticket_id: str | None,
    policy_id: str | None,
    search_query: str,
    evidence: dict[str, Any],
) -> None:
    if tool == "get_customer_profile":
        evidence["profile"] = _dump(get_customer_profile(conn, session))
    elif tool == "list_customer_orders":
        evidence["orders"] = [_dump(item) for item in list_customer_orders(conn, session)]
    elif tool == "get_order_details" and order_id:
        evidence["order"] = _dump(get_order_details(conn, session, order_id))
    elif tool == "get_order_items" and order_id:
        evidence["items"] = _dump_list(get_order_items(conn, session, order_id))
    elif tool == "get_payment_summary" and order_id:
        evidence["payments"] = _dump(get_payment_summary(conn, session, order_id))
    elif tool == "get_order_reviews":
        evidence["reviews"] = _dump_list(get_order_reviews(conn, session, order_id))
    elif tool == "list_tickets":
        evidence["tickets"] = [_dump(item) for item in list_tickets(conn, session, order_id)]
    elif tool == "get_ticket":
        if ticket_id:
            evidence["ticket"] = _dump(get_ticket(conn, session, ticket_id))
        else:
            evidence["tickets"] = [_dump(item) for item in list_tickets(conn, session, order_id)]
    elif tool == "get_ticket_events" and ticket_id:
        evidence["ticket_events"] = _dump_list(get_ticket_events(conn, session, ticket_id))
    elif tool == "get_interactions" and ticket_id:
        evidence["interactions"] = _dump_list(get_interactions(conn, session, ticket_id))
    elif tool == "search_retail_guidance":
        documents = search_retail_guidance(conn, session, search_query)
        evidence["policies"] = [_dump(item) for item in documents]
        evidence["citations"] = [_dump(customer_citation(item)) for item in documents]
    elif tool == "get_applicable_policy" and policy_id:
        policy = get_applicable_policy(conn, session, policy_id)
        evidence["policy"] = _dump(policy)
        if isinstance(policy, KnowledgeDocument):
            evidence.setdefault("citations", []).append(_dump(customer_citation(policy)))


def _answer(
    conn: Any,
    prompt: str,
    evidence: dict[str, Any],
    history: list[dict[str, str]],
    trace: list[dict[str, Any]],
) -> tuple[str, list[str]]:
    allowed = evidence_ids(evidence)
    safe_evidence = {
        "session": evidence.get("session"),
        "profile": evidence.get("profile"),
        "orders": evidence.get("orders"),
        "order": evidence.get("order"),
        "items": evidence.get("items"),
        "payments": evidence.get("payments"),
        "reviews": evidence.get("reviews"),
        "tickets": evidence.get("tickets"),
        "ticket": evidence.get("ticket"),
        "ticket_events": evidence.get("ticket_events"),
        "interactions": evidence.get("interactions"),
        "policies": evidence.get("policies"),
        "policy": evidence.get("policy"),
        "citations": evidence.get("citations"),
        "tool_errors": evidence.get("tool_errors", []),
    }
    try:
        parsed = AnswerPayload.model_validate(
            complete_json(conn, retail_answer_prompt(prompt, safe_evidence, history), ANSWER_SCHEMA)
        )
        source_ids = validate_source_ids(parsed.source_ids, allowed)
        trace.append(trace_step("ai_complete_answer", "ok", {"source_ids": source_ids}))
        return parsed.answer or _fallback_answer(evidence), source_ids
    except Exception as exc:  # noqa: BLE001
        trace.append(trace_step("ai_complete_answer", "error", {"error": type(exc).__name__}))
        return _fallback_answer(evidence), allowed


def _ensure_required_tools(prompt: str, tools: list[str]) -> list[str]:
    ordered: list[str] = []
    required = ["get_customer_profile"]
    text = prompt.lower()
    if any(word in text for word in ("order", "deliver", "purchase", "payment")):
        required.append("list_customer_orders")
    if any(word in text for word in ("ticket", "support request", "case")):
        required.extend(["list_tickets", "get_ticket"])
    if retail_needs_reconciliation(prompt):
        required.extend(["list_tickets", "get_interactions", "search_retail_guidance"])
    if any(word in text for word in ("policy", "return", "refund", "guidance")):
        required.append("search_retail_guidance")
    for tool in required + tools:
        if tool in RETAIL_ALLOWED_TOOLS and tool not in ordered:
            ordered.append(tool)
    return ordered[:RETAIL_MAX_TOOL_CALLS]


def _fallback_tools(prompt: str) -> list[str]:
    return _ensure_required_tools(prompt, ["get_customer_profile", "list_customer_orders"])


def _fallback_answer(evidence: dict[str, Any]) -> str:
    profile = evidence.get("profile") or {}
    if not profile or profile.get("available") is False:
        return "I could not load the selected customer at this replay time."
    return (
        f"Customer {profile['customer_unique_id']} has "
        f"{profile.get('visible_order_count', 0)} visible orders at the session replay time."
    )


def _needs_order_clarification(
    prompt: str, order_id: str | None, orders: list[dict[str, Any]]
) -> bool:
    text = prompt.lower()
    return (
        not order_id
        and len(orders) > 1
        and any(word in text for word in ("order", "deliver", "payment", "item"))
    )


def _needs_ticket_clarification(
    prompt: str, ticket_id: str | None, tickets: list[dict[str, Any]]
) -> bool:
    text = prompt.lower()
    return (
        not ticket_id
        and len(tickets) > 1
        and any(word in text for word in ("ticket", "support request", "case"))
    )


def _dump(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump()
    return value


def _dump_list(value: Any) -> Any:
    if isinstance(value, UnavailableRecord):
        return value.model_dump()
    if isinstance(value, list):
        return [_dump(item) for item in value]
    return value


def _unavailable(value: Any) -> bool:
    return isinstance(value, dict) and value.get("available") is False


def _clean_id(value: Any) -> str | None:
    text = str(value or "").strip()
    return text or None
