"""Explicit Maple knowledge allowlist after article-body review.

Published status alone does not approve an article. Direct lookup and Cortex
Search must use this same allowlist. ART-055 and internal documents stay out.
"""

from __future__ import annotations

APPROVED_ARTICLE_IDS = tuple(f"ART-{index:03d}" for index in range(1, 55))
EXCLUDED_ARTICLE_IDS = frozenset({"ART-055"})
APPROVED_ARTICLE_ID_SET = frozenset(APPROVED_ARTICLE_IDS)


def is_approved_article(article_id: str | None) -> bool:
    return bool(article_id) and article_id in APPROVED_ARTICLE_ID_SET


def allowlist_sql_list() -> str:
    return ", ".join(f"'{article_id}'" for article_id in APPROVED_ARTICLE_IDS)
