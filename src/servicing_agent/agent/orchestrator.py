"""Bounded telecom servicing agent.

Cortex AI_COMPLETE selects tools and writes the grounded reply.
Python owns identity, tool execution, source priority, and escalation.
"""

from __future__ import annotations

import time
from typing import Any

from servicing_agent.agent.guardrails import (
    detect_conflict,
    is_high_risk,
    mentioned_foreign_customer,
    mentioned_ticket_id,
    needs_reconciliation,
    public_history_summary,
    wants_human,
)
from servicing_agent.agent.prompts import answer_prompt, routing_prompt
from servicing_agent.agent.state import evidence_ids, trace_step, turn_result
from servicing_agent.config import ALLOWED_TOOLS, MAX_TOOL_CALLS
from servicing_agent.models.response import (
    ANSWER_SCHEMA,
    ROUTE_SCHEMA,
    AnswerPayload,
    RouteDecision,
)
from servicing_agent.services.cortex_ai import complete_json
from servicing_agent.tools.customer import lookup_account, lookup_activity, lookup_product
from servicing_agent.tools.escalation import create_escalation
from servicing_agent.tools.knowledge import search_guidance
from servicing_agent.tools.tickets import lookup_history, lookup_ticket, lookup_tickets


def run_turn(conn: Any, customer_id: str, prompt: str) -> dict[str, Any]:
    started = time.perf_counter()
    trace: list[dict[str, Any]] = []
    prompt = (prompt or "").strip()
    if not prompt:
        return turn_result("Please enter a servicing question.", "clarify", trace, started)

    foreign = mentioned_foreign_customer(prompt, customer_id)
    if foreign:
        trace.append(trace_step("identity_guard", "blocked", {"foreign_customer": foreign}))
        return turn_result(
            "I can only discuss the account selected for this session.",
            "refuse",
            trace,
            started,
        )

    route = _route(conn, customer_id, prompt, trace)
    tools = [tool for tool in route.get("tools", []) if tool in ALLOWED_TOOLS][:MAX_TOOL_CALLS]
    if not tools:
        tools = _fallback_tools(prompt)

    ticket_id = mentioned_ticket_id(prompt) or _clean_ticket(route.get("ticket_id"))
    tools = _ensure_required_tools(prompt, tools)
    search_query = route.get("search_query") or prompt
    if needs_reconciliation(prompt):
        search_query = "current approved outage credit policy"
    evidence = _run_tools(conn, customer_id, prompt, tools, ticket_id, search_query, trace)

    tickets = evidence.get("tickets") or []
    if not ticket_id and len(tickets) == 1:
        ticket_id = tickets[0]["ticket_id"]
        if "ticket" not in evidence:
            evidence["ticket"] = lookup_ticket(conn, customer_id, ticket_id)
    if (
        "lookup_tickets" in tools
        and not mentioned_ticket_id(prompt)
        and len(tickets) > 1
        and _ticket_question(prompt)
    ):
        question = (
            "Which ticket should I check: " + ", ".join(t["ticket_id"] for t in tickets) + "?"
        )
        return turn_result(question, "clarify", trace, started, evidence)

    if ticket_id and evidence.get("ticket") is None and "lookup_ticket" in tools:
        return turn_result(
            "I could not find that ticket on the selected account.",
            "clarify",
            trace,
            started,
            evidence,
        )

    conflict = detect_conflict(evidence.get("history") or {}, evidence.get("policies") or [])
    if conflict:
        evidence["conflict"] = conflict

    should_escalate = (
        wants_human(prompt)
        or is_high_risk(prompt)
        or bool(conflict)
        or evidence.get("account") is None
    )
    if should_escalate:
        reason = _escalation_reason(prompt, conflict, evidence)
        receipt_wrap = create_escalation(
            conn,
            customer_id,
            reason=reason,
            summary=_escalation_summary(prompt, evidence, conflict),
            evidence_ids=evidence_ids(evidence),
            ticket_id=ticket_id or (tickets[0]["ticket_id"] if len(tickets) == 1 else None),
        )
        trace.append(
            trace_step(
                "create_escalation",
                "duplicate" if receipt_wrap["duplicate"] else "wrote",
                {"escalation_id": receipt_wrap["receipt"]["escalation_id"]},
            )
        )
        answer = _escalation_answer(conflict, receipt_wrap)
        return turn_result(
            answer,
            "escalate",
            trace,
            started,
            evidence,
            receipt_wrap["receipt"],
        )

    if route.get("needs_clarification") and route.get("clarifying_question"):
        return turn_result(route["clarifying_question"], "clarify", trace, started, evidence)

    answer, source_ids = _answer(conn, prompt, evidence, trace)
    return turn_result(answer, "answer", trace, started, evidence, source_ids=source_ids)


def _route(conn: Any, customer_id: str, prompt: str, trace: list[dict[str, Any]]) -> dict[str, Any]:
    try:
        parsed = RouteDecision.model_validate(
            complete_json(conn, routing_prompt(customer_id, prompt), ROUTE_SCHEMA)
        )
        trace.append(
            trace_step(
                "ai_complete_route",
                "ok",
                {"intent": parsed.intent, "tools": parsed.tools},
            )
        )
        return parsed.model_dump()
    except Exception as exc:  # noqa: BLE001
        trace.append(trace_step("ai_complete_route", "error", {"error": type(exc).__name__}))
        return {
            "intent": "fallback",
            "tools": _fallback_tools(prompt),
            "ticket_id": mentioned_ticket_id(prompt) or "",
            "search_query": prompt,
            "needs_clarification": False,
            "clarifying_question": "",
        }


def _run_tools(
    conn: Any,
    customer_id: str,
    prompt: str,
    tools: list[str],
    ticket_id: str | None,
    search_query: str | None,
    trace: list[dict[str, Any]],
) -> dict[str, Any]:
    evidence: dict[str, Any] = {}
    calls = 0
    for tool in tools:
        if calls >= MAX_TOOL_CALLS:
            break
        started = time.perf_counter()
        try:
            if tool == "lookup_account":
                evidence["account"] = lookup_account(conn, customer_id)
            elif tool == "lookup_activity":
                evidence["activity"] = lookup_activity(conn, customer_id)
            elif tool == "lookup_tickets":
                evidence["tickets"] = lookup_tickets(conn, customer_id)
            elif tool == "lookup_ticket":
                if ticket_id:
                    evidence["ticket"] = lookup_ticket(conn, customer_id, ticket_id)
                else:
                    evidence["tickets"] = lookup_tickets(conn, customer_id)
            elif tool == "lookup_history":
                evidence["history"] = lookup_history(conn, customer_id, ticket_id)
            elif tool == "search_guidance":
                evidence["policies"] = search_guidance(conn, search_query or prompt)
            calls += 1
            trace.append(
                trace_step(tool, "ok", {"ms": int((time.perf_counter() - started) * 1000)})
            )
        except Exception as exc:  # noqa: BLE001
            calls += 1
            trace.append(trace_step(tool, "error", {"error": type(exc).__name__}))
            evidence.setdefault("tool_errors", []).append(tool)
    if "account" not in evidence:
        try:
            evidence["account"] = lookup_account(conn, customer_id)
            trace.append(trace_step("lookup_account", "ok", {"forced": True}))
        except Exception as exc:  # noqa: BLE001
            trace.append(trace_step("lookup_account", "error", {"error": type(exc).__name__}))
            evidence["account"] = None
    account = evidence.get("account")
    if account and "product" not in evidence:
        evidence["product"] = lookup_product(conn, account["plan_id"])
    history = evidence.get("history") or {}
    historical_text = " ".join(
        [
            *(item.get("transcript_text") or "" for item in history.get("transcripts", [])),
            *(item.get("note_text") or "" for item in history.get("case_notes", [])),
        ]
    ).lower()
    if (
        "full-month credit" in historical_text or "full month credit" in historical_text
    ) and not evidence.get("policies"):
        evidence["policies"] = search_guidance(conn, "current approved outage credit policy")
        trace.append(trace_step("search_guidance", "ok", {"forced": True}))
    return evidence


def _answer(
    conn: Any, prompt: str, evidence: dict[str, Any], trace: list[dict[str, Any]]
) -> tuple[str, list[str]]:
    safe_evidence = {
        "account": evidence.get("account"),
        "activity": evidence.get("activity"),
        "tickets": evidence.get("tickets"),
        "ticket": evidence.get("ticket"),
        "product": evidence.get("product"),
        "policies": evidence.get("policies"),
        "history": public_history_summary(evidence.get("history") or {}),
        "tool_errors": evidence.get("tool_errors", []),
    }
    try:
        parsed = AnswerPayload.model_validate(
            complete_json(conn, answer_prompt(prompt, safe_evidence), ANSWER_SCHEMA)
        )
        trace.append(trace_step("ai_complete_answer", "ok", {"source_ids": parsed.source_ids}))
        return parsed.answer or _fallback_answer(evidence), parsed.source_ids or evidence_ids(
            evidence
        )
    except Exception as exc:  # noqa: BLE001
        trace.append(trace_step("ai_complete_answer", "error", {"error": type(exc).__name__}))
        return _fallback_answer(evidence), evidence_ids(evidence)


def _ensure_required_tools(prompt: str, tools: list[str]) -> list[str]:
    ordered: list[str] = []
    required: list[str] = []
    if needs_reconciliation(prompt):
        required.extend(["lookup_tickets", "lookup_history", "search_guidance"])
    if _ticket_question(prompt):
        required.extend(["lookup_tickets", "lookup_ticket"])
    for tool in required + tools:
        if tool in ALLOWED_TOOLS and tool not in ordered:
            ordered.append(tool)
    return ordered[:MAX_TOOL_CALLS]


def _fallback_tools(prompt: str) -> list[str]:
    text = prompt.lower()
    tools = ["lookup_account"]
    if _ticket_question(prompt):
        tools.extend(["lookup_tickets", "lookup_ticket"])
    if any(
        word in text
        for word in ("plan", "product", "upgrade", "roam", "restore", "credit", "policy")
    ):
        tools.append("search_guidance")
    if any(word in text for word in ("call", "promised", "follow", "unresolved", "note")):
        tools.append("lookup_history")
    if "activity" in text or "recent" in text:
        tools.append("lookup_activity")
    return tools[:MAX_TOOL_CALLS]


def _fallback_answer(evidence: dict[str, Any]) -> str:
    account = evidence.get("account") or {}
    if not account:
        return "I could not load the selected account."
    return f"Account {account['customer_id']} is {account['account_status']} on {account['plan_name']}."


def _ticket_question(prompt: str) -> bool:
    text = prompt.lower()
    return "ticket" in text or "service request" in text or mentioned_ticket_id(prompt) is not None


def _clean_ticket(value: Any) -> str | None:
    text = str(value or "").strip().upper()
    return text if text.startswith("TKT_") else None


def _escalation_reason(prompt: str, conflict: str | None, evidence: dict[str, Any]) -> str:
    if evidence.get("account") is None:
        return "missing_account"
    if conflict:
        return "conflicting_evidence"
    if is_high_risk(prompt):
        return "out_of_scope"
    if wants_human(prompt):
        return "customer_requested_human"
    return "needs_human_review"


def _escalation_summary(prompt: str, evidence: dict[str, Any], conflict: str | None) -> str:
    if conflict:
        return conflict
    account = evidence.get("account") or {}
    return (
        f"Simulated handoff for {account.get('customer_id', 'unknown')} regarding: {prompt[:180]}"
    )


def _escalation_answer(conflict: str | None, receipt_wrap: dict[str, Any]) -> str:
    receipt = receipt_wrap["receipt"]
    prefix = conflict + " " if conflict else ""
    if receipt_wrap["duplicate"]:
        return (
            f"{prefix}This request already has an open handoff "
            f"{receipt['escalation_id']} from {receipt['timestamp']}. "
            f"{receipt['next_step']}"
        )
    return (
        f"{prefix}I created handoff {receipt['escalation_id']} at {receipt['timestamp']}. "
        f"{receipt['next_step']}"
    )
