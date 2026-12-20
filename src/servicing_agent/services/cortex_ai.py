"""Structured Cortex AI_COMPLETE calls."""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel

from servicing_agent.config import MODEL
from servicing_agent.services.snowflake import fetch_value


def complete_json(conn: Any, prompt: str, response_format: dict[str, Any]) -> dict[str, Any]:
    schema_sql = json.dumps(response_format)
    raw = fetch_value(
        conn,
        """
        SELECT AI_COMPLETE(
          model => %s,
          prompt => %s,
          model_parameters => {'temperature': 0, 'max_tokens': 4096},
          response_format => PARSE_JSON(%s)
        )
        """,
        (MODEL, prompt, schema_sql),
    )
    if raw is None:
        raise RuntimeError("AI_COMPLETE returned no result.")
    if isinstance(raw, BaseModel):
        return raw.model_dump()
    if isinstance(raw, dict):
        return raw
    return json.loads(raw)
