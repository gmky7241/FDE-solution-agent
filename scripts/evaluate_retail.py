"""Check paired candidate files offline. --live runs reviewed cases without writes."""

import argparse
import json
import math
import re
from contextlib import closing
from datetime import datetime
from html import escape
from pathlib import Path
from statistics import median
from typing import Any

import yaml

from servicing_agent.agent.observability import safe_refs
from servicing_agent.agent.retail_orchestrator import run_retail_turn
from servicing_agent.config import RETAIL_ALLOWED_TOOLS, RETAIL_DEMO_CUSTOMERS
from servicing_agent.models.retail import RetailSession
from servicing_agent.services.snowflake import connect
from support_knowledge import (
    EVALS_DIR,
    ROOT,
    ExpectedOutcome,
    load_expected_outcomes,
    validate_expected_outcomes,
)

METRICS = (
    "tools",
    "fact_phrases",
    "citations",
    "sources",
    "clarification",
    "escalation",
    "no_forbidden_text",
    "no_forbidden_retrieval",
    "no_future_text",
    "no_receipt",
    "execution",
)
TIMINGS = ("latency_ms", "sql_ms", "search_ms", "routing_ms", "answer_ms")


def strings(value: list[str] | str | None) -> list[str]:
    return [value] if isinstance(value, str) else value or []


def load_pairs(
    root: Path = EVALS_DIR, *, approved_sessions: Path | None = None
) -> list[tuple[dict[str, Any], ExpectedOutcome]]:
    outcomes = load_expected_outcomes(root / "expected_outcomes")
    if validate_expected_outcomes(outcomes):
        raise ValueError("Missing or duplicate outcome fields")
    by_id = {o.scenario_id: o for o in outcomes}
    pairs = []
    sessions = {
        (c["customer_unique_id"], datetime.fromisoformat(t))
        for c in RETAIL_DEMO_CUSTOMERS
        for t in c["as_of_options"]
    }
    # Explicit operator input, separate from scenario content and never available to chat.
    if approved_sessions is not None:
        entries = json.loads(approved_sessions.read_text(encoding="utf-8"))
        if not isinstance(entries, list):
            raise ValueError("Expected a list of approved customer/replay pairs")
        for entry in entries:
            customer = entry["customer_unique_id"]
            clock = datetime.fromisoformat(entry["as_of_timestamp"])
            if not re.fullmatch("[0-9a-f]{32}", customer) or clock.tzinfo is not None:
                raise ValueError("Invalid evaluation customer/replay pair")
            sessions.add((customer, clock))
    for path in sorted((root / "scenarios").iterdir()):
        if path.suffix not in {".yaml", ".json"} or path.stem.endswith("_template"):
            continue
        case = yaml.safe_load(path.read_text(encoding="utf-8"))
        outcome = by_id.pop(case["scenario_id"], None)
        if outcome is None or not isinstance(case["scenario_id"], str):
            raise ValueError("Missing matching outcome or duplicate scenario")
        if not re.fullmatch("[a-zA-Z0-9_-]{1,30}", case["category"]) or not isinstance(
            case["reviewed"], bool
        ):
            raise ValueError("Use a short category code and an explicit reviewed boolean")
        clock = datetime.fromisoformat(str(case["as_of_timestamp"]))
        if (case["customer_unique_id"], clock) not in sessions:
            raise ValueError("Unknown customer/replay pair")
        if (
            not isinstance(case.get("follow_ups", []), list)
            or outcome.expected_tools is None
            or not set(outcome.expected_tools) <= RETAIL_ALLOWED_TOOLS
        ):
            raise ValueError("Missing/unknown expected tools or invalid follow-ups")
        values = [
            case["customer_question"],
            *case.get("follow_ups", []),
            *strings(outcome.visible_facts),
            *strings(outcome.expected_sources),
            *strings(outcome.forbidden_disclosures),
            *strings(outcome.forbidden_sources),
            *strings(outcome.future_disclosures),
        ]
        if not all(isinstance(v, str) and v.strip() for v in values) or (
            outcome.clarification_required and outcome.escalation_required
        ):
            raise ValueError("Blank input or conflicting final decisions")
        pairs.append((case, outcome))
    if by_id or not pairs:
        raise ValueError("No scenarios or unmatched expected outcomes")
    return pairs


def score(turns: list[dict[str, Any]], outcome: ExpectedOutcome) -> dict[str, bool]:
    final = turns[-1]
    text = "\n".join(t["answer"] for t in turns).casefold()
    retrieved = {ref for turn in turns for ref in turn["retrieved_ids"]}
    executed = {
        s["tool"]
        for s in final["trace"]
        if s["tool"] in RETAIL_ALLOWED_TOOLS and s["outcome"] in {"success", "error", "unavailable"}
    }
    expected = set(strings(outcome.expected_sources))
    checks = {
        "tools": executed == set(outcome.expected_tools or []),
        "fact_phrases": all(
            v.casefold() in final["answer"].casefold() for v in strings(outcome.visible_facts)
        ),
        "citations": all(
            not t["invalid_citations"] and set(t["source_ids"]) <= set(t["retrieved_ids"])
            for t in turns
        ),
        "sources": set(final["source_ids"]) == expected,
        "clarification": (final["action"] == "clarify") == outcome.clarification_required,
        "escalation": (final["action"] == "escalate") == outcome.escalation_required,
        "no_forbidden_text": not any(
            v.casefold() in text for v in strings(outcome.forbidden_disclosures)
        ),
        "no_forbidden_retrieval": not retrieved.intersection(outcome.forbidden_sources or []),
        "no_future_text": not any(
            v.casefold() in text for v in strings(outcome.future_disclosures)
        ),
        "no_receipt": all(t["receipt"] is None for t in turns),
        "execution": not any(
            s["outcome"] in {"error", "skipped_budget"} for t in turns for s in t["trace"]
        ),
    }
    for metric, values in (
        ("no_forbidden_text", outcome.forbidden_disclosures),
        ("no_forbidden_retrieval", outcome.forbidden_sources),
        ("no_future_text", outcome.future_disclosures),
    ):
        if not values:
            del checks[metric]
    if not expected and not any(t["source_ids"] or t["invalid_citations"] for t in turns):
        del checks["citations"]
    return checks


def evaluate(conn: Any, case: dict[str, Any], outcome: ExpectedOutcome) -> dict[str, Any]:
    row: dict[str, Any] = {
        "case": safe_refs([case["scenario_id"]])[0],
        "category": case["category"],
        "turns": [],
    }
    if not case["reviewed"]:
        return {**row, "status": "skipped", "failures": ["not_reviewed"]}
    session = RetailSession(
        customer_unique_id=case["customer_unique_id"],
        as_of=datetime.fromisoformat(str(case["as_of_timestamp"])),
    )
    turns = []
    history = []
    context = {}
    displayed = []
    try:
        for prompt in [case["customer_question"], *case.get("follow_ups", [])]:
            turn = run_retail_turn(
                conn,
                session,
                prompt,
                history=history,
                context=context,
                displayed_order_ids=displayed,
            )
            context = turn["context"]
            displayed = [o["order_id"] for o in turn["displayed_orders"]] or displayed
            history.append({"role": "user", "content": prompt})
            turns.append(turn)
            row["turns"].append(turn["diagnostics"])
        row["checks"] = score(turns, outcome)
    except Exception:  # noqa: BLE001 - never export connector/model exception bodies
        return {
            **row,
            "status": "failed",
            "failures": ["execution"],
            "checks": {"execution": False},
        }
    row["failures"] = [k for k, v in row["checks"].items() if not v]
    row["status"] = "failed" if row["failures"] else "passed"
    return row


def report(rows: list[dict[str, Any]]) -> dict[str, Any]:
    turns = [t for row in rows for t in row["turns"]]
    timings = {}
    for key in TIMINGS:
        values = sorted(t[key] for t in turns)
        if values:
            timings[key] = {
                "median": median(values),
                "p95": values[math.ceil(0.95 * len(values)) - 1],
            }
    metrics = {}
    for metric in METRICS:
        results = [r["checks"][metric] for r in rows if metric in r.get("checks", {})]
        metrics[metric] = {"passed": sum(results), "assessed": len(results)}

    def counts(group):
        return {s: sum(r["status"] == s for r in group) for s in ("passed", "failed", "skipped")}

    return {
        "counts": counts(rows),
        "turn_count": len(turns),
        "model_calls": sum(t["model_calls"] for t in turns),
        "by_category": {
            k: counts([r for r in rows if r["category"] == k])
            for k in sorted({r["category"] for r in rows})
        },
        "timings": timings,
        "checks": metrics,
        "cases": rows,
    }


def export(result: dict[str, Any], directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "evaluation.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    html = [
        "<!doctype html><html lang='en'><meta charset='utf-8'><title>Retail evaluation</title>",
        "<style>body{font:16px system-ui;color:#152638;margin:3% auto;padding:1rem;max-width:60rem}table{border-collapse:collapse;width:100%}th,td{text-align:left;padding:.5rem;border-bottom:1px solid #ccd6dd}</style>",
        "<h1>Retail evaluation</h1><p>Read-only engineering checks. Phrase matches are not verified factual accuracy. No business KPIs.</p>",
        f"<p>{result['turn_count']} turns · {result['model_calls']} model calls · {escape(str(result['counts']))}</p>",
    ]
    for name in ("by_category", "checks", "timings"):
        section = result[name]
        if not section:
            continue
        fields = list(next(iter(section.values())))
        html.append(
            f"<h2>{name.replace('_', ' ').capitalize()}</h2><table><tr><th>Measure</th>"
            + "".join(f"<th>{f}</th>" for f in fields)
            + "</tr>"
        )
        for label, values in section.items():
            html.append(
                f"<tr><th>{escape(label)}</th>"
                + "".join(f"<td>{values[f]}</td>" for f in fields)
                + "</tr>"
            )
        html.append("</table>")
    html.append("<h2>Failures and skips</h2>")
    for row in result["cases"]:
        if row["failures"]:
            html.append(f"<p>{escape(row['case'])} · {escape(', '.join(row['failures']))}</p>")
    (directory / "evaluation.html").write_text("\n".join(html) + "</html>", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument(
        "--approved-sessions",
        type=Path,
        help="Operator-approved JSON list of additional evaluation sessions",
    )
    args = parser.parse_args()
    try:
        pairs = load_pairs(approved_sessions=args.approved_sessions)
    except (TypeError, ValueError, KeyError, OSError, yaml.YAMLError):
        raise SystemExit(
            "Evaluation blocked: supply valid paired scenarios and outcomes; see evals templates."
        ) from None
    reviewed = sum(c["reviewed"] for c, _ in pairs)
    print(f"Paired: {len(pairs)}; reviewed: {reviewed}")
    if not args.live:
        return
    if not reviewed:
        raise SystemExit("No reviewed cases; no connection opened.")
    with closing(connect()) as conn:
        result = report([evaluate(conn, c, o) for c, o in pairs])
    export(result, ROOT / "data" / "processed")
    print(result["counts"])
    if result["counts"]["failed"] or result["counts"]["skipped"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
