from datetime import datetime

import pytest

from load_support_knowledge import (
    SupportLoadError,
    load_knowledge_rows,
    load_support_rows,
    publish_fixtures,
)
from servicing_agent.models.support import (
    KnowledgeDocument,
    SupportFixtureSet,
    TicketEventFixture,
    TicketFixture,
)


class RecordingCursor:
    def __init__(self, fail_on: str | None = None) -> None:
        self.fail_on = fail_on
        self.statements: list[tuple[str, tuple | None]] = []

    def execute(self, sql: str, params=None):
        self.statements.append((sql, params))
        if self.fail_on and self.fail_on in sql:
            raise RuntimeError("forced load failure")

    def executemany(self, sql: str, rows):
        self.statements.append((sql, tuple(rows)))
        if self.fail_on and self.fail_on in sql:
            raise RuntimeError("forced load failure")

    def fetchone(self) -> tuple[int]:
        return (0,)


class RecordingConnection:
    def __init__(self) -> None:
        self.commits = 0
        self.rollbacks = 0

    def commit(self) -> None:
        self.commits += 1

    def rollback(self) -> None:
        self.rollbacks += 1


def _fixtures() -> SupportFixtureSet:
    return SupportFixtureSet(
        tickets=[
            TicketFixture(
                ticket_id="T1",
                customer_unique_id="cust-a",
                order_id="order-a",
                category="delivery",
                subject="pending candidate subject",
                opened_at=datetime(2018, 4, 1, 9, 0, 0),
            )
        ],
        ticket_events=[
            TicketEventFixture(
                event_id="E1",
                ticket_id="T1",
                customer_unique_id="cust-a",
                occurred_at=datetime(2018, 4, 1, 9, 5, 0),
                status="OPEN",
                event_type="opened",
                customer_summary="pending candidate event",
            )
        ],
    )


def _documents() -> list[KnowledgeDocument]:
    return [
        KnowledgeDocument(
            source_id="SRC1",
            doc_type="POLICY",
            policy_id="POL_DELIVERY",
            title="Delivery",
            version="v1",
            effective_from=datetime(2017, 1, 1).date(),
            visibility="PUBLIC",
            chunk_text="Candidate-authored delivery rule.",
        )
    ]


def test_incremental_load_deletes_only_incoming_ids():
    cursor = RecordingCursor()
    load_support_rows(cursor, _fixtures(), replace_all=False)
    load_knowledge_rows(cursor, _documents(), replace_all=False)
    deletes = [sql for sql, _params in cursor.statements if sql.startswith("DELETE FROM")]
    assert deletes
    assert all("WHERE" in sql and "IN (" in sql for sql in deletes)
    assert not any(sql == "DELETE FROM SUPPORT.TICKETS" for sql in deletes)
    ticket_delete = next(item for item in cursor.statements if "SUPPORT.TICKETS" in item[0])
    assert ticket_delete[1] == ("T1",)


def test_full_replace_requires_explicit_table_delete_path():
    cursor = RecordingCursor()
    load_support_rows(cursor, _fixtures(), replace_all=True)
    deletes = [sql for sql, _params in cursor.statements if sql.startswith("DELETE FROM")]
    assert "DELETE FROM SUPPORT.TICKETS" in deletes
    assert all("WHERE" not in sql for sql in deletes)


def test_failed_load_rolls_back_without_commit():
    cursor = RecordingCursor(fail_on="INSERT INTO SUPPORT.TICKET_EVENTS")
    conn = RecordingConnection()
    with pytest.raises(SupportLoadError):
        publish_fixtures(conn, cursor, _fixtures(), _documents(), replace_all=False)
    assert conn.commits == 0
    assert conn.rollbacks == 1


def test_publication_without_tickets_does_not_touch_support():
    cursor = RecordingCursor()
    conn = RecordingConnection()
    counts = publish_fixtures(conn, cursor, None, _documents(), replace_all=False)
    assert counts["tickets"] is None and conn.commits == 1
    assert all("SUPPORT." not in sql for sql, _ in cursor.statements)
    assert any("INSERT INTO SEARCH.RETAIL_PUBLIC_CORPUS" in sql for sql, _ in cursor.statements)
    with pytest.raises(SupportLoadError):
        publish_fixtures(conn, cursor, None, _documents(), replace_all=True)


def test_document_reassignment_rolls_back_before_publication():
    class Conflict(RecordingCursor):
        def fetchone(self):
            return (1,)

    cursor = Conflict()
    conn = RecordingConnection()
    with pytest.raises(SupportLoadError):
        publish_fixtures(conn, cursor, None, _documents(), replace_all=False)
    assert conn.rollbacks == 1 and not conn.commits
    assert not any("DELETE" in sql or "INSERT" in sql for sql, _ in cursor.statements)
