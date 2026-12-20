"""Turn-state helpers for traces and results."""

from __future__ import annotations

import time
from typing import Any, Literal, cast

from servicing_agent.models.response import TurnResult


def trace_step(tool: str, outcome: str, detail: dict[str, Any]) -> dict[str, Any]:
    return {"tool": tool, "outcome": outcome, "detail": detail}


def turn_result(
    answer: str,
    action: str,
    trace: list[dict[str, Any]],
    started: float,
    evidence: dict[str, Any] | None = None,
    source_ids: list[str] | None = None,
) -> dict[str, Any]:
    result = TurnResult(
        answer=answer,
        action=cast(Literal["answer", "clarify", "escalate", "refuse"], action),
        trace=trace,
        latency_ms=int((time.perf_counter() - started) * 1000),
        source_ids=source_ids or [],
    )
    payload = result.model_dump()
    payload["receipt"] = None
    return payload
