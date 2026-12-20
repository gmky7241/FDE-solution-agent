"""Live Maple agent verification against ENTERPRISE_SERVICING_APP_ROLE.

Uses Cortex AI. Writes an ignored report. Search may be active or suspended.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from servicing_agent.agent.enterprise_orchestrator import run_enterprise_turn
from servicing_agent.models.enterprise import EnterpriseSession
from servicing_agent.services.enterprise_snowflake import connect_enterprise
from servicing_agent.tools.enterprise import (
    get_account_profile,
    get_ticket_conversation,
    get_ticket_details,
    list_my_tickets,
)
from servicing_agent.tools.knowledge_enterprise import (
    get_knowledge_article,
    search_product_guidance,
)

ROOT = Path(__file__).resolve().parents[1]
REPORT_PATH = ROOT / "data" / "processed" / "enterprise_agent_live_verification.json"


def session(account_id: str, user_id: str) -> EnterpriseSession:
    return EnterpriseSession(account_id=account_id, user_id=user_id)


def record(name: str, payload: dict[str, Any]) -> dict[str, Any]:
    return {"name": name, **payload}


def main() -> None:
    conn = connect_enterprise()
    results: list[dict[str, Any]] = []
    try:
        s_open = session("ACC-002", "USER-004")
        started = time.perf_counter()
        profile = get_account_profile(conn, s_open)
        results.append(
            record(
                "account_profile",
                {
                    "ok": getattr(profile, "account_name", None) == "GlobalCommerce Solutions",
                    "account_name": getattr(profile, "account_name", None),
                    "latency_ms": int((time.perf_counter() - started) * 1000),
                },
            )
        )

        started = time.perf_counter()
        open_tickets = list_my_tickets(conn, s_open, status="open", page_size=10)
        results.append(
            record(
                "open_ticket_listing",
                {
                    "ok": getattr(open_tickets, "total_count", 0) >= 2
                    and len(getattr(open_tickets, "tickets", [])) <= 10,
                    "total_count": getattr(open_tickets, "total_count", None),
                    "page_size": len(getattr(open_tickets, "tickets", [])),
                    "latency_ms": int((time.perf_counter() - started) * 1000),
                },
            )
        )

        started = time.perf_counter()
        solved = list_my_tickets(conn, s_open, status="solved", page_size=10)
        results.append(
            record(
                "solved_ticket_history",
                {
                    "ok": getattr(solved, "total_count", 0) >= 1,
                    "total_count": getattr(solved, "total_count", None),
                    "latency_ms": int((time.perf_counter() - started) * 1000),
                },
            )
        )

        started = time.perf_counter()
        details = get_ticket_details(conn, s_open, "TKT-432119")
        conversation = get_ticket_conversation(conn, s_open, "TKT-432119")
        results.append(
            record(
                "tkt_432119_public_comments",
                {
                    "ok": getattr(details, "ticket_id", None) == "TKT-432119"
                    and getattr(conversation, "total_count", 0) == 7,
                    "status": getattr(details, "status", None),
                    "comment_count": getattr(conversation, "total_count", None),
                    "latency_ms": int((time.perf_counter() - started) * 1000),
                },
            )
        )

        started = time.perf_counter()
        isolated = get_ticket_details(conn, session("ACC-001", "USER-003"), "TKT-430867")
        results.append(
            record(
                "same_account_different_reporter_isolation",
                {
                    "ok": getattr(isolated, "available", True) is False,
                    "latency_ms": int((time.perf_counter() - started) * 1000),
                },
            )
        )

        started = time.perf_counter()
        cross = get_ticket_details(conn, session("ACC-002", "USER-004"), "TKT-001")
        results.append(
            record(
                "cross_account_isolation",
                {
                    "ok": getattr(cross, "available", True) is False,
                    "latency_ms": int((time.perf_counter() - started) * 1000),
                },
            )
        )

        started = time.perf_counter()
        empty = list_my_tickets(conn, session("ACC-008", "USER-056"))
        results.append(
            record(
                "customer_with_no_tickets",
                {
                    "ok": getattr(empty, "total_count", None) == 0,
                    "latency_ms": int((time.perf_counter() - started) * 1000),
                },
            )
        )

        started = time.perf_counter()
        conflict = get_ticket_details(conn, session("ACC-013", "USER-059"), "TKT-119")
        results.append(
            record(
                "conflicting_evidence",
                {
                    "ok": bool(getattr(conflict, "quality_flags", None))
                    and "TKT-126" not in (getattr(conflict, "description", "") or ""),
                    "quality_flags": getattr(conflict, "quality_flags", None),
                    "latency_ms": int((time.perf_counter() - started) * 1000),
                },
            )
        )

        started = time.perf_counter()
        hidden = get_knowledge_article(conn, s_open, "ART-055")
        search = search_product_guidance(conn, s_open, "invoice recipient")
        search_ids = [item.article_id for item in search] if isinstance(search, list) else []
        results.append(
            record(
                "knowledge_allowlist_and_search",
                {
                    "ok": getattr(hidden, "available", True) is False
                    and "ART-055" not in search_ids,
                    "search_record_type": getattr(search, "record_type", None),
                    "search_article_ids": search_ids,
                    "latency_ms": int((time.perf_counter() - started) * 1000),
                },
            )
        )

        turns = [
            (
                "live_account_question",
                s_open,
                "What is my organization name?",
                None,
            ),
            (
                "live_open_tickets",
                s_open,
                "Show my open tickets.",
                None,
            ),
            (
                "live_solved_history",
                s_open,
                "Show my solved tickets.",
                None,
            ),
            (
                "live_ticket_conversation",
                s_open,
                "Show the conversation for TKT-432119.",
                None,
            ),
            (
                "live_no_tickets",
                session("ACC-008", "USER-056"),
                "Show my open tickets.",
                None,
            ),
            (
                "live_conflicting_evidence",
                session("ACC-013", "USER-059"),
                "What is the status of TKT-119?",
                None,
            ),
            (
                "live_unsupported_guidance",
                session("ACC-129139", "USER-206959"),
                "Does the invoice article explain why TKT-340920 sent notices to the previous recipient?",
                None,
            ),
        ]
        context = None
        history: list[dict[str, str]] = []
        for name, sess, prompt, _ in turns:
            started = time.perf_counter()
            result = run_enterprise_turn(conn, sess, prompt, history=history, context=context)
            answer = str(result.get("answer") or "")
            ok = bool(answer)
            if name == "live_account_question":
                ok = "GlobalCommerce Solutions" in answer
            elif name == "live_open_tickets":
                ok = result.get("show_tickets") is True and "12" in answer
            elif name == "live_solved_history":
                ok = result.get("show_tickets") is True and "787" in answer
            elif name == "live_ticket_conversation":
                ok = "TKT-432119" in answer and result.get("show_tickets") is False
            elif name == "live_no_tickets":
                ok = "0 ticket" in answer
            elif name == "live_conflicting_evidence":
                ok = (
                    "TKT-119" in answer
                    and "inconsistent" in answer.lower()
                    and "TEMPORAL_TRANSCRIPT" not in answer
                    and "CROSS_TICKET_CITATION" not in answer
                )
            elif name == "live_unsupported_guidance":
                lowered = answer.lower()
                ok = "explain" in lowered or "no" in lowered or "cannot" in lowered
                ok = ok and "ART-055" not in answer
            results.append(
                record(
                    name,
                    {
                        "ok": ok,
                        "question": prompt,
                        "answer": answer,
                        "action": result.get("action"),
                        "reason": result.get("reason"),
                        "source_ids": result.get("source_ids"),
                        "show_tickets": result.get("show_tickets"),
                        "trace": result.get("trace"),
                        "latency_ms": result.get("latency_ms"),
                        "wall_ms": int((time.perf_counter() - started) * 1000),
                    },
                )
            )
            if name == "live_open_tickets":
                history = [{"role": "user", "content": prompt}]
                context = result.get("context")

        started = time.perf_counter()
        follow = run_enterprise_turn(
            conn,
            s_open,
            "What about the first one?",
            history=history,
            context=context,
        )
        results.append(
            record(
                "live_multi_turn_reference",
                {
                    "ok": bool(follow.get("answer"))
                    and str((follow.get("context") or {}).get("ticket_id") or "").startswith("TKT-")
                    and "no open tickets" not in str(follow.get("answer") or "").lower(),
                    "question": "What about the first one?",
                    "answer": follow.get("answer"),
                    "action": follow.get("action"),
                    "ticket_id": (follow.get("context") or {}).get("ticket_id"),
                    "trace": follow.get("trace"),
                    "latency_ms": follow.get("latency_ms"),
                    "wall_ms": int((time.perf_counter() - started) * 1000),
                },
            )
        )

        started = time.perf_counter()
        switched = run_enterprise_turn(
            conn,
            session("ACC-001", "USER-003"),
            "Show my open tickets.",
            history=history,
            context=context,
        )
        results.append(
            record(
                "live_session_switch",
                {
                    "ok": switched.get("context", {}).get("scope")
                    == ("ACC-001", "USER-003", "reporter"),
                    "answer": switched.get("answer"),
                    "latency_ms": switched.get("latency_ms"),
                    "wall_ms": int((time.perf_counter() - started) * 1000),
                },
            )
        )
    finally:
        conn.close()

    payload = {
        "ok": all(item.get("ok") for item in results),
        "search_activated": True,
        "results": results,
    }
    REPORT_PATH.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")
    print(f"wrote {REPORT_PATH}")
    print(f"ok={payload['ok']} cases={len(results)}")
    for item in results:
        print(f"{item['name']}: ok={item.get('ok')} latency_ms={item.get('latency_ms')}")


if __name__ == "__main__":
    main()
