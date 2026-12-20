"""Sanitized per-turn diagnostics for the retail agent."""

from __future__ import annotations

import hashlib
from typing import Any

MODEL_TOOLS = {"ai_complete_route", "ai_complete_answer", "article_relevance"}
SEARCH_TOOLS = {"search_retail_guidance", "search_product_guidance"}
SQL_TOOLS = {
    "get_applicable_policy",
    "get_customer_profile",
    "list_customer_orders",
    "get_order_details",
    "get_order_items",
    "get_payment_summary",
    "get_order_reviews",
    "list_tickets",
    "get_ticket",
    "get_ticket_events",
    "get_interactions",
    "get_account_profile",
    "list_my_tickets",
    "get_ticket_details",
    "get_ticket_conversation",
    "get_latest_ticket_update",
    "list_available_product_guidance",
    "get_knowledge_article",
}

INTENTS = {
    "order_status",
    "purchase_history",
    "orders",
    "order_items",
    "payment",
    "review",
    "ticket_status",
    "support",
    "history",
    "policy",
    "faq",
    "procedure",
    "product_guidance",
    "escalation",
    "account",
    "clarification",
    "fallback",
    "order_tracking",
    "delivery_status",
    "support_history",
    "ticket_list",
    "conversation",
    "combined",
}


def safe_refs(ids: list[str]) -> list[str]:
    return ["ref-" + hashlib.sha256(value.encode()).hexdigest()[:10] for value in ids]


def _step_ms(step: dict[str, Any]) -> int:
    detail = step.get("detail") or {}
    value = detail.get("ms")
    return int(value) if isinstance(value, int | float) else 0


def summarize_turn(
    trace: list[dict[str, Any]],
    *,
    latency_ms: int,
    action: str,
    source_ids: list[str],
    retrieved_ids: list[str] | None = None,
    reason: str | None = None,
) -> dict[str, Any]:
    routing_ms = 0
    answer_ms = 0
    relevance_ms = 0
    sql_ms = 0
    search_ms = 0
    model_calls = 0
    relevance_counted = False
    intent = "unknown"
    tool_outcomes: list[dict[str, str]] = []
    for step in trace:
        tool = str(step.get("tool") or "")
        outcome = str(step.get("outcome") or "")
        elapsed = _step_ms(step)
        if tool in MODEL_TOOLS:
            if tool == "article_relevance":
                if not relevance_counted:
                    model_calls += 1
                    relevance_counted = True
            else:
                model_calls += 1
        if tool in {"ai_complete_route", "deterministic_route"}:
            routing_ms += elapsed
            name = str(step["detail"].get("intent", "fallback")).lower()
            intent = name if name in INTENTS else "other"
        elif tool == "ai_complete_answer":
            answer_ms += elapsed
        elif tool == "article_relevance":
            relevance_ms += elapsed
        elif tool in SEARCH_TOOLS:
            search_ms += elapsed
        elif tool in SQL_TOOLS:
            sql_ms += elapsed
        if tool:
            tool_outcomes.append({"tool": tool, "outcome": outcome})
    return {
        "routing_ms": routing_ms,
        "sql_ms": sql_ms,
        "search_ms": search_ms,
        "answer_ms": answer_ms,
        "relevance_ms": relevance_ms,
        "latency_ms": latency_ms,
        "model_calls": model_calls,
        "tool_outcomes": tool_outcomes,
        "intent": intent,
        "model_ms": routing_ms + answer_ms + relevance_ms,
        "decision_reason": reason,
        "fallback": any(
            s["outcome"] in {"error", "fallback", "rejected", "skipped_budget"} for s in trace
        ),
        "evidence_ids": safe_refs(source_ids),
        "retrieved_ids": safe_refs(retrieved_ids or []),
        "action": action,
    }
