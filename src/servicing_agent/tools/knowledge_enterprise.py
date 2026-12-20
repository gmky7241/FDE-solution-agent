"""Public Maple knowledge retrieval. Search filters are not authorization.

Cortex Search stays inactive until the knowledge inventory is approved.
Until then, listing and article reads use KNOWLEDGE.PUBLIC_ARTICLES.
"""

from __future__ import annotations

from typing import Any

from servicing_agent.models.enterprise import (
    EnterpriseSession,
    KnowledgeArticle,
    KnowledgeArticlePage,
    KnowledgeArticleSummary,
    SessionRejected,
    UnavailableRecord,
)
from servicing_agent.services.snowflake import fetch_all, fetch_one, fetch_value
from servicing_agent.tools.enterprise import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, session_is_authorized

UNAVAILABLE_ARTICLE = UnavailableRecord(record_type="knowledge_article")
SEARCH_INACTIVE = UnavailableRecord(record_type="knowledge_search")
REJECTED_SESSION = SessionRejected()
EXCLUDED_ARTICLE_IDS = {"ART-055"}


def _page_bounds(page: int, page_size: int) -> tuple[int, int]:
    return max(page, 1), min(max(page_size, 1), MAX_PAGE_SIZE)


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
    total = int(
        fetch_value(
            conn,
            """
            SELECT COUNT(*)
            FROM KNOWLEDGE.PUBLIC_ARTICLES
            WHERE ARTICLE_ID <> 'ART-055'
            """,
        )
        or 0
    )
    offset = (page - 1) * page_size
    rows = fetch_all(
        conn,
        """
        SELECT ARTICLE_ID, TITLE, AUDIENCE, STATUS
        FROM KNOWLEDGE.PUBLIC_ARTICLES
        WHERE ARTICLE_ID <> 'ART-055'
        ORDER BY ARTICLE_ID ASC
        LIMIT %s OFFSET %s
        """,
        (page_size, offset),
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
    if not article_id or article_id in EXCLUDED_ARTICLE_IDS:
        return UNAVAILABLE_ARTICLE
    row = fetch_one(
        conn,
        """
        SELECT ARTICLE_ID, TITLE, CONTENT_TEXT, AUDIENCE, STATUS, MODIFIED_AT
        FROM KNOWLEDGE.PUBLIC_ARTICLES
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
    conn: Any, session: EnterpriseSession, query: str
) -> UnavailableRecord | SessionRejected:
    del query
    if not session_is_authorized(conn, session):
        return REJECTED_SESSION
    return SEARCH_INACTIVE
