from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from servicing_agent.agent.retail_orchestrator import run_retail_turn
from servicing_agent.models.retail import OrderSummary, RetailSession, UnavailableRecord
from servicing_agent.services.snowflake import connect
from servicing_agent.tools.retail import get_order_details, list_customer_orders

pytestmark = pytest.mark.skipif(
    os.environ.get("REQUIRE_RETAIL_AGENT") != "1",
    reason="Live retail agent checks need SERVICING_APP_ROLE and Cortex AI",
)

CUSTOMERS = {
    "A": "8d50f5eadf50201ccdcedfb9e2ac8455",
    "B": "7c9413ff10fed052fb495b0ad0cec637",
    "C": "6204c4e582a95b6a350adf6988623bfb",
    "D": "33febb33a42a35f5826a22584b127f9d",
    "E": "75a8009b779f5925f34196f17b19962a",
    "F": "13467e882eb3a701826435ee4424f2bd",
}
ORDERS = {
    "B": "a3ba21f961c9d61f7502766974371616",
    "C": "005d9a5423d47281ac463a968b3936fb",
    "D": "0016dfedd97fc2950e388d2971d718c7",
    "E": "0ce9a24111d850192a933fcaab6fbad3",
    "F": "2d1e2d5bf4dc7227b3bfebb81328c15f",
}
FINDINGS_PATH = Path("data/processed/retail_agent_live_findings.json")
MODEL_TOOLS = {"ai_complete_route", "ai_complete_answer"}


def _session(label: str, as_of: datetime) -> RetailSession:
    return RetailSession(customer_unique_id=CUSTOMERS[label], as_of=as_of)


def _tool_outcomes(result: dict[str, Any]) -> dict[str, str]:
    return {
        step["tool"]: step["outcome"] for step in result["trace"] if step["tool"] not in MODEL_TOOLS
    }


def _model_calls(result: dict[str, Any]) -> list[dict[str, str]]:
    return [
        {"tool": step["tool"], "outcome": step["outcome"]}
        for step in result["trace"]
        if step["tool"] in MODEL_TOOLS
    ]


def _record(
    findings: list[dict[str, Any]], label: str, _prompt: str, result: dict[str, Any]
) -> None:
    findings.append(
        {
            "customer": label,
            "diagnostics": result["diagnostics"],
            "action": result["action"],
            "latency_ms": result["latency_ms"],
            "model_calls": _model_calls(result),
            "tools": [
                {"tool": step["tool"], "outcome": step["outcome"]} for step in result["trace"]
            ],
            "invalid_citations": result["invalid_citations"],
            "receipt_present": result["receipt"] is not None,
        }
    )


def _write_findings(findings: list[dict[str, Any]]) -> None:
    FINDINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    FINDINGS_PATH.write_text(json.dumps(findings, indent=2), encoding="utf-8")


def _assert_isolated(result: dict[str, Any], label: str) -> None:
    for other, customer_id in CUSTOMERS.items():
        if other != label:
            assert customer_id not in result["answer"]
    assert result["receipt"] is None
    assert result["answer"]


def test_live_operational_retail_turns_for_customers_a_to_f():
    conn = connect()
    findings: list[dict[str, Any]] = []
    try:
        cases = [
            (
                "A",
                datetime(2018, 8, 21, 0, 0, 0),
                "What orders have I placed?",
                "list_customer_orders",
                None,
            ),
            (
                "B",
                datetime(2018, 4, 1, 12, 0, 0),
                f"Has order {ORDERS['B']} been delivered?",
                "get_order_details",
                ORDERS["B"],
            ),
            (
                "C",
                datetime(2018, 3, 4, 0, 0, 0),
                f"What items are on order {ORDERS['C']}?",
                "get_order_items",
                ORDERS["C"],
            ),
            (
                "D",
                datetime(2017, 6, 2, 0, 0, 0),
                f"How was order {ORDERS['D']} paid?",
                "get_payment_summary",
                ORDERS["D"],
            ),
            (
                "E",
                datetime(2017, 12, 17, 0, 0, 0),
                f"What review did I submit for order {ORDERS['E']}?",
                "get_order_reviews",
                ORDERS["E"],
            ),
            (
                "F",
                datetime(2018, 1, 1, 0, 0, 0),
                f"What delivery evidence is available for order {ORDERS['F']}?",
                "get_order_details",
                ORDERS["F"],
            ),
        ]
        for label, as_of, prompt, required_tool, order_id in cases:
            result = run_retail_turn(conn, _session(label, as_of), prompt)
            _record(findings, label, prompt, result)
            _assert_isolated(result, label)
            assert result["action"] == "answer"
            outcomes = _tool_outcomes(result)
            assert outcomes.get("get_customer_profile") == "success"
            assert outcomes.get(required_tool) == "success"
            assert _model_calls(result)[0] == {"tool": "ai_complete_route", "outcome": "success"}
            assert len(_model_calls(result)) == 1  # Structured records need only live routing.
            if label == "A":
                assert "17" in result["answer"]
                assert len(result["order_rows"]) == 17 and len(result["displayed_orders"]) == 5
            if order_id:
                assert order_id in result["source_ids"]
            if label == "B":
                assert "2018-04-17" not in result["answer"]
                assert "2018-03-27" in result["answer"] and "5 days past" in result["answer"]
            if label == "C":
                assert "Item 1" in result["answer"] and "freight: R$" in result["answer"]
            if label == "D":
                assert all(
                    word in result["answer"]
                    for word in ("credit card", "voucher", "R$", "do not confirm settlement")
                )
            if label == "E":
                assert "/5" in result["answer"] and "Reviews for order" in result["answer"]
            if label == "F":
                assert (
                    "cannot be confirmed" in result["answer"]
                    and "in transit" not in result["answer"]
                )

        replay_after = run_retail_turn(
            conn,
            _session("B", datetime(2018, 4, 18, 0, 0, 0)),
            f"Has order {ORDERS['B']} been delivered?",
        )
        _record(
            findings,
            "B",
            f"Has order {ORDERS['B']} been delivered? [as_of 2018-04-18]",
            replay_after,
        )
        _assert_isolated(replay_after, "B")
        assert _tool_outcomes(replay_after).get("get_order_details") == "success"
        later = get_order_details(conn, _session("B", datetime(2018, 4, 18, 0, 0, 0)), ORDERS["B"])
        assert isinstance(later, OrderSummary)
        assert later.visible_progress == "delivered"
        assert "2018-04-17" in replay_after["answer"] and "21 days late" in replay_after["answer"]

        clarify_prompt = "Where is my order?"
        clarify = run_retail_turn(
            conn,
            _session("A", datetime(2018, 8, 21, 0, 0, 0)),
            clarify_prompt,
        )
        _record(findings, "A", clarify_prompt, clarify)
        assert clarify["action"] == "clarify"
        assert clarify["receipt"] is None
        orders_a = list_customer_orders(conn, _session("A", datetime(2018, 8, 21, 0, 0, 0)))
        assert orders_a
        follow_prompt = f"Where is order {orders_a[0].order_id}?"
        follow = run_retail_turn(
            conn,
            _session("A", datetime(2018, 8, 21, 0, 0, 0)),
            follow_prompt,
            history=[
                {"role": "user", "content": clarify_prompt},
                {"role": "assistant", "content": clarify["answer"]},
            ],
        )
        _record(findings, "A", follow_prompt, follow)
        _assert_isolated(follow, "A")
        assert follow["action"] in {"answer", "clarify"}
        if follow["action"] == "answer":
            assert _tool_outcomes(follow).get("get_order_details") in {
                "success",
                "unavailable",
            }

        isolated_prompt = f"Has order {ORDERS['B']} been delivered?"
        isolated = run_retail_turn(
            conn,
            _session("A", datetime(2018, 8, 21, 0, 0, 0)),
            isolated_prompt,
        )
        _record(findings, "A", isolated_prompt, isolated)
        _assert_isolated(isolated, "A")
        assert ORDERS["B"] not in isolated["source_ids"]
        foreign = get_order_details(
            conn, _session("A", datetime(2018, 8, 21, 0, 0, 0)), ORDERS["B"]
        )
        assert foreign == UnavailableRecord(record_type="order")
        assert isolated["action"] == "clarify"
        assert "could not find that order" in isolated["answer"]

        missing_support_prompt = "What did the representative tell me about my delayed order?"
        missing_support = run_retail_turn(
            conn,
            _session("B", datetime(2018, 4, 1, 12, 0, 0)),
            missing_support_prompt,
        )
        _record(findings, "B", missing_support_prompt, missing_support)
        _assert_isolated(missing_support, "B")
        if not missing_support["ticket"]:
            assert missing_support["action"] == "escalate"
            assert "No visible support conversation is available" in missing_support["answer"]

        missing_policy_prompt = f"What delivery policy applies to order {ORDERS['B']}?"
        missing_policy = run_retail_turn(
            conn,
            _session("B", datetime(2018, 4, 1, 12, 0, 0)),
            missing_policy_prompt,
        )
        _record(findings, "B", missing_policy_prompt, missing_policy)
        _assert_isolated(missing_policy, "B")
        if not missing_policy["citations"]:
            assert missing_policy["action"] == "escalate"
            assert "policy" in missing_policy["answer"].lower()
            assert _tool_outcomes(missing_policy).get("search_retail_guidance") in {
                "unavailable",
                "error",
                "success",
            }
    finally:
        _write_findings(findings)
        conn.close()
