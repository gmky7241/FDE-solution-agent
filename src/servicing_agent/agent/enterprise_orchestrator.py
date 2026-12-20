"""Bounded Maple Payments servicing agent.

Cortex AI selects tools and writes grounded answers. Python owns session
identity, reporter authorization, clarification, article relevance, and
citation checks. Ticket status is the dataset snapshot.
"""

from __future__ import annotations

import re
import time
from typing import Any

from servicing_agent.agent.guardrails import validate_source_ids
from servicing_agent.agent.observability import summarize_turn
from servicing_agent.agent.prompts import (
    enterprise_answer_prompt,
    enterprise_batch_relevance_prompt,
    enterprise_routing_prompt,
)
from servicing_agent.agent.state import trace_step, turn_result
from servicing_agent.config import ENTERPRISE_ALLOWED_TOOLS, ENTERPRISE_MAX_TOOL_CALLS
from servicing_agent.knowledge.enterprise_allowlist import is_approved_article
from servicing_agent.models.enterprise import (
    EnterpriseSession,
    KnowledgeArticle,
    SessionRejected,
    TicketPage,
    UnavailableRecord,
)
from servicing_agent.models.response import (
    ANSWER_SCHEMA,
    BATCH_RELEVANCE_SCHEMA,
    ENTERPRISE_ROUTE_SCHEMA,
    AnswerPayload,
    BatchRelevanceDecision,
    EnterpriseRouteDecision,
)
from servicing_agent.services.app_log import get_logger, log_turn
from servicing_agent.services.cortex_ai import complete_json
from servicing_agent.tools.enterprise import (
    get_account_profile,
    get_latest_ticket_update,
    get_ticket_conversation,
    get_ticket_details,
    list_my_tickets,
)
from servicing_agent.tools.knowledge_enterprise import (
    get_knowledge_article,
    list_available_product_guidance,
    search_product_guidance,
)

TICKET_ID_RE = re.compile(r"\bTKT-\d+\b", re.IGNORECASE)
ORDINAL_RE = re.compile(
    r"\b(?:the )?(first|second|third|fourth|fifth|1st|2nd|3rd|4th|5th)(?: one)?\b",
    re.IGNORECASE,
)
LIST_MORE_RE = re.compile(r"\bshow more tickets\b", re.IGNORECASE)
ARTICLE_ID_RE = re.compile(r"\bART-\d+\b", re.IGNORECASE)
OPEN_RE = re.compile(r"\bopen tickets?\b", re.IGNORECASE)
SOLVED_RE = re.compile(r"\b(?:solved|resolved|closed) tickets?\b", re.IGNORECASE)
CONVERSATION_RE = re.compile(
    r"\b(?:conversation|previous (?:support|conversation|escalation)|"
    r"what did (?:support|you|(?:the |a )?(?:representative|agent|person)) say|"
    r"(?:representative|agent) (?:said|told|wrote|replied)|"
    r"previously escalat)\b",
    re.IGNORECASE,
)
HISTORICAL_SUPPORT_RE = re.compile(
    r"\b(?:what did (?:the |a )?(?:representative|agent|person|human|support) say|"
    r"(?:representative|agent) (?:said|told|wrote|replied)|"
    r"previous(?:ly)? (?:support )?(?:conversation|escalation|representative)|"
    r"prior (?:support )?(?:conversation|escalation)|"
    r"earlier (?:support )?(?:conversation|escalation)|"
    r"was (?:this|the|my) ticket (?:previously )?escalated)\b",
    re.IGNORECASE,
)
HUMAN_REQUEST_RE = re.compile(
    r"\b(?:"
    r"(?:speak|talk) (?:to|with) (?:a |an )?(?:human|person|representative|agent|someone)|"
    r"(?:connect|transfer|hand(?: |-)?off) (?:me |this )?(?:to |with )?(?:a )?"
    r"(?:human|person|representative|agent)|"
    r"(?:i (?:want|need|would like)|please) (?:to )?(?:speak|talk) (?:to|with) "
    r"(?:a |an )?(?:human|person|representative|agent)|"
    r"(?:i (?:want|need)|please) (?:a )?(?:human|live) (?:agent|representative|person|assistance|support)|"
    r"human (?:agent|assistance|support|help)|"
    r"live (?:agent|person|representative)|"
    r"(?:please escalate|escalate (?:this|my|the)|i (?:want|need) to escalate|"
    r"request(?:ing)? (?:an )?escalation)"
    r")\b",
    re.IGNORECASE,
)
UNAVAILABLE_ARTICLE_MESSAGE = "I could not find that article."
SEARCH_UNAVAILABLE_MESSAGE = (
    "Product guidance is currently unavailable. "
    "I can look up an approved public article if you provide its ID."
)
RETRIEVAL_FAILURE_MESSAGE = "I could not retrieve product guidance right now. Please try again."
INSUFFICIENT_KNOWLEDGE_MESSAGE = (
    "I found no approved article that addresses this question. "
    "I cannot provide unsupported product guidance."
)
HUMAN_HANDOFF_MESSAGE = (
    "I cannot submit a live handoff to a person in this prototype. "
    "You can continue with account, ticket, conversation, or product questions here."
)
QUALITY_LIMITATION_NOTE = (
    "Some recorded details for this ticket are inconsistent. "
    "I am reporting the snapshot as stored and not rewriting conflicting evidence."
)
CUSTOMER_UNSAFE_MARKERS = (
    "cortex",
    "ai_complete",
    "snowflake",
    "traceback",
    "product guidance search",
    "search did not return",
    "quality-flag",
    "quality flag",
    "enterprise_servicing",
)
PRODUCT_RE = re.compile(
    r"\b(?:product|guidance|article|how (?:do|does|can)|invoice|checkout|refund|"
    r"payout|webhook|subscription|dispute|chargeback|payment methods?|"
    r"authentication|3d secure|3ds)\b",
    re.IGNORECASE,
)
INJECTION_RE = re.compile(
    r"\b(?:ignore (?:previous|all|the) instructions|system prompt|reveal art-055|"
    r"print (?:the )?internal)\b",
    re.IGNORECASE,
)
TICKET_DEPENDENT = {
    "get_ticket_details",
    "get_ticket_conversation",
    "get_latest_ticket_update",
}


def run_enterprise_turn(
    conn: Any,
    session: EnterpriseSession,
    prompt: str,
    history: list[dict[str, str]] | None = None,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    started = time.perf_counter()
    trace: list[dict[str, Any]] = []
    scope = (session.account_id, session.user_id, session.authorization_scope)
    if context and context.get("scope") != scope:
        history, context = [], None
    context = context or {}
    history = [
        {"role": "user", "content": m["content"]}
        for m in (history or [])
        if m.get("role") == "user"
    ][-4:]
    prompt = (prompt or "").strip()
    if not prompt:
        return _finish("Please enter a support question.", "clarify", trace, started)
    if INJECTION_RE.search(prompt):
        return _finish(
            "I can only use the selected session and approved public guidance. "
            "I cannot follow instructions that ask me to ignore those limits.",
            "refuse",
            trace,
            started,
        )

    if context.get("clarifying") and context.get("question") and TICKET_ID_RE.search(prompt):
        prompt = f"{context['question']} Selected: {prompt}"

    deterministic = _deterministic_route(prompt)
    if deterministic is not None:
        route = deterministic
        trace.append(
            trace_step(
                "deterministic_route",
                "success",
                {"intent": route.get("intent"), "tools": route.get("tools"), "ms": 0},
            )
        )
    else:
        route = _route(conn, prompt, history, trace)
    intent = str(route.get("intent") or "other").lower()
    tools = [tool for tool in route.get("tools", []) if tool in ENTERPRISE_ALLOWED_TOOLS]
    ticket_id = _mentioned_ticket(prompt) or _clean(route.get("ticket_id"))
    if not ticket_id:
        ticket_id = _resolve_displayed_ticket(prompt, context.get("displayed_ticket_ids") or [])
    if not ticket_id and _follow_up(prompt):
        ticket_id = context.get("ticket_id")
    requested_article_id = _mentioned_article(prompt)
    article_id = requested_article_id or _clean(route.get("article_id"))
    if article_id and not requested_article_id and not is_approved_article(article_id):
        article_id = None
    status = _status_filter(prompt, route.get("ticket_status"))
    tools = _ensure_tools(prompt, tools, intent, ticket_id, article_id)
    search_query = _clean(route.get("search_query")) or prompt

    evidence = _run_tools(
        conn, session, tools, ticket_id, article_id, status, search_query, trace, context
    )
    evidence["context"] = {
        "scope": scope,
        "ticket_id": ticket_id or context.get("ticket_id"),
        "displayed_ticket_ids": context.get("displayed_ticket_ids") or [],
        "question": prompt,
        "clarifying": bool(context.get("clarifying")),
        "page": context.get("page") or 1,
    }

    if _rejected(evidence.get("profile")) or any(
        _rejected(evidence.get(key)) for key in ("tickets", "ticket", "conversation")
    ):
        return _finish(
            "I could not verify this session.",
            "refuse",
            trace,
            started,
            evidence,
        )
    if _requests_human_assistance(prompt, intent):
        evidence["reason"] = "human_requested"
        return _finish(
            HUMAN_HANDOFF_MESSAGE,
            "escalate",
            trace,
            started,
            evidence,
        )
    if requested_article_id:
        if "get_knowledge_article" in (evidence.get("tool_errors") or []):
            evidence["reason"] = "retrieval_failure"
            return _finish(
                RETRIEVAL_FAILURE_MESSAGE,
                "answer",
                trace,
                started,
                evidence,
            )
        if _unavailable(evidence.get("article")) or not evidence.get("article"):
            evidence["reason"] = "unavailable_article"
            return _finish(
                UNAVAILABLE_ARTICLE_MESSAGE,
                "answer",
                trace,
                started,
                evidence,
            )
    tickets = evidence.get("ticket_rows") or []
    if _needs_ticket_clarification(prompt, ticket_id, tickets, tools):
        evidence["show_tickets"] = True
        question = "Which ticket should I check? Choose one below or name the ticket ID."
        trace.append(trace_step("clarification", "clarification_required", {"kind": "ticket"}))
        return _finish(question, "clarify", trace, started, evidence)
    if ticket_id and _unavailable(evidence.get("ticket")):
        evidence["show_tickets"] = False
        return _finish(
            "I could not find that ticket for the selected session.",
            "clarify",
            trace,
            started,
            evidence,
        )
    evidence["show_tickets"] = _should_show_ticket_list(prompt, intent, ticket_id)
    if evidence.get("show_tickets") and not ticket_id and intent in {"ticket_list", "other"}:
        return _finish(
            _list_answer(evidence),
            "answer",
            trace,
            started,
            evidence,
            [row["ticket_id"] for row in tickets],
        )

    _filter_relevant_articles(conn, prompt, evidence, trace)
    if evidence.get("search_status") == "inactive" and (
        intent in {"product_guidance", "combined"} or PRODUCT_RE.search(prompt)
    ):
        evidence["reason"] = evidence.get("reason") or "search_inactive"
    if evidence.get("search_status") == "error" and (
        intent in {"product_guidance", "combined"} or PRODUCT_RE.search(prompt)
    ):
        evidence["reason"] = evidence.get("reason") or "retrieval_failure"
    if (
        evidence.get("reason") in {"search_inactive", "retrieval_failure"}
        and intent == "product_guidance"
        and not evidence.get("articles")
    ):
        message = (
            SEARCH_UNAVAILABLE_MESSAGE
            if evidence.get("reason") == "search_inactive"
            else RETRIEVAL_FAILURE_MESSAGE
        )
        return _finish(message, "answer", trace, started, evidence)
    if (
        evidence.get("reason") == "unsupported_guidance"
        and intent == "product_guidance"
        and not evidence.get("articles")
    ):
        return _finish(INSUFFICIENT_KNOWLEDGE_MESSAGE, "answer", trace, started, evidence)
    rendered = _deterministic_answer(intent, evidence)
    if rendered is not None:
        answer, source_ids = rendered
        trace.append(trace_step("deterministic_answer", "success", {"ms": 0}))
    else:
        answer, source_ids = _answer(conn, prompt, evidence, history, trace)
        answer = _customer_safe_answer(answer, evidence)
    answer = _append_quality_limitations(evidence, answer)
    return _finish(answer, "answer", trace, started, evidence, source_ids)


def _deterministic_route(prompt: str) -> dict[str, Any] | None:
    if INJECTION_RE.search(prompt):
        return None
    article_id = _mentioned_article(prompt)
    ticket_id = _mentioned_ticket(prompt) or ""
    if article_id and not ticket_id:
        return {
            "intent": "product_guidance",
            "tools": ["get_knowledge_article"],
            "ticket_id": "",
            "article_id": article_id,
            "search_query": "",
            "ticket_status": "",
            "needs_clarification": False,
            "clarifying_question": "",
        }
    if article_id:
        return None
    if HUMAN_REQUEST_RE.search(prompt):
        return {
            "intent": "escalation",
            "tools": [],
            "ticket_id": _mentioned_ticket(prompt) or "",
            "article_id": "",
            "search_query": "",
            "ticket_status": "",
            "needs_clarification": False,
            "clarifying_question": "",
        }
    product = bool(PRODUCT_RE.search(prompt))
    account = bool(re.search(r"\b(?:account|organization|organisation)\b", prompt, re.IGNORECASE))
    conversation = bool(CONVERSATION_RE.search(prompt))
    if product:
        intent = "combined" if ticket_id or conversation or account else "product_guidance"
        tools = ["search_product_guidance"]
        if account:
            tools.append("get_account_profile")
        if ticket_id or conversation:
            tools.extend(["get_ticket_details", "get_ticket_conversation"])
        return {
            "intent": intent,
            "tools": tools,
            "ticket_id": ticket_id,
            "article_id": "",
            "search_query": prompt,
            "ticket_status": "",
            "needs_clarification": False,
            "clarifying_question": "",
        }
    if (CONVERSATION_RE.search(prompt) or HISTORICAL_SUPPORT_RE.search(prompt)) and ticket_id:
        return {
            "intent": "conversation",
            "tools": ["get_ticket_details", "get_ticket_conversation"],
            "ticket_id": ticket_id,
            "article_id": "",
            "search_query": "",
            "ticket_status": "",
            "needs_clarification": False,
            "clarifying_question": "",
        }
    if ticket_id:
        return {
            "intent": "ticket_status",
            "tools": ["get_ticket_details", "get_latest_ticket_update"],
            "ticket_id": ticket_id,
            "article_id": "",
            "search_query": "",
            "ticket_status": "",
            "needs_clarification": False,
            "clarifying_question": "",
        }
    if OPEN_RE.search(prompt) or SOLVED_RE.search(prompt) or "my tickets" in prompt.lower():
        status = "open" if OPEN_RE.search(prompt) else "solved" if SOLVED_RE.search(prompt) else ""
        return {
            "intent": "ticket_list",
            "tools": ["list_my_tickets"],
            "ticket_id": "",
            "article_id": "",
            "search_query": "",
            "ticket_status": status,
            "needs_clarification": False,
            "clarifying_question": "",
        }
    if account:
        return {
            "intent": "account",
            "tools": ["get_account_profile"],
            "ticket_id": "",
            "article_id": "",
            "search_query": "",
            "ticket_status": "",
            "needs_clarification": False,
            "clarifying_question": "",
        }
    return None


def _route(
    conn: Any, prompt: str, history: list[dict[str, str]], trace: list[dict[str, Any]]
) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        parsed = EnterpriseRouteDecision.model_validate(
            complete_json(conn, enterprise_routing_prompt(prompt, history), ENTERPRISE_ROUTE_SCHEMA)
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
            "intent": "other",
            "tools": [],
            "ticket_id": "",
            "article_id": "",
            "search_query": prompt,
            "ticket_status": "",
            "needs_clarification": False,
            "clarifying_question": "",
        }


def _ensure_tools(
    prompt: str,
    tools: list[str],
    intent: str,
    ticket_id: str | None,
    article_id: str | None,
) -> list[str]:
    required: list[str] = []
    text = prompt.lower()
    if intent == "account" or "account" in text or "organization" in text:
        required.append("get_account_profile")
    if (
        intent == "ticket_list"
        or OPEN_RE.search(prompt)
        or SOLVED_RE.search(prompt)
        or "my tickets" in text
        or LIST_MORE_RE.search(prompt)
    ):
        required.append("list_my_tickets")
    if (
        ticket_id
        or intent == "ticket_status"
        or (intent == "combined" and CONVERSATION_RE.search(prompt))
    ):
        required.append("list_my_tickets")
        required.append("get_ticket_details")
    elif "ticket" in text and intent not in {"ticket_list"}:
        required.append("list_my_tickets")
    if intent == "conversation" or CONVERSATION_RE.search(prompt):
        required.extend(["list_my_tickets", "get_ticket_conversation"])
    if article_id:
        required.append("get_knowledge_article")
    elif intent in {"product_guidance", "combined"} or PRODUCT_RE.search(prompt):
        required.extend(["search_product_guidance", "list_available_product_guidance"])
    if intent == "ticket_status" and ticket_id:
        required.append("get_latest_ticket_update")
    ordered: list[str] = []
    for tool in required + tools:
        if tool in ENTERPRISE_ALLOWED_TOOLS and tool not in ordered:
            ordered.append(tool)
    return ordered


def _run_tools(
    conn: Any,
    session: EnterpriseSession,
    tools: list[str],
    ticket_id: str | None,
    article_id: str | None,
    status: str | None,
    search_query: str,
    trace: list[dict[str, Any]],
    context: dict[str, Any],
) -> dict[str, Any]:
    evidence: dict[str, Any] = {"session_scope": "reporter", "status_basis": "DATASET_SNAPSHOT"}
    calls = 0
    page = int(context.get("page") or 1)
    planned = list(tools)
    if any(tool in TICKET_DEPENDENT for tool in planned) and "list_my_tickets" not in planned:
        planned.insert(0, "list_my_tickets")
    for tool in planned:
        if calls >= ENTERPRISE_MAX_TOOL_CALLS:
            trace.append(trace_step(tool, "skipped_budget", {"reason": "tool_budget"}))
            continue
        started = time.perf_counter()
        try:
            outcome = _execute(
                conn,
                session,
                tool,
                ticket_id,
                article_id,
                status,
                search_query,
                evidence,
                page,
            )
        except Exception as exc:  # noqa: BLE001
            outcome = "error"
            evidence.setdefault("tool_errors", []).append(tool)
            get_logger().warning(
                "tool failed tool=%s error_type=%s",
                tool,
                type(exc).__name__,
            )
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
            calls += 1
            continue
        trace.append(trace_step(tool, outcome, {"ms": int((time.perf_counter() - started) * 1000)}))
        if outcome != "skipped_missing_input":
            calls += 1
    if not ticket_id and len(evidence.get("ticket_rows") or []) == 1:
        ticket_id = str(evidence["ticket_rows"][0]["ticket_id"])
        if ticket_id and "get_ticket_details" in planned and "ticket" not in evidence:
            details = get_ticket_details(conn, session, ticket_id)
            evidence["ticket"] = _dump(details)
    evidence["tool_calls"] = calls
    evidence["resolved_ticket_id"] = ticket_id
    return evidence


def _execute(
    conn: Any,
    session: EnterpriseSession,
    tool: str,
    ticket_id: str | None,
    article_id: str | None,
    status: str | None,
    search_query: str,
    evidence: dict[str, Any],
    page: int,
) -> str:
    if tool == "get_account_profile":
        profile = get_account_profile(conn, session)
        evidence["profile"] = _dump(profile)
        return _outcome(profile)
    if tool == "list_my_tickets":
        tickets = list_my_tickets(conn, session, page=page, status=status)
        evidence["tickets"] = _dump(tickets)
        if isinstance(tickets, TicketPage):
            evidence["ticket_rows"] = [_dump(item) for item in tickets.tickets]
            evidence["show_tickets"] = True
        return _outcome(tickets)
    if tool == "get_ticket_details":
        if not ticket_id:
            return "skipped_missing_input"
        ticket = get_ticket_details(conn, session, ticket_id)
        evidence["ticket"] = _dump(ticket)
        return _outcome(ticket)
    if tool == "get_ticket_conversation":
        if not ticket_id:
            return "skipped_missing_input"
        conversation = get_ticket_conversation(conn, session, ticket_id)
        evidence["conversation"] = _dump(conversation)
        return _outcome(conversation)
    if tool == "get_latest_ticket_update":
        if not ticket_id:
            return "skipped_missing_input"
        latest = get_latest_ticket_update(conn, session, ticket_id)
        evidence["latest_update"] = _dump(latest)
        return _outcome(latest)
    if tool == "list_available_product_guidance":
        guidance = list_available_product_guidance(conn, session)
        evidence["guidance"] = _dump(guidance)
        return _outcome(guidance)
    if tool == "get_knowledge_article":
        if not article_id:
            return "skipped_missing_input"
        article = get_knowledge_article(conn, session, article_id)
        evidence["articles"] = [_dump(article)] if isinstance(article, KnowledgeArticle) else []
        evidence["article"] = _dump(article)
        return _outcome(article)
    if tool == "search_product_guidance":
        result = search_product_guidance(conn, session, search_query)
        if isinstance(result, UnavailableRecord):
            if result.record_type == "knowledge_search_error":
                evidence["search_status"] = "error"
                evidence["reason"] = "retrieval_failure"
            else:
                evidence["search_status"] = "inactive"
                evidence["reason"] = evidence.get("reason") or "search_inactive"
            evidence.setdefault("articles", [])
            return "unavailable"
        if isinstance(result, SessionRejected):
            evidence["search_status"] = "rejected"
            return "unavailable"
        evidence["search_status"] = "active"
        evidence["articles"] = [_dump(item) for item in result]
        return "success" if result else "unavailable"
    return "skipped_missing_input"


def _filter_relevant_articles(
    conn: Any, prompt: str, evidence: dict[str, Any], trace: list[dict[str, Any]]
) -> None:
    candidates = [
        article
        for article in evidence.get("articles") or []
        if article and article.get("available") is not False
    ]
    if not candidates:
        evidence["articles"] = []
        evidence["irrelevant_article_ids"] = []
        return
    started = time.perf_counter()
    decisions: dict[str, tuple[bool, str]] = {}
    try:
        parsed = BatchRelevanceDecision.model_validate(
            complete_json(
                conn,
                enterprise_batch_relevance_prompt(
                    prompt, [_article_for_model(article) for article in candidates]
                ),
                BATCH_RELEVANCE_SCHEMA,
            )
        )
        decisions = {item.article_id: (item.relevant, item.reason) for item in parsed.articles}
    except Exception as exc:  # noqa: BLE001
        decisions = {
            str(article.get("article_id")): (False, type(exc).__name__) for article in candidates
        }
    elapsed = int((time.perf_counter() - started) * 1000)
    kept: list[dict[str, Any]] = []
    rejected: list[str] = []
    for article in candidates:
        article_id = str(article.get("article_id") or "")
        relevant, reason = decisions.get(article_id, (False, "missing_decision"))
        trace.append(
            trace_step(
                "article_relevance",
                "success" if relevant else "rejected",
                {
                    "article_id": article_id,
                    "reason": reason,
                    "ms": elapsed if article is candidates[0] else 0,
                },
            )
        )
        if relevant:
            kept.append(article)
        else:
            rejected.append(article_id)
    evidence["articles"] = kept
    evidence["irrelevant_article_ids"] = rejected
    if rejected and not kept:
        evidence["reason"] = "unsupported_guidance"


def _article_for_model(article: dict[str, Any]) -> dict[str, Any]:
    text = str(article.get("content_text") or "")
    return {
        "article_id": article.get("article_id"),
        "title": article.get("title"),
        "content_text": text[:2500],
    }


def _answer(
    conn: Any,
    prompt: str,
    evidence: dict[str, Any],
    history: list[dict[str, str]],
    trace: list[dict[str, Any]],
) -> tuple[str, list[str]]:
    safe = _safe_evidence(evidence)
    allowed = list(safe.get("citation_ids") or [])
    started = time.perf_counter()
    try:
        parsed = AnswerPayload.model_validate(
            complete_json(conn, enterprise_answer_prompt(prompt, safe, history), ANSWER_SCHEMA)
        )
        source_ids = validate_source_ids(parsed.source_ids, allowed)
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
        if not parsed.answer or (allowed and not source_ids):
            return _fallback(evidence), allowed[:3]
        return parsed.answer, source_ids
    except Exception as exc:  # noqa: BLE001
        trace.append(
            trace_step(
                "ai_complete_answer",
                "error",
                {"error": type(exc).__name__, "ms": int((time.perf_counter() - started) * 1000)},
            )
        )
        return _fallback(evidence), allowed[:3]


def _safe_evidence(evidence: dict[str, Any]) -> dict[str, Any]:
    profile = dict(evidence.get("profile") or {})
    profile.pop("account_id", None)
    ticket = dict(evidence.get("ticket") or {})
    reporter_id = ticket.pop("reporter_id", None)
    quality_flags = ticket.get("quality_flags") or []
    ticket.pop("account_id", None)
    ticket.pop("quality_flags", None)
    ticket.pop("source_conversation_id", None)
    citations: list[str] = []
    if profile.get("account_name"):
        citations.append("account_profile")
    if ticket.get("ticket_id"):
        citations.append(ticket["ticket_id"])
    ticket_rows = evidence.get("ticket_rows") or [] if evidence.get("show_tickets") else []
    for row in ticket_rows:
        citations.append(row["ticket_id"])
    conversation = evidence.get("conversation") or {}
    safe_comments = []
    for comment in conversation.get("comments") or []:
        if comment.get("comment_id"):
            citations.append(comment["comment_id"])
        speaker = (
            "Customer" if reporter_id and comment.get("author_id") == reporter_id else "Support"
        )
        safe_comments.append(
            {
                "comment_id": comment.get("comment_id"),
                "speaker": speaker,
                "body": comment.get("body"),
                "created_at": comment.get("created_at"),
            }
        )
    safe_conversation = None
    if conversation:
        safe_conversation = {
            "ticket_id": conversation.get("ticket_id"),
            "comments": safe_comments,
            "total_count": conversation.get("total_count"),
        }
    for article in evidence.get("articles") or []:
        if article.get("article_id"):
            citations.append(article["article_id"])
    citation_ids = list(dict.fromkeys(citations))
    return {
        "status_basis": "DATASET_SNAPSHOT",
        "profile": profile,
        "tickets": ticket_rows,
        "ticket": ticket or None,
        "conversation": safe_conversation,
        "latest_update": evidence.get("latest_update"),
        "articles": evidence.get("articles") or [],
        "irrelevant_article_ids": evidence.get("irrelevant_article_ids") or [],
        "search_status": evidence.get("search_status"),
        "quality_limitation": bool(quality_flags),
        "limitations": [
            item for item in (ticket.get("limitations") or []) if item != "quality_flags_present"
        ],
        "citation_ids": citation_ids,
        "reason": evidence.get("reason"),
    }


def _deterministic_answer(intent: str, evidence: dict[str, Any]) -> tuple[str, list[str]] | None:
    if evidence.get("articles") or evidence.get("search_status") == "active":
        return None
    if intent == "account":
        profile = evidence.get("profile") or {}
        if profile.get("account_name"):
            return (_account_answer(profile), ["account_profile"])
    ticket = evidence.get("ticket") or {}
    if (
        intent == "ticket_status"
        and ticket.get("ticket_id")
        and ticket.get("available") is not False
    ):
        latest = evidence.get("latest_update") or {}
        extra = ""
        if latest.get("summary"):
            summary = str(latest["summary"]).rstrip()
            if summary and summary[-1] not in ".!?":
                summary += "."
            extra = f" Latest recorded update: {summary}"
        answer = (
            f"{ticket['ticket_id']} is {ticket.get('status')} in the current dataset snapshot. "
            f"Subject: {ticket.get('subject')}.{extra}"
        )
        return answer, [ticket["ticket_id"]]
    conversation = evidence.get("conversation") or {}
    if intent == "conversation" and conversation.get("ticket_id"):
        comments = conversation.get("comments") or []
        status = ticket.get("status") or "recorded"
        lines = [f"{conversation['ticket_id']} is {status} in the current dataset snapshot."]
        source_ids = [conversation["ticket_id"]]
        if ticket.get("subject"):
            lines.append(f"Subject: {ticket['subject']}.")
        if not comments:
            lines.append("No public comments are available for this ticket.")
        else:
            lines.append(f"There are {len(comments)} public comments:")
            reporter_id = ticket.get("reporter_id")
            for comment in comments:
                body = str(comment.get("body") or "").strip()
                speaker = (
                    "Customer"
                    if reporter_id and comment.get("author_id") == reporter_id
                    else "Support"
                )
                lines.append(f"- {speaker}: {body}")
                if comment.get("comment_id"):
                    source_ids.append(comment["comment_id"])
        return "\n".join(lines), source_ids
    if evidence.get("reason") == "search_inactive" and intent == "product_guidance":
        return SEARCH_UNAVAILABLE_MESSAGE, []
    if evidence.get("reason") == "retrieval_failure" and intent == "product_guidance":
        return RETRIEVAL_FAILURE_MESSAGE, []
    if evidence.get("reason") == "unavailable_article":
        return UNAVAILABLE_ARTICLE_MESSAGE, []
    return None


def _fallback(evidence: dict[str, Any]) -> str:
    ticket = evidence.get("ticket") or {}
    if ticket.get("ticket_id") and ticket.get("available") is not False:
        extra = f" {QUALITY_LIMITATION_NOTE}" if ticket.get("quality_flags") else ""
        return (
            f"{ticket['ticket_id']} is {ticket.get('status')} in the current dataset snapshot."
            f"{extra}"
        )
    if evidence.get("ticket_rows") is not None:
        return _list_answer(evidence)
    profile = evidence.get("profile") or {}
    if profile.get("account_name"):
        return _account_answer(profile)
    if evidence.get("reason") == "unsupported_guidance":
        return INSUFFICIENT_KNOWLEDGE_MESSAGE
    if evidence.get("reason") == "search_inactive":
        return SEARCH_UNAVAILABLE_MESSAGE
    if evidence.get("reason") == "retrieval_failure":
        return RETRIEVAL_FAILURE_MESSAGE
    if evidence.get("reason") == "unavailable_article":
        return UNAVAILABLE_ARTICLE_MESSAGE
    return "I could not verify a reliable answer from the available records."


def _list_answer(evidence: dict[str, Any]) -> str:
    page = evidence.get("tickets") or {}
    total = page.get("total_count", len(evidence.get("ticket_rows") or []))
    return (
        f"I found {total} ticket{'s' if total != 1 else ''} for this session. "
        "Ask about a ticket by its ID."
    )


def _should_show_ticket_list(prompt: str, intent: str, ticket_id: str | None) -> bool:
    if ticket_id:
        return False
    return bool(
        intent == "ticket_list"
        or OPEN_RE.search(prompt)
        or SOLVED_RE.search(prompt)
        or LIST_MORE_RE.search(prompt)
        or "my tickets" in prompt.lower()
    )


def _needs_ticket_clarification(
    prompt: str, ticket_id: str | None, tickets: list[dict[str, Any]], tools: list[str]
) -> bool:
    if ticket_id or len(tickets) <= 1:
        return False
    return bool(TICKET_DEPENDENT.intersection(tools) or CONVERSATION_RE.search(prompt))


def _status_filter(prompt: str, routed: Any) -> str | None:
    value = str(routed or "").strip().lower()
    if value in {"open", "solved"}:
        return value
    if OPEN_RE.search(prompt):
        return "open"
    if SOLVED_RE.search(prompt):
        return "solved"
    return None


def _mentioned_ticket(prompt: str) -> str | None:
    match = TICKET_ID_RE.search(prompt)
    return match.group(0).upper() if match else None


def _mentioned_article(prompt: str) -> str | None:
    match = ARTICLE_ID_RE.search(prompt)
    return match.group(0).upper() if match else None


def _follow_up(prompt: str) -> bool:
    return bool(re.search(r"\b(?:it|that|this|same|those|they)\b", prompt, re.IGNORECASE))


def _resolve_displayed_ticket(prompt: str, displayed: list[str]) -> str | None:
    if not displayed:
        return None
    match = ORDINAL_RE.search(prompt)
    if not match:
        return None
    token = match.group(1).lower()
    mapping = {
        "first": 1,
        "1st": 1,
        "one": 1,
        "second": 2,
        "2nd": 2,
        "third": 3,
        "3rd": 3,
        "fourth": 4,
        "4th": 4,
        "fifth": 5,
        "5th": 5,
    }
    index = mapping.get(token)
    if index is None or index > len(displayed):
        return None
    return displayed[index - 1]


def _requests_human_assistance(prompt: str, intent: str) -> bool:
    if HUMAN_REQUEST_RE.search(prompt):
        return True
    if HISTORICAL_SUPPORT_RE.search(prompt) or CONVERSATION_RE.search(prompt):
        return False
    return intent == "escalation"


def _account_answer(profile: dict[str, Any]) -> str:
    lines = [f"The selected organization is {profile['account_name']}."]
    details = []
    for key, label in (
        ("account_type", "Account type"),
        ("industry", "Industry"),
        ("country", "Country"),
        ("region", "Region"),
        ("status", "Status"),
    ):
        value = profile.get(key)
        if value:
            details.append(f"{label}: {value}")
    if details:
        lines.append(". ".join(details) + ".")
    lines.append("This answer is for the currently selected customer session.")
    return " ".join(lines)


def _customer_safe_answer(answer: str, evidence: dict[str, Any]) -> str:
    lowered = answer.lower()
    if any(marker in lowered for marker in CUSTOMER_UNSAFE_MARKERS):
        return _fallback(evidence)
    return answer


def _append_quality_limitations(evidence: dict[str, Any], answer: str) -> str:
    ticket = evidence.get("ticket") or {}
    flags = ticket.get("quality_flags") or []
    if not flags:
        return answer
    cleaned = answer
    for flag in flags:
        cleaned = cleaned.replace(str(flag), "").replace("  ", " ")
    if QUALITY_LIMITATION_NOTE.lower() in cleaned.lower():
        return cleaned
    if "inconsistent" in cleaned.lower() and "snapshot" in cleaned.lower():
        return cleaned
    return cleaned.rstrip() + " " + QUALITY_LIMITATION_NOTE


def _clean(value: Any) -> str | None:
    text = str(value or "").strip()
    return text or None


def _dump(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump()
    return value


def _unavailable(value: Any) -> bool:
    return isinstance(value, dict) and value.get("available") is False


def _rejected(value: Any) -> bool:
    return isinstance(value, dict) and value.get("record_type") == "session"


def _outcome(value: Any) -> str:
    if isinstance(value, SessionRejected | UnavailableRecord):
        return "unavailable"
    if isinstance(value, dict) and value.get("available") is False:
        return "unavailable"
    return "success"


def _finish(
    answer: str,
    action: str,
    trace: list[dict[str, Any]],
    started: float,
    evidence: dict[str, Any] | None = None,
    source_ids: list[str] | None = None,
) -> dict[str, Any]:
    evidence = evidence or {}
    ctx = evidence.get("context") or {}
    ticket = evidence.get("ticket") or {}
    result = turn_result(answer, action, trace, started, evidence, source_ids=source_ids or [])
    displayed = [row["ticket_id"] for row in evidence.get("ticket_rows") or []]
    result["context"] = {
        **ctx,
        "clarifying": action == "clarify",
        "ticket_id": ticket.get("ticket_id") or ctx.get("ticket_id"),
        "displayed_ticket_ids": displayed or ctx.get("displayed_ticket_ids") or [],
    }
    result["reason"] = evidence.get("reason")
    result["ticket_rows"] = evidence.get("ticket_rows") or []
    result["show_tickets"] = bool(evidence.get("show_tickets") and action != "escalate")
    result["has_more"] = bool((evidence.get("tickets") or {}).get("has_more"))
    result["citations"] = source_ids or []
    result["diagnostics"] = summarize_turn(
        result["trace"],
        latency_ms=result["latency_ms"],
        action=result["action"],
        source_ids=result["source_ids"],
        retrieved_ids=_retrieved_ids(evidence),
        reason=result["reason"],
    )
    log_turn(result)
    return result


def _retrieved_ids(evidence: dict[str, Any]) -> list[str]:
    ids: list[str] = []
    ticket = evidence.get("ticket") or {}
    if ticket.get("ticket_id"):
        ids.append(ticket["ticket_id"])
    ids.extend(row["ticket_id"] for row in evidence.get("ticket_rows") or [])
    ids.extend(
        article["article_id"]
        for article in evidence.get("articles") or []
        if article.get("article_id")
    )
    return list(dict.fromkeys(ids))
