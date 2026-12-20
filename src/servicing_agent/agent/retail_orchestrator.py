"""Bounded retail servicing agent.

Cortex AI_COMPLETE selects tools. Exact order facts are rendered directly from records.
Python owns session identity, as-of time, observation-driven tool execution,
clarification, source citation checks, and the handoff gate. Only the separate
confirmation flow can persist an escalation.
"""

from __future__ import annotations

import re
import time
from typing import Any

from servicing_agent.agent.grounding import (
    item_facts,
    needs_history,
    next_step,
    order_fact,
    payment_fact,
    review_facts,
    servicing_answer,
    unsafe_operational_answer,
)
from servicing_agent.agent.guardrails import (
    mentioned_order_ids,
    retail_is_high_risk,
    retail_wants_human,
    validate_source_ids,
)
from servicing_agent.agent.observability import summarize_turn
from servicing_agent.agent.prompts import retail_answer_prompt, retail_routing_prompt
from servicing_agent.agent.state import evidence_ids, trace_step, turn_result
from servicing_agent.config import (
    RETAIL_ALLOWED_TOOLS,
    RETAIL_MAX_TOOL_CALLS,
    RETAIL_ORDER_PAGE_SIZE,
)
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
    matches_product,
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
from servicing_agent.ui.orders import (
    customer_facing_order,
    last_recorded_milestone,
    mentioned_ordinal,
    order_table_rows,
    replace_full_order_ids,
    resolve_ordinal_order,
    resolve_short_ref,
)

DISCOVERY_TOOLS = (
    "get_customer_profile",
    "list_customer_orders",
    "list_tickets",
)
ORDER_DEPENDENT_TOOLS = {
    "get_order_details",
    "get_order_items",
    "get_payment_summary",
    "get_order_reviews",
}
PURCHASE_HISTORY_PHRASES = (
    "what orders",
    "which orders",
    "my orders",
    "recent orders",
    "orders have i",
    "previous purchases",
    "purchase history",
    "list my purchases",
    "show my purchases",
    "orders have i placed",
    "show more orders",
    "additional orders",
    "more orders",
)
TICKET_DEPENDENT_TOOLS = {
    "get_ticket",
    "get_ticket_events",
    "get_interactions",
}
KNOWLEDGE_TOOLS = {"get_applicable_policy", "search_retail_guidance"}
ITEM_FIELDS = re.compile(
    r"\b(?:categor(?:y|ies)|attributes?|dimensions?|weight|weigh|height|width|length|size|"
    r"heavy|prices?|freight|shipping cost|costs?|breakdown|what did i buy|what did i order)\b",
    re.IGNORECASE,
)
PAYMENT = re.compile(
    r"\b(?:paid|pay|payments?|settled?|settlement|cleared|voucher|charged)\b", re.IGNORECASE
)
TRACKING = re.compile(
    r"\b(?:where|track\w*|deliver\w*|arrival|arriv\w*|overdue|late|delay\w*|estimate\w*|shipped|shipment|status)\b",
    re.IGNORECASE,
)
LATEST = re.compile(r"\b(?:latest|most recent|last|newest) (?:order|purchase)\b", re.IGNORECASE)
SHORT_REFERENCE = re.compile(
    r"(?:\b(?:order|ref(?:erence)?)\s*#?|#|^\s*)([a-f0-9]{6})\b", re.IGNORECASE
)


def _knowledge_kind(prompt: str, intent: str, tools: list[str]) -> str | None:
    """Document classes, not policy topics. New policy families are data."""
    text = prompt.lower()
    if re.search(r"\bfaqs?\b", text):
        return "FAQ"
    if re.search(r"\b(?:procedures?|instructions for servicing)\b", text):
        return "PROCEDURE"
    if re.search(
        r"\b(?:polic(?:y|ies)|warrant(?:y|ies)|refunds?|returns?|cancel(?:lations?)?|eligibility|eligible|commitment|promised)\b",
        text,
    ):
        return "POLICY"
    if ITEM_FIELDS.search(text) and not _asks_for_guide(text) and not next_step(text):
        return None
    if _asks_for_guide(text) or intent == "product_guidance":
        return "PRODUCT_GUIDE"
    if intent in {"faq", "procedure", "policy"}:
        return intent.upper()
    if next_step(text):
        return "POLICY"
    if intent not in {
        "order_status",
        "order_tracking",
        "payment",
        "review",
        "purchase_history",
        "orders",
        "order_items",
    } and KNOWLEDGE_TOOLS.intersection(tools):
        return "ANY"
    return None


def _private_reference(text: str) -> bool:
    return bool(
        re.search(
            r"\b(?:my|our|this|that|these|those|the selected)\s+(?:\w+\s+){0,3}"
            r"(?:orders?|purchases?|accounts?|tickets?|payments?|packages?|deliver(?:y|ies)|shipments?|products?|items?|complaints?|cases?|reviews?)\b"
            r"|\b(?:for me|apply to me|apply to it|in my case|am i eligible|i (?:bought|ordered|paid|purchased))\b",
            text,
            re.IGNORECASE,
        )
    )


def run_retail_turn(
    conn: Any,
    session: RetailSession,
    prompt: str,
    history: list[dict[str, str]] | None = None,
    displayed_order_ids: list[str] | None = None,
    order_limit: int = RETAIL_ORDER_PAGE_SIZE,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    started = time.perf_counter()
    trace: list[dict[str, Any]] = []
    scope = (session.customer_unique_id, session.as_of.isoformat())
    if context and context.get("scope") != scope:
        history, context, displayed_order_ids = [], None, None
    context = context or {}
    # Retrieved assistant text must never become routing instructions on the next turn.
    history = [
        {"role": "user", "content": m["content"].replace(session.customer_unique_id, "[account]")}
        for m in (history or [])
        if m["role"] == "user"
    ][-4:]
    if displayed_order_ids is None:
        displayed_order_ids = list(context.get("displayed_order_ids") or [])
    prompt = (prompt or "").strip().replace(session.customer_unique_id, "[account]")
    if not prompt:
        return _finish_turn("Please enter a servicing question.", "clarify", trace, started)

    more = bool(
        re.fullmatch(r"(?:show )?(?:more|older)(?: orders)?[.!?]?", prompt, re.IGNORECASE)
        and displayed_order_ids
    )
    if more:
        prompt = "Show more orders"
        order_limit = len(displayed_order_ids) + RETAIL_ORDER_PAGE_SIZE
    if displayed_order_ids and re.fullmatch(r"#?\d{1,2}", prompt):
        prompt = f"Order {prompt.lstrip('#')}"
    if (
        context.get("clarifying")
        and context.get("question")
        and (
            resolve_short_ref(prompt, displayed_order_ids)
            or resolve_ordinal_order(prompt, displayed_order_ids)
            or prompt in context.get("ticket_choices", [])
        )
    ):
        prompt = f"{context['question']} Selected: {prompt}"
    route = _route(conn, session, prompt, history, trace)
    intent = str(route.get("intent") or "fallback").lower()
    tools = [tool for tool in route.get("tools", []) if tool in RETAIL_ALLOWED_TOOLS]
    kind = _knowledge_kind(prompt, intent, tools)
    handoff = retail_wants_human(prompt) or retail_is_high_risk(prompt)
    explicit_orders = mentioned_order_ids(prompt)
    if len(explicit_orders) == 1:
        order_id = explicit_orders[0]
    elif len(explicit_orders) > 1:
        order_id = None
    else:
        order_id = resolve_short_ref(prompt, displayed_order_ids) or resolve_ordinal_order(
            prompt, displayed_order_ids
        )
    public_only = bool(
        kind
        and not (
            order_id
            or explicit_orders
            or handoff
            or _private_reference(prompt)
            or needs_history(prompt)
            or next_step(prompt)
            or _asks_for_purchase_history(prompt)
            or (
                context.get("order_id")
                and re.search(r"\b(?:its|this one|that one|to it)\b", prompt, re.IGNORECASE)
            )
        )
    )
    if (
        not handoff
        and not kind
        and not order_id
        and not explicit_orders
        and (
            intent in {"other", "unknown", "unsupported", "fallback", "clarification"} or not tools
        )
        and not (
            needs_history(prompt)
            or ITEM_FIELDS.search(prompt)
            or PAYMENT.search(prompt)
            or (context.get("order_id") and TRACKING.search(prompt))
            or _private_reference(prompt)
            or _asks_for_purchase_history(prompt)
            or re.search(
                r"\b(?:account|orders?|payment|paid|tickets?|complaint|reviews?|support|delivery|purchases?|items?)\b",
                prompt,
                re.IGNORECASE,
            )
        )
    ):
        return _finish_turn(
            "I can help with retail orders, account records, support and company guidance. What would you like to check?",
            "refuse",
            trace,
            started,
            {"context": {"scope": scope}, "reason": "unsupported_request"},
        )
    if public_only:
        # Discard unrelated private tools and prior order/ticket selections, even on model over-routing.
        context = {}
        tools = ["search_retail_guidance"]
    else:
        tools = _ensure_required_tools(prompt, tools, intent, kind)
    follow_up = (
        next_step(prompt)
        or retail_wants_human(prompt)
        or retail_is_high_risk(prompt)
        or needs_history(prompt)
        or (kind and _private_reference(prompt))
        or bool(
            re.search(
                r"\b(it|that|this|its|same|there|they|policy|complaint|ticket)\b",
                prompt,
                re.IGNORECASE,
            )
        )
    )
    listing = _asks_for_purchase_history(prompt) or (
        intent == "purchase_history"
        and not order_id
        and not ORDER_DEPENDENT_TOOLS.intersection(tools)
    )
    if (
        not order_id
        and not explicit_orders
        and not listing
        and not (
            SHORT_REFERENCE.search(prompt)
            or mentioned_ordinal(prompt) is not None
            or LATEST.search(prompt)
        )
        and (follow_up or ORDER_DEPENDENT_TOOLS.intersection(tools))
    ):
        order_id = context.get("order_id")
    ticket_id = next(
        (
            t
            for t in context.get("ticket_choices", [])
            if re.search(rf"(?<!\w){re.escape(t)}(?!\w)", prompt, re.IGNORECASE)
        ),
        None,
    )
    named_ticket = _clean_id(route.get("ticket_id"))
    if (
        not public_only
        and named_ticket
        and re.search(rf"(?<!\w){re.escape(named_ticket)}(?!\w)", prompt, re.IGNORECASE)
    ):
        ticket_id = named_ticket
    if not ticket_id and follow_up and order_id == context.get("order_id"):
        ticket_id = context.get("ticket_id")
    if order_id and "get_order_details" not in tools:
        tools.insert(1, "get_order_details")
    if ticket_id and "get_ticket" not in tools:
        tools.insert(1, "get_ticket")
    policy_id = _clean_id(route.get("policy_id"))
    if policy_id and (
        kind not in {"ANY", "POLICY"}
        or not re.search(rf"(?<!\w){re.escape(policy_id)}(?!\w)", prompt, re.IGNORECASE)
    ):
        policy_id = None
    if policy_id:
        tools = [tool for tool in tools if tool not in KNOWLEDGE_TOOLS] + ["get_applicable_policy"]
        kind = "POLICY"
    search_query = route.get("search_query") or prompt
    if next_step(prompt) and context.get("order_id") == order_id and order_id:
        search_query = context.get("public_query") or search_query
    search_query = re.sub(r"\b[a-f0-9]{32}\b", "", search_query, flags=re.IGNORECASE)
    if ticket_id:
        search_query = re.sub(re.escape(ticket_id), "", search_query, flags=re.IGNORECASE)
    evidence, order_id, ticket_id = _run_tools(
        conn,
        session,
        tools,
        order_id,
        ticket_id,
        policy_id,
        search_query,
        trace,
        kind,
        selection_prompt=prompt if not explicit_orders else "",
    )
    evidence["context"] = {
        "scope": scope,
        "displayed_order_ids": displayed_order_ids if not public_only else [],
        "order_id": context.get("order_id"),
        "ticket_id": context.get("ticket_id"),
        "clarifying": bool(context.get("clarifying")),
        "question": prompt,
        "public_query": search_query if "search_retail_guidance" in tools else None,
    }

    orders = evidence.get("orders") or []
    tickets = evidence.get("tickets") or []
    visible_orders = orders[: max(order_limit, 1)]
    evidence["displayed_orders"] = visible_orders
    if (
        order_id
        and context.get("order_id") == order_id
        and (not ticket_id or context.get("ticket_id") == ticket_id)
    ):
        evidence["prior_refs"] = context.get("verified_refs", [])
    if handoff:
        evidence["reason"] = (
            "human_requested" if retail_wants_human(prompt) else "restricted_action"
        )
        return _finish_turn("", "escalate", trace, started, evidence)
    if _unavailable(evidence.get("profile")):
        evidence["reason"] = "unavailable_account"
        return _finish_turn(
            "I could not verify an account at this replay time.", "refuse", trace, started, evidence
        )
    if evidence.get("invalid_selection"):
        return _finish_turn(
            "I could not find that order. Please check the reference or ask for your recent orders.",
            "clarify",
            trace,
            started,
            evidence,
        )
    if (
        not listing
        and not order_id
        and len(orders) > 1
        and (
            ORDER_DEPENDENT_TOOLS.intersection(tools)
            or re.search(r"\b(?:orders?|products?)\b", prompt, re.IGNORECASE)
            or (kind and _private_reference(prompt))
        )
    ):
        evidence["show_orders"] = True
        question = "Which order should I check? Choose one below or say “the second one.”"
        trace.append(trace_step("clarification", "clarification_required", {"kind": "order"}))
        return _finish_turn(question, "clarify", trace, started, evidence)
    if _needs_ticket_clarification(prompt, ticket_id, tickets):
        question = (
            "Which support request should I check: "
            + ", ".join(ticket["ticket_id"] for ticket in tickets)
            + "?"
        )
        trace.append(trace_step("clarification", "clarification_required", {"kind": "ticket"}))
        return _finish_turn(question, "clarify", trace, started, evidence)

    if order_id and _unavailable(evidence.get("order")):
        return _finish_turn(
            "I could not find that order for the selected customer.",
            "clarify",
            trace,
            started,
            evidence,
        )
    if ticket_id and _unavailable(evidence.get("ticket")):
        return _finish_turn(
            "I could not find that support request for the selected customer.",
            "clarify",
            trace,
            started,
            evidence,
        )

    ticket = evidence.get("ticket") or {}
    if ticket.get("order_id") and order_id and ticket["order_id"] != order_id:
        evidence.pop("ticket", None)
        return _finish_turn(
            "The ticket and order do not match. Which one should I check?",
            "clarify",
            trace,
            started,
            evidence,
        )

    if (
        listing
        and not kind
        and visible_orders
        and not evidence.get("tool_errors")
        and not needs_history(prompt)
        and not next_step(prompt)
    ):
        evidence["show_orders"] = True
        if more and context.get("clarifying"):
            evidence["context"]["question"] = context["question"]
            evidence["context"]["clarifying"] = False
            return _finish_turn(
                "Here are more orders. Which one should I check?",
                "clarify",
                trace,
                started,
                evidence,
            )
        return _finish_turn(
            _fallback_answer(evidence),
            "answer",
            trace,
            started,
            evidence,
            [o["order_id"] for o in visible_orders],
        )
    if (
        route.get("needs_clarification")
        and not public_only
        and route.get("clarifying_question")
        and not order_id
        and not ticket_id
    ):
        return _finish_turn(
            "Which order or support request should I check?", "clarify", trace, started, evidence
        )

    if kind or TICKET_DEPENDENT_TOOLS.intersection(tools) or ticket:
        answer, source_ids, reason = servicing_answer(conn, prompt, evidence, trace)
        evidence["reason"] = reason
        return _finish_turn(
            answer, "escalate" if reason else "answer", trace, started, evidence, source_ids
        )
    if evidence.get("tool_errors") or any(t["outcome"] == "skipped_budget" for t in trace):
        evidence["reason"] = "retrieval_incomplete"
        return _finish_turn(
            "I could not verify all requested records.", "escalate", trace, started, evidence
        )
    for field, label in (("payments", "payment"), ("items", "order item"), ("reviews", "review")):
        if field in evidence and (not evidence[field] or _unavailable(evidence[field])):
            evidence["reason"] = "missing_evidence"
            return _finish_turn(
                f"I couldn’t find a {label} record for this order as of {session.as_of.date()}.",
                "escalate",
                trace,
                started,
                evidence,
            )
    order = evidence.get("order") or {}
    if order.get("order_id"):
        lines = []
        sources = [order["order_id"]]
        if (
            TRACKING.search(prompt)
            or order.get("chronology_flags")
            or (
                order_id
                and not any(key in evidence for key in ("items", "payments", "reviews"))
                and (
                    mentioned_ordinal(prompt) is not None
                    or resolve_short_ref(prompt, displayed_order_ids)
                )
            )
        ):
            lines.append(order_fact(order))
            if order.get("chronology_flags"):
                evidence["reason"] = "conflicting_evidence"
            elif re.search(r"\b(?:why|reason|cause)\b", prompt, re.IGNORECASE):
                lines.append("The order record doesn’t give a reason for the timing.")
        if items := evidence.get("items"):
            lines.append(item_facts(order, items, prompt))
        if payments := evidence.get("payments"):
            payment = payment_fact(order, payments)
            if not payment:
                evidence["reason"] = "missing_payment"
            lines.append(payment or "I couldn’t verify the payment details.")
        if reviews := evidence.get("reviews"):
            lines.append(review_facts(order, reviews))
            sources.extend(r["review_id"] for r in reviews)
        if lines:
            return _finish_turn(
                "\n\n".join(lines),
                "escalate" if evidence.get("reason") else "answer",
                trace,
                started,
                evidence,
                sources,
            )
    answer, source_ids = _answer(conn, prompt, evidence, history, trace, order_limit)
    answer = _append_limitations(prompt, evidence, answer)
    answer = replace_full_order_ids(answer, _order_ids(evidence))
    return _finish_turn(
        answer,
        "escalate" if evidence.get("reason") else "answer",
        trace,
        started,
        evidence,
        source_ids=source_ids,
    )


def _route(
    conn: Any,
    session: RetailSession,
    prompt: str,
    history: list[dict[str, str]],
    trace: list[dict[str, Any]],
) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        parsed = RetailRouteDecision.model_validate(
            complete_json(
                conn,
                retail_routing_prompt(
                    session.as_of.isoformat(sep=" "),
                    prompt,
                    history,
                ),
                RETAIL_ROUTE_SCHEMA,
            )
        )
        trace.append(
            trace_step(
                "ai_complete_route",
                "success",
                {
                    "intent": parsed.intent,
                    "tools": parsed.tools,
                    "ms": int((time.perf_counter() - started) * 1000),
                },
            )
        )
        return parsed.model_dump()
    except Exception as exc:  # noqa: BLE001
        trace.append(
            trace_step(
                "ai_complete_route",
                "error",
                {"error": type(exc).__name__, "ms": int((time.perf_counter() - started) * 1000)},
            )
        )
        return {
            "intent": "fallback",
            "tools": [],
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
    kind: str | None,
    selection_prompt: str,
) -> tuple[dict[str, Any], str | None, str | None]:
    evidence: dict[str, Any] = {
        "knowledge_kind": kind,
        "needs_history": "get_interactions" in tools,
        "needs_ticket": "get_ticket" in tools,
        "session": {"as_of": session.as_of.isoformat(sep=" ")},
    }
    planned = _observation_plan(tools, order_id, ticket_id)
    calls = 0
    discovery = [tool for tool in planned if tool in DISCOVERY_TOOLS]
    dependents = [tool for tool in planned if tool not in DISCOVERY_TOOLS]
    if "get_order_items" in dependents:
        dependents.remove("get_order_items")
        dependents.insert(0, "get_order_items")

    for tool in discovery:
        if calls >= RETAIL_MAX_TOOL_CALLS:
            trace.append(trace_step(tool, "skipped_budget", {"reason": "tool_budget"}))
            continue
        outcome = _execute_one(
            conn, session, tool, order_id, ticket_id, policy_id, search_query, evidence, trace
        )
        if outcome != "skipped_missing_input":
            calls += 1

    # Resolve first-turn references before running item, payment and review tools.
    if not order_id and selection_prompt and evidence.get("orders"):
        ids = [row["order_id"] for row in evidence["orders"]]
        reference = SHORT_REFERENCE.search(selection_prompt)
        if reference:
            order_id = resolve_short_ref(reference.group(1), ids)
        elif LATEST.search(selection_prompt):
            order_id = ids[0]
        elif mentioned_ordinal(selection_prompt) is not None:
            order_id = resolve_ordinal_order(selection_prompt, ids[:RETAIL_ORDER_PAGE_SIZE])
        else:
            order_id = resolve_short_ref(selection_prompt, ids)
        if not order_id and (reference or mentioned_ordinal(selection_prompt) is not None):
            evidence["invalid_selection"] = True
            return evidence, None, None
        if order_id:
            evidence["order"] = evidence["orders"][ids.index(order_id)]
    order_id, ticket_id = _propagate_discovered_ids(evidence, order_id, ticket_id)
    if ticket_id and not order_id:
        match = next((t for t in evidence.get("tickets", []) if t["ticket_id"] == ticket_id), None)
        if match:
            order_id = match["order_id"]
    needs_order_choice = not order_id and len(evidence.get("orders") or []) > 1
    needs_ticket_choice = not ticket_id and len(evidence.get("tickets") or []) > 1

    for tool in dependents:
        if tool in ORDER_DEPENDENT_TOOLS and needs_order_choice:
            trace.append(trace_step(tool, "clarification_required", {"missing": "order_id"}))
            continue
        if tool in TICKET_DEPENDENT_TOOLS and needs_ticket_choice:
            trace.append(trace_step(tool, "clarification_required", {"missing": "ticket_id"}))
            continue
        if calls >= RETAIL_MAX_TOOL_CALLS:
            trace.append(trace_step(tool, "skipped_budget", {"reason": "tool_budget"}))
            continue
        outcome = _execute_one(
            conn, session, tool, order_id, ticket_id, policy_id, search_query, evidence, trace
        )
        if outcome != "skipped_missing_input":
            calls += 1

    evidence["tool_calls"] = calls
    return evidence, order_id, ticket_id


def _observation_plan(tools: list[str], order_id: str | None, ticket_id: str | None) -> list[str]:
    planned = list(tools)
    if (
        any(tool in ORDER_DEPENDENT_TOOLS for tool in planned)
        and not order_id
        and "list_customer_orders" not in planned
    ):
        planned.append("list_customer_orders")
    if (
        any(tool in TICKET_DEPENDENT_TOOLS for tool in planned)
        and not ticket_id
        and "list_tickets" not in planned
    ):
        planned.append("list_tickets")
    return planned


def _propagate_discovered_ids(
    evidence: dict[str, Any], order_id: str | None, ticket_id: str | None
) -> tuple[str | None, str | None]:
    orders = evidence.get("orders") or []
    tickets = evidence.get("tickets") or []
    if not order_id and len(orders) == 1:
        order_id = orders[0]["order_id"]
        evidence["order"] = orders[0]
    if order_id and tickets:
        tickets = [ticket for ticket in tickets if ticket.get("order_id") == order_id]
        evidence["tickets"] = tickets
    if not ticket_id and len(tickets) == 1:
        ticket_id = tickets[0]["ticket_id"]
        evidence["ticket"] = tickets[0]
    if ticket_id and not order_id:
        ticket = evidence.get("ticket") or {}
        if ticket.get("order_id"):
            order_id = ticket["order_id"]
    return order_id, ticket_id


def _execute_one(
    conn: Any,
    session: RetailSession,
    tool: str,
    order_id: str | None,
    ticket_id: str | None,
    policy_id: str | None,
    search_query: str,
    evidence: dict[str, Any],
    trace: list[dict[str, Any]],
) -> str:
    started = time.perf_counter()
    try:
        outcome = _execute_tool(
            conn, session, tool, order_id, ticket_id, policy_id, search_query, evidence
        )
    except Exception as exc:  # noqa: BLE001
        outcome = "error"
        trace.append(
            trace_step(
                tool,
                outcome,
                {
                    "error": type(exc).__name__,
                    "ms": int((time.perf_counter() - started) * 1000),
                },
            )
        )
        evidence.setdefault("tool_errors", []).append(tool)
        return outcome
    trace.append(trace_step(tool, outcome, {"ms": int((time.perf_counter() - started) * 1000)}))
    return outcome


def _execute_tool(
    conn: Any,
    session: RetailSession,
    tool: str,
    order_id: str | None,
    ticket_id: str | None,
    policy_id: str | None,
    search_query: str,
    evidence: dict[str, Any],
) -> str:
    if tool == "get_customer_profile":
        profile = get_customer_profile(conn, session)
        evidence["profile"] = _dump(profile)
        return "unavailable" if isinstance(profile, UnavailableRecord) else "success"
    if tool == "list_customer_orders":
        evidence["orders"] = [_dump(item) for item in list_customer_orders(conn, session)]
        return "success"
    if tool == "get_order_details":
        if not order_id:
            return "skipped_missing_input"
        order = get_order_details(conn, session, order_id)
        evidence["order"] = _dump(order)
        return "unavailable" if isinstance(order, UnavailableRecord) else "success"
    if tool == "get_order_items":
        if not order_id:
            return "skipped_missing_input"
        items = get_order_items(conn, session, order_id)
        evidence["items"] = _dump_list(items)
        return "unavailable" if isinstance(items, UnavailableRecord) else "success"
    if tool == "get_payment_summary":
        if not order_id:
            return "skipped_missing_input"
        payments = get_payment_summary(conn, session, order_id)
        evidence["payments"] = _dump(payments)
        return "unavailable" if isinstance(payments, UnavailableRecord) else "success"
    if tool == "get_order_reviews":
        if not order_id:
            return "skipped_missing_input"
        reviews = get_order_reviews(conn, session, order_id)
        evidence["reviews"] = _dump_list(reviews)
        return "unavailable" if isinstance(reviews, UnavailableRecord) else "success"
    if tool == "list_tickets":
        evidence["tickets"] = [_dump(item) for item in list_tickets(conn, session, order_id)]
        return "success"
    if tool == "get_ticket":
        if not ticket_id:
            return "skipped_missing_input"
        ticket = get_ticket(conn, session, ticket_id)
        evidence["ticket"] = _dump(ticket)
        return "unavailable" if isinstance(ticket, UnavailableRecord) else "success"
    if tool == "get_ticket_events":
        if not ticket_id:
            return "skipped_missing_input"
        events = get_ticket_events(conn, session, ticket_id)
        evidence["ticket_events"] = _dump_list(events)
        return "unavailable" if isinstance(events, UnavailableRecord) else "success"
    if tool == "get_interactions":
        if not ticket_id:
            return "skipped_missing_input"
        interactions = get_interactions(conn, session, ticket_id)
        evidence["interactions"] = _dump_list(interactions)
        return "unavailable" if isinstance(interactions, UnavailableRecord) else "success"
    if tool == "search_retail_guidance":
        try:
            items = evidence.get("items")
            items = items if isinstance(items, list) else []
            kind = evidence.get("knowledge_kind")
            documents = search_retail_guidance(
                conn, session, search_query, doc_type=None if kind == "ANY" else kind, items=items
            )
            documents = [
                doc
                for doc in documents
                if (kind in (None, "ANY", doc.doc_type)) and matches_product(doc, items)
            ]
        except Exception as exc:  # noqa: BLE001
            evidence["policies"] = []
            evidence.setdefault("tool_errors", []).append(tool)
            evidence["search_error"] = type(exc).__name__
            return "error"
        evidence["policies"] = [_dump(item) for item in documents]
        evidence.setdefault("citations", []).extend(
            _dump(customer_citation(item)) for item in documents
        )
        return "success" if documents else "unavailable"
    if tool == "get_applicable_policy":
        if not policy_id:
            return "skipped_missing_input"
        items = evidence.get("items")
        policy = get_applicable_policy(
            conn, session, policy_id, items=items if isinstance(items, list) else None
        )
        evidence["policy"] = _dump(policy)
        if isinstance(policy, KnowledgeDocument):
            evidence.setdefault("citations", []).append(_dump(customer_citation(policy)))
            return "success"
        return "unavailable"
    return "skipped_missing_input"


def _answer(
    conn: Any,
    prompt: str,
    evidence: dict[str, Any],
    history: list[dict[str, str]],
    trace: list[dict[str, Any]],
    order_limit: int,
) -> tuple[str, list[str]]:
    displayed = evidence.get("displayed_orders") or (evidence.get("orders") or [])[:order_limit]
    profile = dict(evidence.get("profile") or {})
    profile.pop("customer_unique_id", None)
    safe_evidence = {
        "session": evidence.get("session"),
        "profile": profile,
        "orders": [customer_facing_order(order) for order in displayed],
        "order_count": len(evidence.get("orders") or []),
        "order": (customer_facing_order(evidence["order"]) if evidence.get("order") else None),
        "items": evidence.get("items"),
        "payments": evidence.get("payments"),
        "reviews": evidence.get("reviews"),
        "tool_errors": evidence.get("tool_errors", []),
        "limitations": _limitation_notes(prompt, evidence),
    }
    allowed = evidence_ids(safe_evidence)
    if profile and not allowed:
        allowed.append("profile")
    safe_evidence["citation_ids"] = allowed
    started = time.perf_counter()
    try:
        parsed = AnswerPayload.model_validate(
            complete_json(conn, retail_answer_prompt(prompt, safe_evidence, history), ANSWER_SCHEMA)
        )
        source_ids = validate_source_ids(parsed.source_ids, allowed)
        evidence["invalid_citations"] = len(set(parsed.source_ids) - set(allowed))
        trace.append(
            trace_step(
                "ai_complete_answer",
                "success",
                {
                    "source_ids": source_ids,
                    "ms": int((time.perf_counter() - started) * 1000),
                },
            )
        )
        if (
            not parsed.answer
            or not source_ids
            or (safe_evidence["order"] and safe_evidence["order"].get("order_id") not in source_ids)
            or evidence["invalid_citations"]
            or unsafe_operational_answer(parsed.answer, safe_evidence)
        ):
            trace.append(trace_step("answer_validation", "fallback", {}))
            return _verified_fallback(evidence)
        return parsed.answer, [
            evidence["profile"]["customer_unique_id"] if source == "profile" else source
            for source in source_ids
        ]
    except Exception as exc:  # noqa: BLE001
        trace.append(
            trace_step(
                "ai_complete_answer",
                "error",
                {"error": type(exc).__name__, "ms": int((time.perf_counter() - started) * 1000)},
            )
        )
        return _verified_fallback(evidence)


def _verified_fallback(evidence: dict[str, Any]) -> tuple[str, list[str]]:
    order = evidence.get("order") or {}
    if order.get("order_id"):
        payment = payment_fact(order, evidence.get("payments") or {})
        if payment and not any(key in evidence for key in ("reviews", "items")):
            return payment, [order["order_id"]]
        if any(k in evidence for k in ("payments", "reviews", "items")):
            evidence["reason"] = "answer_unavailable"
        return order_fact(order), [order["order_id"]]
    if evidence.get("displayed_orders"):
        return _fallback_answer(evidence), [row["order_id"] for row in evidence["displayed_orders"]]
    evidence["reason"] = "answer_unavailable"
    return "I could not verify a reliable answer.", []


def _asks_for_guide(prompt: str) -> bool:
    text = prompt.lower()
    return bool(
        re.search(r"\b(?:products?|items?)\b", text)
        and re.search(r"\b(?:guides?|guidance|understand|use|instructions?|manual)\b", text)
    )


def _ensure_required_tools(
    prompt: str, tools: list[str], intent: str, kind: str | None
) -> list[str]:
    ordered: list[str] = []
    required = ["get_customer_profile"]
    text = prompt.lower()
    if (
        _asks_for_purchase_history(prompt)
        or intent == "purchase_history"
        or any(
            word in text for word in ("order", "deliver", "purchase", "payment", "item", "review")
        )
    ):
        required.append("list_customer_orders")
    if (
        TRACKING.search(text)
        or intent == "order_status"
        or any(word in text for word in ("deliver", "where is", "overdue", "status", "evidence"))
    ):
        required.append("get_order_details")
    if (
        kind == "PRODUCT_GUIDE"
        or ITEM_FIELDS.search(text)
        or intent == "order_items"
        or any(word in text for word in ("item", "items", "product"))
        or (kind and re.search(r"\b(?:returns?|warrant\w*|refunds?|damaged)\b", text))
    ):
        required.append("get_order_items")
    if intent == "payment" or PAYMENT.search(text):
        required.append("get_payment_summary")
    if intent == "review" or "review" in text:
        required.append("get_order_reviews")
    if (
        intent in {"support_history", "ticket_status", "history"}
        or any(word in text for word in ("ticket", "complaint", "case status", "support"))
        or needs_history(prompt)
        or next_step(prompt)
    ):
        required.extend(
            [
                "list_customer_orders",
                "list_tickets",
                "get_ticket",
                "get_ticket_events",
                "get_order_details",
            ]
        )
    if needs_history(prompt) or next_step(prompt) or intent in {"support_history", "history"}:
        required.append("get_interactions")
    if kind:
        required.append("search_retail_guidance")
    else:
        tools = [t for t in tools if t not in KNOWLEDGE_TOOLS]
    for tool in required + tools:
        if tool in RETAIL_ALLOWED_TOOLS and tool not in ordered:
            ordered.append(tool)
    return ordered


def _fallback_answer(evidence: dict[str, Any]) -> str:
    profile = evidence.get("profile") or {}
    if not profile or profile.get("available") is False:
        return "I could not load the selected customer at this replay time."
    orders = evidence.get("displayed_orders") or evidence.get("orders") or []
    count = profile.get("visible_order_count", len(orders))
    return f"I found {count} {'order' if count == 1 else 'orders'}. Ask about any order by its number or reference."


def _limitation_notes(prompt: str, evidence: dict[str, Any]) -> list[str]:
    notes: list[str] = []
    text = prompt.lower()
    tickets = evidence.get("tickets")
    interactions = evidence.get("interactions")
    if any(word in text for word in ("representative", "told me", "support", "ticket", "called")):
        if "list_tickets" in evidence.get("tool_errors", []):
            notes.append("Support history could not be retrieved.")
        elif tickets == [] or interactions in (None, []):
            notes.append("No visible support conversation is available for this customer.")
    order = evidence.get("order") or {}
    if order.get("order_id") and not _unavailable(order) and not order.get("delivery_visible"):
        notes.append(
            "Customer delivery is not recorded. The last recorded milestone is "
            f"{last_recorded_milestone(order)}."
        )
    if any(word in text for word in ("policy", "return", "refund", "guidance")):
        policy = evidence.get("policy")
        if "search_retail_guidance" in evidence.get("tool_errors", []) or not (
            evidence.get("policies") or (policy and not _unavailable(policy))
        ):
            notes.append("Approved policy text is not available.")
    return notes


def _append_limitations(prompt: str, evidence: dict[str, Any], answer: str) -> str:
    notes = _limitation_notes(prompt, evidence)
    answer_text = answer.lower()
    missing = []
    for note in notes:
        if note.lower() in answer_text:
            continue
        if note.startswith("Customer delivery is not recorded") and (
            "delivery is not recorded" in answer_text
            or "cannot be confirmed" in answer_text
            or "cannot confirm" in answer_text
        ):
            continue
        if note.startswith("Customer delivery is not recorded") and (
            "last recorded milestone" in answer_text
        ):
            missing.append("Customer delivery is not recorded.")
            continue
        if note == "Approved policy text is not available." and (
            "policy text is not available" in answer_text
            or "policy is not available" in answer_text
        ):
            continue
        if note == "No visible support conversation is available for this customer." and (
            "no visible support conversation" in answer_text
        ):
            continue
        missing.append(note)
    if not missing:
        return answer
    return answer.rstrip() + " " + " ".join(missing)


def _asks_for_purchase_history(prompt: str) -> bool:
    text = prompt.lower()
    return any(phrase in text for phrase in PURCHASE_HISTORY_PHRASES)


def _needs_ticket_clarification(
    prompt: str, ticket_id: str | None, tickets: list[dict[str, Any]]
) -> bool:
    text = prompt.lower()
    return (
        not ticket_id
        and len(tickets) > 1
        and (
            needs_history(text)
            or next_step(text)
            or any(word in text for word in ("ticket", "support", "case", "complaint"))
        )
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


def _order_ids(evidence: dict[str, Any]) -> list[str]:
    ids: list[str] = []
    for order in evidence.get("orders") or []:
        if order.get("order_id"):
            ids.append(str(order["order_id"]))
    order = evidence.get("order") or {}
    if order.get("order_id"):
        ids.append(str(order["order_id"]))
    return ids


def _clean_id(value: Any) -> str | None:
    text = str(value or "").strip()
    return text or None


def _finish_turn(
    answer: str,
    action: str,
    trace: list[dict[str, Any]],
    started: float,
    evidence: dict[str, Any] | None = None,
    source_ids: list[str] | None = None,
) -> dict[str, Any]:
    evidence = evidence or {}
    ctx = evidence.get("context") or {}
    order = evidence.get("order") or {}
    ticket = evidence.get("ticket") or {}
    if action == "clarify" and ctx.get("clarifying"):
        action = "escalate"
        evidence["reason"] = "unresolved_clarification"
        answer = "I still cannot identify the requested record."
    if action == "escalate":
        trace.append(trace_step("escalation_gate", "pending", {"reason": evidence.get("reason")}))
        answer = (
            answer
            + "\n\nThis request needs a person to review it. A handoff record is not created yet."
        ).strip()
    result = turn_result(answer, action, trace, started, evidence, source_ids=source_ids or [])
    result["context"] = {
        **ctx,
        "clarifying": action == "clarify",
        "displayed_order_ids": (
            [row["order_id"] for row in evidence["displayed_orders"]]
            if evidence.get("show_orders")
            else ctx.get("displayed_order_ids", [])
        ),
        "order_id": order.get("order_id"),
        "ticket_id": ticket.get("ticket_id")
        or (ctx.get("ticket_id") if order.get("order_id") == ctx.get("order_id") else None),
        "verified_refs": list(
            dict.fromkeys([*evidence.get("prior_refs", []), *result["source_ids"]])
        ),
        "ticket_choices": [t["ticket_id"] for t in evidence.get("tickets") or []],
    }
    result["reason"] = evidence.get("reason")
    result["ticket"] = {
        k: ticket[k] for k in ("ticket_id", "visible_status", "visible_status_at") if k in ticket
    }
    result["citations"] = [
        c for c in evidence.get("citations", []) if c["source_id"] in result["source_ids"]
    ]
    result["retrieved_ids"] = evidence_ids(evidence)
    result["invalid_citations"] = evidence.get("invalid_citations", 0)
    result["diagnostics"] = summarize_turn(
        result["trace"],
        latency_ms=result["latency_ms"],
        action=result["action"],
        source_ids=result["source_ids"],
        retrieved_ids=result["retrieved_ids"],
        reason=result["reason"],
    )
    result["displayed_orders"] = evidence.get("displayed_orders") or []
    if evidence.get("show_orders") and action != "escalate":
        result["order_rows"] = order_table_rows(evidence["orders"])
        result["order_choices"] = [order["order_id"] for order in evidence["orders"]]
    return result
