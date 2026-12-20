"""Load the approved Maple corpus and activate Cortex Search.

Requires --reviewed-setup and --approve-search. Does not grant administrative
privileges to the application role. Does not index ART-055 or private records.
"""

from __future__ import annotations

import argparse
import time

import snowflake.connector

from enterprise_maple import CANARY_GUID, DATABASE, SQL_DIR, WAREHOUSE, split_sql
from servicing_agent.knowledge.enterprise_allowlist import (
    APPROVED_ARTICLE_IDS,
    allowlist_sql_list,
)
from servicing_agent.knowledge.enterprise_corpus import corpus_rows_for_article

SERVICE = "ENTERPRISE_KNOWLEDGE_SEARCH"


def _cursor(conn: snowflake.connector.SnowflakeConnection):
    cur = conn.cursor()
    if cur is None:
        raise SystemExit("Search activation could not open a Snowflake cursor.")
    return cur


def _role_ok(cur) -> None:
    cur.execute("SELECT CURRENT_ROLE()")
    role = cur.fetchone()
    forbidden = {
        "SERVICING_APP_ROLE",
        "SERVICING_MCP_RO",
        "ENTERPRISE_SERVICING_APP_ROLE",
    }
    if role and role[0] in forbidden:
        raise SystemExit(f"Search activation cannot run as {role[0]}.")


def _load_articles(cur) -> list[dict[str, str]]:
    cur.execute(
        f"""
        SELECT ARTICLE_ID, TITLE, CONTENT_FILE, CONTENT_TEXT, AUDIENCE, STATUS
        FROM KNOWLEDGE.ARTICLES
        WHERE ARTICLE_ID IN ({allowlist_sql_list()})
        ORDER BY ARTICLE_ID
        """
    )
    rows = []
    for article_id, title, content_file, content_text, audience, status in cur.fetchall():
        rows.append(
            {
                "article_id": article_id,
                "title": title,
                "content_file": content_file,
                "content_text": content_text,
                "audience": audience,
                "status": status,
            }
        )
    return rows


def _insert_corpus(cur, articles: list[dict[str, str]]) -> int:
    corpus: list[tuple[object, ...]] = []
    seen: set[str] = set()
    for article in articles:
        for row in corpus_rows_for_article(article):
            seen.add(row["article_id"])
            corpus.append(
                (
                    row["source_id"],
                    row["article_id"],
                    row["title"],
                    row["product_category"],
                    row["chunk_text"],
                    row["audience"],
                    row["status"],
                    True,
                )
            )
    missing = [article_id for article_id in APPROVED_ARTICLE_IDS if article_id not in seen]
    if missing:
        raise SystemExit(f"Approved articles missing from corpus: {missing}")
    if any(row[1] == "ART-055" for row in corpus):
        raise SystemExit("ART-055 cannot be published to the search corpus.")
    if any(CANARY_GUID in str(row[4]) or "mermaid.ink" in str(row[4]) for row in corpus):
        raise SystemExit("Corpus still contains canary or mermaid blobs.")
    cur.execute("DELETE FROM SEARCH.PUBLIC_KNOWLEDGE_CORPUS")
    cur.executemany(
        """
        INSERT INTO SEARCH.PUBLIC_KNOWLEDGE_CORPUS (
          SOURCE_ID, ARTICLE_ID, TITLE, PRODUCT_CATEGORY, CHUNK_TEXT,
          AUDIENCE, STATUS, REVIEWED_FOR_SEARCH
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """,
        corpus,
    )
    return len(corpus)


def _mark_reviewed(cur) -> None:
    cur.execute(
        f"""
        UPDATE KNOWLEDGE.ARTICLES
        SET REVIEWED_FOR_SEARCH = TRUE
        WHERE ARTICLE_ID IN ({allowlist_sql_list()})
          AND AUDIENCE = 'public'
          AND STATUS = 'published'
        """
    )
    cur.execute(
        """
        UPDATE KNOWLEDGE.ARTICLES
        SET REVIEWED_FOR_SEARCH = FALSE
        WHERE ARTICLE_ID = 'ART-055'
           OR AUDIENCE <> 'public'
           OR STATUS <> 'published'
        """
    )


def _describe(cur) -> dict[str, object]:
    cur.execute(f"DESCRIBE CORTEX SEARCH SERVICE {SERVICE}")
    columns = [item[0].lower() for item in cur.description]
    values = cur.fetchone()
    if values is None:
        raise SystemExit("DESCRIBE CORTEX SEARCH SERVICE returned no rows.")
    return dict(zip(columns, values, strict=False))


def _wait_until_ready(cur, timeout_s: int = 600) -> dict[str, object]:
    deadline = time.time() + timeout_s
    last: dict[str, object] = {}
    while time.time() < deadline:
        last = _describe(cur)
        indexing = str(last.get("indexing_state") or "").upper()
        serving = str(last.get("serving_state") or "").upper()
        print(f"indexing_state={indexing} serving_state={serving}")
        if indexing in {"ACTIVE", "RUNNING"} and serving in {"ACTIVE", "RUNNING", ""}:
            return last
        if indexing == "SUSPENDED" and last.get("indexing_error"):
            raise SystemExit(f"Search indexing failed: {last.get('indexing_error')}")
        time.sleep(15)
    raise SystemExit(f"Search service was not ready: {last}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--connection", default="servicing_setup")
    parser.add_argument("--reviewed-setup", action="store_true")
    parser.add_argument("--approve-search", action="store_true")
    args = parser.parse_args()
    if not args.reviewed_setup or not args.approve_search:
        raise SystemExit("Search activation requires --reviewed-setup and --approve-search.")
    with snowflake.connector.connect(connection_name=args.connection) as conn:
        cur = _cursor(conn)
        _role_ok(cur)
        cur.execute("USE SECONDARY ROLES NONE")
        cur.execute(f"USE WAREHOUSE {WAREHOUSE}")
        cur.execute(f"USE DATABASE {DATABASE}")
        statements = split_sql((SQL_DIR / "13_search_activation.sql").read_text(encoding="utf-8"))
        create_table = next(
            statement
            for statement in statements
            if statement.upper().startswith(
                "CREATE TABLE IF NOT EXISTS SEARCH.PUBLIC_KNOWLEDGE_CORPUS"
            )
        )
        cur.execute("USE SCHEMA SEARCH")
        cur.execute(create_table)
        articles = _load_articles(cur)
        chunk_count = _insert_corpus(cur, articles)
        _mark_reviewed(cur)
        for statement in statements:
            upper = statement.upper()
            if upper.startswith("CREATE TABLE"):
                continue
            if upper.startswith("USE "):
                cur.execute(statement)
                continue
            cur.execute(statement)
        ready = _wait_until_ready(cur)
        cur.execute(
            """
            SELECT COUNT(*), COUNT(DISTINCT ARTICLE_ID)
            FROM SEARCH.PUBLIC_KNOWLEDGE_CORPUS
            """
        )
        corpus_counts = cur.fetchone()
        cur.execute(
            """
            SELECT COUNT(*)
            FROM SEARCH.PUBLIC_KNOWLEDGE_CORPUS
            WHERE ARTICLE_ID = 'ART-055'
            """
        )
        art055 = cur.fetchone()
        cur.execute(
            """
            SELECT COUNT(*)
            FROM KNOWLEDGE.ARTICLES
            WHERE REVIEWED_FOR_SEARCH = TRUE
            """
        )
        reviewed = cur.fetchone()
        print(f"corpus_rows={chunk_count} distinct_articles={corpus_counts}")
        print(f"art055_rows={art055} reviewed_articles={reviewed}")
        print(f"service_ready={ready}")


if __name__ == "__main__":
    main()
