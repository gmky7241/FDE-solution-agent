"""Turn-state helpers for traces and results."""

from __future__ import annotations

import time
from typing import Any, Literal, cast

from servicing_agent.models.response import EscalationReceipt, TurnResult


def trace_step(tool: str, outcome: str, detail: dict[str, Any]) -> dict[str, Any]:
    return {"tool": tool, "outcome": outcome, "detail": detail}


def evidence_ids(evidence: dict[str, Any]) -> list[str]:
    ids: list[str] = []
    account = evidence.get("account") or {}
    if account.get("customer_id"):
        ids.append(account["customer_id"])
    for ticket in evidence.get("tickets") or []:
        ids.append(ticket["ticket_id"])
    ticket = evidence.get("ticket") or {}
    if ticket.get("ticket_id"):
        ids.append(ticket["ticket_id"])
    for policy in evidence.get("policies") or []:
        if policy.get("source_id"):
            ids.append(policy["source_id"])
    history = evidence.get("history") or {}
    for item in history.get("transcripts") or []:
        ids.append(item["interaction_id"])
    for item in history.get("case_notes") or []:
        ids.append(item["note_id"])
    profile = evidence.get("profile") or {}
    if profile.get("customer_unique_id"):
        ids.append(profile["customer_unique_id"])
    for order in evidence.get("orders") or []:
        if order.get("order_id"):
            ids.append(order["order_id"])
    order = evidence.get("order") or {}
    if order.get("order_id"):
        ids.append(order["order_id"])
    for field, key in (
        ("interactions", "record_id"),
        ("ticket_events", "event_id"),
        ("reviews", "review_id"),
        ("items", "product_id"),
    ):
        records = evidence.get(field)
        if isinstance(records, list):
            ids.extend(row[key] for row in records if row.get(key))
    policy = evidence.get("policy") or {}
    if policy.get("source_id"):
        ids.append(policy["source_id"])
    deduped: list[str] = []
    for item in ids:
        if item and item not in deduped:
            deduped.append(item)
    return deduped


def turn_result(
    answer: str,
    action: str,
    trace: list[dict[str, Any]],
    started: float,
    evidence: dict[str, Any] | None = None,
    receipt: dict[str, Any] | None = None,
    source_ids: list[str] | None = None,
) -> dict[str, Any]:
    parsed_receipt = EscalationReceipt.model_validate(receipt) if receipt else None
    result = TurnResult(
        answer=answer,
        action=cast(Literal["answer", "clarify", "escalate", "refuse"], action),
        trace=trace,
        latency_ms=int((time.perf_counter() - started) * 1000),
        source_ids=source_ids if source_ids is not None else evidence_ids(evidence or {}),
        receipt=parsed_receipt,
    )
    payload = result.model_dump()
    if parsed_receipt is None:
        payload["receipt"] = None
    return payload
