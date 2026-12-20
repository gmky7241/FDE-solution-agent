import logging

from servicing_agent.services.app_log import get_logger, log_turn


def test_turn_log_records_reason_without_raising(caplog):
    logger = get_logger()
    logger.addHandler(caplog.handler)
    try:
        with caplog.at_level(logging.INFO, logger=logger.name):
            log_turn(
                {
                    "action": "answer",
                    "reason": "search_inactive",
                    "context": {"scope": ("ACC-002", "USER-004", "reporter")},
                    "diagnostics": {
                        "intent": "product_guidance",
                        "latency_ms": 12,
                        "sql_ms": 4,
                        "search_ms": 0,
                        "answer_ms": 0,
                        "model_calls": 0,
                        "tool_outcomes": [
                            {"tool": "search_product_guidance", "outcome": "unavailable"}
                        ],
                    },
                }
            )
    finally:
        logger.removeHandler(caplog.handler)
    assert "reason=search_inactive" in caplog.text
    assert "account=ACC-002" in caplog.text
    assert "user=USER-004" in caplog.text
