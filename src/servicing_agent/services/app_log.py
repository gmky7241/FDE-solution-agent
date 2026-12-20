"""Local Maple application logs.

Customer answers stay generic. These records go to the Streamlit terminal
and to the ignored file logs/maple_app.log.
"""

from __future__ import annotations

import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

LOGGER_NAME = "servicing_agent"
LOG_PATH = Path("logs") / "maple_app.log"


def get_logger() -> logging.Logger:
    logger = logging.getLogger(LOGGER_NAME)
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    logger.propagate = False
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    stream = logging.StreamHandler()
    stream.setFormatter(formatter)
    logger.addHandler(stream)
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return logger
    try:
        LOG_PATH.parent.mkdir(exist_ok=True)
        file_handler = RotatingFileHandler(LOG_PATH, maxBytes=1_000_000, backupCount=3)
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)
    except OSError:
        logger.warning("file log unavailable path=%s", LOG_PATH)
    return logger


def log_turn(result: dict[str, Any]) -> None:
    diagnostics = result.get("diagnostics") or {}
    scope = (result.get("context") or {}).get("scope") or ()
    account_id = scope[0] if len(scope) > 0 else ""
    user_id = scope[1] if len(scope) > 1 else ""
    tools = ",".join(
        f"{item.get('tool')}:{item.get('outcome')}"
        for item in diagnostics.get("tool_outcomes") or []
    )
    get_logger().info(
        "turn account=%s user=%s intent=%s action=%s reason=%s latency_ms=%s "
        "sql_ms=%s search_ms=%s answer_ms=%s model_calls=%s tools=%s",
        account_id,
        user_id,
        diagnostics.get("intent"),
        result.get("action"),
        result.get("reason") or diagnostics.get("decision_reason") or "-",
        diagnostics.get("latency_ms"),
        diagnostics.get("sql_ms"),
        diagnostics.get("search_ms"),
        diagnostics.get("answer_ms"),
        diagnostics.get("model_calls"),
        tools or "-",
    )


def log_search_failure(exc: Exception, *, inactive: bool) -> None:
    message = " ".join(str(exc).split())[:180]
    get_logger().warning(
        "product search %s error_type=%s detail=%s",
        "inactive" if inactive else "failed",
        type(exc).__name__,
        message or "-",
    )


def log_request_failure(exc: Exception, *, account_id: str, user_id: str) -> None:
    get_logger().exception(
        "request failed account=%s user=%s error_type=%s",
        account_id,
        user_id,
        type(exc).__name__,
    )
