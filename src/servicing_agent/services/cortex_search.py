"""Public Cortex Search. Indexed text is public policy and product content only."""

from __future__ import annotations

import json
from typing import Any

from servicing_agent.config import SEARCH_SERVICE_NAME
from servicing_agent.services.snowflake import fetch_value


def search_guidance(conn: Any, query: str, limit: int = 4) -> list[dict[str, Any]]:
    payload = json.dumps(
        {
            "query": query,
            "columns": ["SOURCE_ID", "DOC_TYPE", "TITLE", "VERSION", "CHUNK_TEXT"],
            "limit": limit,
        }
    )
    raw = fetch_value(
        conn,
        """
        SELECT PARSE_JSON(
          SNOWFLAKE.CORTEX.SEARCH_PREVIEW(%s, %s)
        )['results']
        """,
        (SEARCH_SERVICE_NAME, payload),
    )
    if raw is None:
        return []
    results = json.loads(raw) if isinstance(raw, str) else raw
    cleaned = []
    for item in results:
        cleaned.append(
            {
                "source_id": item.get("SOURCE_ID"),
                "doc_type": item.get("DOC_TYPE"),
                "title": item.get("TITLE"),
                "version": item.get("VERSION"),
                "chunk_text": item.get("CHUNK_TEXT"),
            }
        )
    return cleaned
