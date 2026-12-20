"""Allowlisted Maple knowledge retrieval. Search filters are not authorization.

Direct lookup and Cortex Search enforce the same approved-article allowlist.
When the Search service is suspended or unavailable, retrieval falls back.
"""

from __future__ import annotations

import json
from typing import Any

from servicing_agent.config import ENTERPRISE_SEARCH_SERVICE_NAME
from servicing_agent.knowledge.enterprise_allowlist import (
    APPROVED_ARTICLE_IDS,
    is_approved_article,
)
from servicing_agent.models.enterprise import (
    EnterpriseSession,
    KnowledgeArticle,
    KnowledgeArticlePage,
    KnowledgeArticleSummary,
    SessionRejected,
    UnavailableRecord,
)
from servicing_agent.services.app_log import log_search_failure
from servicing_agent.services.snowflake import fetch_all, fetch_one, fetch_value
from servicing_agent.tools.enterprise import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, session_is_authorized

UNAVAILABLE_ARTICLE = UnavailableRecord(record_type="knowledge_article")
SEARCH_INACTIVE = UnavailableRecord(record_type="knowledge_search")
SEARCH_ERROR = UnavailableRecord(record_type="knowledge_search_error")
REJECTED_SESSION = SessionRejected()


def _search_unavailable(exc: Exception) -> bool:
    text = str(exc).lower()
    return any(
        marker in text
        for marker in (
            "suspend",
            "not active",
            "inactive",
            "does not exist",
            "not found",
            "unknown search",
        )
    )


def _page_bounds(page: int, page_size: int) -> tuple[int, int]:
    return max(page, 1), min(max(page_size, 1), MAX_PAGE_SIZE)


def _allowlist_markers() -> str:
    return ", ".join(["%s"] * len(APPROVED_ARTICLE_IDS))


def list_available_product_guidance(
    conn: Any,
    session: EnterpriseSession,
    *,
    page: int = 1,
    page_size: int = DEFAULT_PAGE_SIZE,
) -> KnowledgeArticlePage | SessionRejected:
    if not session_is_authorized(conn, session):
        return REJECTED_SESSION
    page, page_size = _page_bounds(page, page_size)
    markers = _allowlist_markers()
    total = int(
        fetch_value(
            conn,
            f"""
            SELECT COUNT(*)
            FROM KNOWLEDGE.APPROVED_ARTICLES
            WHERE ARTICLE_ID IN ({markers})
            """,
            APPROVED_ARTICLE_IDS,
        )
        or 0
    )
    offset = (page - 1) * page_size
    rows = fetch_all(
        conn,
        f"""
        SELECT ARTICLE_ID, TITLE, AUDIENCE, STATUS
        FROM KNOWLEDGE.APPROVED_ARTICLES
        WHERE ARTICLE_ID IN ({markers})
        ORDER BY ARTICLE_ID ASC
        LIMIT %s OFFSET %s
        """,
        (*APPROVED_ARTICLE_IDS, page_size, offset),
    )
    return KnowledgeArticlePage(
        articles=[KnowledgeArticleSummary.model_validate(row) for row in rows],
        page=page,
        page_size=page_size,
        total_count=total,
        has_more=offset + len(rows) < total,
    )


def get_knowledge_article(
    conn: Any, session: EnterpriseSession, article_id: str
) -> KnowledgeArticle | UnavailableRecord | SessionRejected:
    if not session_is_authorized(conn, session):
        return REJECTED_SESSION
    if not is_approved_article(article_id):
        return UNAVAILABLE_ARTICLE
    row = fetch_one(
        conn,
        """
        SELECT ARTICLE_ID, TITLE, CONTENT_TEXT, AUDIENCE, STATUS, MODIFIED_AT
        FROM KNOWLEDGE.APPROVED_ARTICLES
        WHERE ARTICLE_ID = %s
          AND AUDIENCE = 'public'
          AND STATUS = 'published'
        """,
        (article_id,),
    )
    if row is None:
        return UNAVAILABLE_ARTICLE
    return KnowledgeArticle.model_validate(row)


def search_product_guidance(
    conn: Any, session: EnterpriseSession, query: str, *, limit: int = 4
) -> list[KnowledgeArticle] | UnavailableRecord | SessionRejected:
    if not session_is_authorized(conn, session):
        return REJECTED_SESSION
    if not query.strip():
        return []
    payload = {
        "query": query,
        "columns": ["SOURCE_ID", "ARTICLE_ID", "TITLE", "CHUNK_TEXT", "AUDIENCE", "STATUS"],
        "limit": min(20, max(limit * 3, limit)),
        "filter": {
            "@and": [
                {"@eq": {"AUDIENCE": "public"}},
                {"@eq": {"STATUS": "published"}},
            ]
        },
    }
    try:
        raw = fetch_value(
            conn,
            """
            SELECT PARSE_JSON(
              SNOWFLAKE.CORTEX.SEARCH_PREVIEW(%s, %s)
            )['results']
            """,
            (ENTERPRISE_SEARCH_SERVICE_NAME, json.dumps(payload)),
        )
    except Exception as exc:  # noqa: BLE001
        inactive = _search_unavailable(exc)
        log_search_failure(exc, inactive=inactive)
        return SEARCH_INACTIVE if inactive else SEARCH_ERROR
    if raw is None:
        return SEARCH_INACTIVE
    results = json.loads(raw) if isinstance(raw, str) else raw
    articles: list[KnowledgeArticle] = []
    seen: set[str] = set()
    for item in results or []:
        article_id = str(item.get("ARTICLE_ID") or item.get("article_id") or "")
        if not is_approved_article(article_id) or article_id in seen:
            continue
        article = get_knowledge_article(conn, session, article_id)
        if isinstance(article, KnowledgeArticle):
            articles.append(article)
            seen.add(article_id)
        if len(articles) >= limit:
            break
    return articles
