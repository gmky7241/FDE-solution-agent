"""Public retail knowledge retrieval. Search filters are not authorization."""

from __future__ import annotations

import json
from datetime import date, datetime
from typing import Any

from servicing_agent.config import RETAIL_SEARCH_SERVICE_NAME
from servicing_agent.models.retail import RetailSession, UnavailableRecord
from servicing_agent.models.support import KnowledgeCitation, KnowledgeDocument
from servicing_agent.services.snowflake import fetch_all, fetch_value

UNAVAILABLE_POLICY = UnavailableRecord(record_type="policy")
PUBLIC_DOCUMENT_COLUMNS = """
  SOURCE_ID, DOC_TYPE, POLICY_ID, TITLE, VERSION, EFFECTIVE_FROM, EFFECTIVE_TO,
  VISIBILITY, PRODUCT_CATEGORY, PRODUCT_ID, CHUNK_TEXT, DATA_ORIGIN
"""


def _as_date(value: object) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text:
        return None
    return date.fromisoformat(text[:10])


def policy_effective_on(document: dict[str, Any], as_of: datetime) -> bool:
    start_date = _as_date(document.get("effective_from"))
    end_date = _as_date(document.get("effective_to"))
    if start_date is None or start_date > as_of.date():
        return False
    return end_date is None or end_date >= as_of.date()


def customer_citation(document: KnowledgeDocument) -> KnowledgeCitation:
    return KnowledgeCitation(
        source_id=document.source_id,
        doc_type=document.doc_type,
        policy_id=document.policy_id,
        title=document.title,
        version=document.version,
        effective_from=document.effective_from,
        effective_to=document.effective_to,
        product_category=document.product_category,
        product_id=document.product_id,
        data_origin=document.data_origin,
    )


def _public_search_row(item: dict[str, Any]) -> dict[str, Any]:
    return {str(key).lower(): value for key, value in item.items()}


def matches_product(doc: KnowledgeDocument, items: list[dict[str, Any]] | None) -> bool:
    """Both constraints must match the same verified item, never two different items."""
    if not doc.product_category and not doc.product_id:
        return doc.doc_type != "PRODUCT_GUIDE"
    return any(
        (not doc.product_id or doc.product_id == item.get("product_id"))
        and (
            not doc.product_category
            or doc.product_category
            in (item.get("product_category_name"), item.get("product_category_name_english"))
        )
        for item in items or []
    )


def _current_sources(
    conn: Any, session: RetailSession, ids: list[str]
) -> dict[str, KnowledgeDocument]:
    # Check the entire effective family before restricting to the search hits.
    markers = ", ".join(["%s"] * len(ids))
    day = session.as_of.date().isoformat()
    rows = fetch_all(
        conn,
        f"""
        WITH current_documents AS (
          SELECT {PUBLIC_DOCUMENT_COLUMNS}
          FROM SEARCH.RETAIL_PUBLIC_DOCUMENTS
          WHERE VISIBILITY='PUBLIC' AND DATA_ORIGIN='SYNTHETIC'
            AND EFFECTIVE_FROM <= %s::DATE AND (EFFECTIVE_TO IS NULL OR EFFECTIVE_TO >= %s::DATE)
          QUALIFY COUNT(*) OVER (PARTITION BY SOURCE_ID) = 1 AND
            COUNT(*) OVER (PARTITION BY DOC_TYPE,COALESCE(POLICY_ID,TITLE),PRODUCT_CATEGORY,PRODUCT_ID) = 1
        )
        SELECT {PUBLIC_DOCUMENT_COLUMNS} FROM current_documents WHERE SOURCE_ID IN ({markers})
    """,
        (day, day, *ids),
    )
    return {
        r["source_id"]: KnowledgeDocument.model_validate(r)
        for r in rows
        if r.get("visibility") == "PUBLIC"
        and r.get("data_origin") == "SYNTHETIC"
        and policy_effective_on(r, session.as_of)
    }


def get_applicable_policy(
    conn: Any, session: RetailSession, policy_id: str, *, items: list[dict[str, Any]] | None = None
) -> KnowledgeDocument | UnavailableRecord:
    rows = fetch_all(
        conn,
        f"""
        SELECT {PUBLIC_DOCUMENT_COLUMNS}
        FROM SEARCH.RETAIL_PUBLIC_DOCUMENTS
        WHERE POLICY_ID = %s
          AND VISIBILITY = 'PUBLIC'
          AND DOC_TYPE = 'POLICY'
        ORDER BY EFFECTIVE_FROM DESC, VERSION DESC
        """,
        (policy_id,),
    )
    applicable = [
        KnowledgeDocument.model_validate(row)
        for row in rows
        if row.get("doc_type") == "POLICY"
        and row.get("policy_id") == policy_id
        and row.get("visibility") == "PUBLIC"
        and row.get("data_origin") == "SYNTHETIC"
        and policy_effective_on(row, session.as_of)
    ]
    applicable = [doc for doc in applicable if matches_product(doc, items)]
    if len(applicable) != 1:
        return UNAVAILABLE_POLICY
    return applicable[0]


def search_retail_guidance(
    conn: Any,
    session: RetailSession,
    query: str,
    product_category: str | None = None,
    limit: int = 4,
    *,
    doc_type: str | None = None,
    items: list[dict[str, Any]] | None = None,
) -> list[KnowledgeDocument]:
    if not query.strip() or limit < 1:
        return []
    # Overfetch for post-filtering, including expired versions and stale index rows.
    filters: list[dict[str, Any]] = [{"@lte": {"EFFECTIVE_FROM": session.as_of.date().isoformat()}}]
    if product_category:
        filters.append({"@eq": {"PRODUCT_CATEGORY": product_category}})
    if doc_type:
        filters.append({"@eq": {"DOC_TYPE": doc_type}})
    payload: dict[str, Any] = {
        "query": query,
        "columns": [
            "SOURCE_ID",
            "DOC_TYPE",
            "POLICY_ID",
            "TITLE",
            "VERSION",
            "EFFECTIVE_FROM",
            "EFFECTIVE_TO",
            "VISIBILITY",
            "PRODUCT_CATEGORY",
            "PRODUCT_ID",
            "CHUNK_TEXT",
            "DATA_ORIGIN",
        ],
        "limit": min(100, max(20, limit * 5)),
        "filter": filters[0] if len(filters) == 1 else {"@and": filters},
    }
    raw = fetch_value(
        conn,
        """
        SELECT PARSE_JSON(
          SNOWFLAKE.CORTEX.SEARCH_PREVIEW(%s, %s)
        )['results']
        """,
        (RETAIL_SEARCH_SERVICE_NAME, json.dumps(payload)),
    )
    if raw is None:
        return []
    results = json.loads(raw) if isinstance(raw, str) else raw
    candidates: dict[str, KnowledgeDocument] = {}
    for item in results:
        row = _public_search_row(item)
        if row.get("visibility") != "PUBLIC":
            continue
        if row.get("data_origin") != "SYNTHETIC":
            continue
        if product_category and row.get("product_category") != product_category:
            continue
        if not policy_effective_on(row, session.as_of):
            continue
        if doc_type and row.get("doc_type") != doc_type:
            continue
        doc = KnowledgeDocument.model_validate(row)
        scope = (
            items
            if items is not None
            else ([{"product_category_name": product_category}] if product_category else [])
        )
        if not matches_product(doc, scope):
            continue
        candidates[doc.source_id] = doc
    if not candidates:
        return []
    # The index can lag behind a corrected or withdrawn document. Fail closed on drift.
    current = _current_sources(conn, session, list(candidates))
    return [doc for key, doc in candidates.items() if current.get(key) == doc][:limit]


def load_public_document(
    conn: Any, session: RetailSession, source_id: str, *, items: list[dict[str, Any]] | None = None
) -> KnowledgeDocument | UnavailableRecord:
    doc = _current_sources(conn, session, [source_id]).get(source_id)
    if doc is None or not matches_product(doc, items):
        return UNAVAILABLE_POLICY
    return doc
