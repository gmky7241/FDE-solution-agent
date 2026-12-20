"""Pydantic models for Cortex JSON payloads and turn results."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class RouteDecision(BaseModel):
    intent: str
    tools: list[str] = Field(default_factory=list)
    ticket_id: str = ""
    search_query: str = ""
    needs_clarification: bool = False
    clarifying_question: str = ""


class RetailRouteDecision(BaseModel):
    intent: str
    tools: list[str] = Field(default_factory=list)
    order_id: str = ""
    ticket_id: str = ""
    policy_id: str = ""
    search_query: str = ""
    needs_clarification: bool = False
    clarifying_question: str = ""


class EnterpriseRouteDecision(BaseModel):
    intent: str
    tools: list[str] = Field(default_factory=list)
    ticket_id: str = ""
    article_id: str = ""
    search_query: str = ""
    ticket_status: str = ""
    needs_clarification: bool = False
    clarifying_question: str = ""


class RelevanceDecision(BaseModel):
    relevant: bool
    reason: str = ""


class ArticleRelevanceItem(BaseModel):
    article_id: str
    relevant: bool
    reason: str = ""


class BatchRelevanceDecision(BaseModel):
    articles: list[ArticleRelevanceItem] = Field(default_factory=list)


class AnswerPayload(BaseModel):
    answer: str
    source_ids: list[str] = Field(default_factory=list)


class EscalationReceipt(BaseModel):
    escalation_id: str
    timestamp: str
    reason: str
    summary: str
    next_step: str


class TurnResult(BaseModel):
    answer: str
    action: Literal["answer", "clarify", "escalate", "refuse"]
    trace: list[dict[str, Any]] = Field(default_factory=list)
    latency_ms: int
    source_ids: list[str] = Field(default_factory=list)
    receipt: EscalationReceipt | None = None


ROUTE_SCHEMA = {
    "type": "json",
    "schema": {
        "type": "object",
        "properties": {
            "intent": {"type": "string"},
            "tools": {"type": "array", "items": {"type": "string"}},
            "ticket_id": {"type": "string"},
            "search_query": {"type": "string"},
            "needs_clarification": {"type": "boolean"},
            "clarifying_question": {"type": "string"},
        },
        "required": [
            "intent",
            "tools",
            "ticket_id",
            "search_query",
            "needs_clarification",
            "clarifying_question",
        ],
    },
}

RETAIL_ROUTE_SCHEMA = {
    "type": "json",
    "schema": {
        "type": "object",
        "properties": {
            "intent": {"type": "string"},
            "tools": {"type": "array", "items": {"type": "string"}},
            "order_id": {"type": "string"},
            "ticket_id": {"type": "string"},
            "policy_id": {"type": "string"},
            "search_query": {"type": "string"},
            "needs_clarification": {"type": "boolean"},
            "clarifying_question": {"type": "string"},
        },
        "required": [
            "intent",
            "tools",
            "order_id",
            "ticket_id",
            "policy_id",
            "search_query",
            "needs_clarification",
            "clarifying_question",
        ],
    },
}

ENTERPRISE_ROUTE_SCHEMA = {
    "type": "json",
    "schema": {
        "type": "object",
        "properties": {
            "intent": {"type": "string"},
            "tools": {"type": "array", "items": {"type": "string"}},
            "ticket_id": {"type": "string"},
            "article_id": {"type": "string"},
            "search_query": {"type": "string"},
            "ticket_status": {"type": "string"},
            "needs_clarification": {"type": "boolean"},
            "clarifying_question": {"type": "string"},
        },
        "required": [
            "intent",
            "tools",
            "ticket_id",
            "article_id",
            "search_query",
            "ticket_status",
            "needs_clarification",
            "clarifying_question",
        ],
    },
}

RELEVANCE_SCHEMA = {
    "type": "json",
    "schema": {
        "type": "object",
        "properties": {
            "relevant": {"type": "boolean"},
            "reason": {"type": "string"},
        },
        "required": ["relevant", "reason"],
    },
}

BATCH_RELEVANCE_SCHEMA = {
    "type": "json",
    "schema": {
        "type": "object",
        "properties": {
            "articles": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "article_id": {"type": "string"},
                        "relevant": {"type": "boolean"},
                        "reason": {"type": "string"},
                    },
                    "required": ["article_id", "relevant", "reason"],
                },
            }
        },
        "required": ["articles"],
    },
}

ANSWER_SCHEMA = {
    "type": "json",
    "schema": {
        "type": "object",
        "properties": {
            "answer": {"type": "string"},
            "source_ids": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["answer", "source_ids"],
    },
}
