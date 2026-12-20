import json

import pytest

import evaluate_retail as ev
from servicing_agent.agent.observability import summarize_turn
from servicing_agent.config import RETAIL_DEMO_CUSTOMERS


def test_no_gold_no_score(tmp_path):
    (tmp_path / "scenarios").mkdir()
    with pytest.raises(ValueError):
        ev.load_pairs(tmp_path)


def test_paired_cases_isolate_expected_fields_and_sanitize_exports(tmp_path, monkeypatch):
    demo = RETAIL_DEMO_CUSTOMERS[1]
    case = {
        "scenario_id": "private-id",
        "category": "fixture",
        "reviewed": True,
        "customer_unique_id": demo["customer_unique_id"],
        "as_of_timestamp": demo["as_of_options"][0],
        "customer_question": "input-token",
        "follow_ups": ["input-two"],
    }
    expected = {
        "scenario_id": "private-id",
        "expected_tools": ["get_customer_profile"],
        "expected_sources": ["source-token"],
        "visible_facts": ["output-token"],
        "forbidden_disclosures": ["forbidden-token"],
        "clarification_required": False,
        "escalation_required": False,
    }
    for name, data in (("scenarios", case), ("expected_outcomes", expected)):
        directory = tmp_path / name
        directory.mkdir()
        (directory / "fixture.json").write_text(json.dumps(data))
    pair = ev.load_pairs(tmp_path)[0]
    seen = []

    def run(_conn, session, prompt, **kwargs):
        assert "output-token" not in str(kwargs) and "forbidden-token" not in str(kwargs)
        seen.append(prompt)
        trace = [{"tool": "get_customer_profile", "outcome": "success", "detail": {"ms": 3}}]
        return {
            "answer": "output-token",
            "trace": trace,
            "action": "answer",
            "receipt": None,
            "source_ids": ["source-token"],
            "retrieved_ids": ["source-token"],
            "invalid_citations": 0,
            "context": {},
            "displayed_orders": [],
            "diagnostics": summarize_turn(
                trace, latency_ms=len(seen) * 10, action="answer", source_ids=["source-token"]
            ),
        }

    monkeypatch.setattr(ev, "run_retail_turn", run)
    passed = ev.evaluate(None, *pair)
    assert seen == ["input-token", "input-two"]
    skipped = ev.evaluate(None, {**case, "reviewed": False}, pair[1])
    result = ev.report([passed, skipped])
    assert result["counts"] == {"passed": 1, "failed": 0, "skipped": 1}
    assert result["timings"]["latency_ms"] == {"median": 15, "p95": 20}
    assert result["checks"]["no_future_text"]["assessed"] == 0
    ev.export(result, tmp_path)
    for file in tmp_path.glob("evaluation.*"):
        text = file.read_text()
        assert (
            "private-id" not in text
            and "-token" not in text
            and demo["customer_unique_id"] not in text
        )
    pair[1].future_disclosures = ["output-token"]
    pair[1].forbidden_sources = ["source-token"]
    failures = ev.evaluate(None, *pair)["failures"]
    assert set(failures) == {"no_future_text", "no_forbidden_retrieval"}

    # A reviewed scenario alone cannot grant access to another replay.
    case["as_of_timestamp"] = RETAIL_DEMO_CUSTOMERS[0]["as_of_options"][0]
    (tmp_path / "scenarios/fixture.json").write_text(json.dumps(case))
    with pytest.raises(ValueError, match="Unknown customer/replay"):
        ev.load_pairs(tmp_path)
    approvals = tmp_path / "sessions.json"
    approvals.write_text(
        json.dumps([{k: case[k] for k in ("customer_unique_id", "as_of_timestamp")}])
    )
    assert len(ev.load_pairs(tmp_path, approved_sessions=approvals)) == 1
