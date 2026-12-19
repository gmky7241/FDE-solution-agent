import pytest

from load_olist_retail import (
    RetailLoadError,
    cli,
    complete_publication,
    publish_staging,
    recover_swaps,
    rollback_publication,
)
from retail_olist import LOAD_TABLES, RAW_SCHEMA


class FakeCursor:
    def __init__(self) -> None:
        self.statements: list[str] = []

    def execute(self, sql: str) -> None:
        self.statements.append(sql)


class FakeConnection:
    def __init__(self, cursor: FakeCursor) -> None:
        self._cursor = cursor

    def cursor(self) -> "FakeConnection":
        return self

    def __enter__(self) -> FakeCursor:
        return self._cursor

    def __exit__(self, *args: object) -> None:
        return None


class PublishCursor:
    def __init__(self, mismatch_table: str | None = None) -> None:
        self.statements: list[str] = []
        self.published = {str(spec["published"]): 0 for spec in LOAD_TABLES}
        self.staging = {str(spec["published"]): int(spec["expected_rows"]) for spec in LOAD_TABLES}
        self.previous = {str(spec["published"]): 0 for spec in LOAD_TABLES}
        self.expected = {str(spec["published"]): int(spec["expected_rows"]) for spec in LOAD_TABLES}
        self.mismatch_table = mismatch_table
        self._row: tuple[int] | None = None

    def execute(self, sql: str) -> None:
        self.statements.append(sql)
        if sql.startswith(f"SELECT COUNT(*) FROM {RAW_SCHEMA}."):
            name = sql.rsplit(".", 1)[1]
            if name.endswith("_STG"):
                self._row = (self.staging[name[: -len("_STG")]],)
            elif name.endswith("_PREV"):
                self._row = (self.previous[name[: -len("_PREV")]],)
            else:
                count = self.published[name]
                if self.mismatch_table == name and count == self.expected[name]:
                    count -= 1
                self._row = (count,)
            return
        if " SWAP WITH " in sql and sql.endswith("_STG"):
            table = sql.split(f"{RAW_SCHEMA}.", 1)[1].split(" ", 1)[0]
            self.published[table], self.staging[table] = (
                self.staging[table],
                self.published[table],
            )

    def fetchone(self) -> tuple[int] | None:
        return self._row


def test_recover_swaps_reverses_completed_publication():
    cursor = FakeCursor()
    recover_swaps(cursor, ["CUSTOMERS", "ORDERS", "ORDER_ITEMS"])
    assert cursor.statements == [
        "ALTER TABLE RAW_RETAIL.ORDER_ITEMS SWAP WITH RAW_RETAIL.ORDER_ITEMS_STG",
        "ALTER TABLE RAW_RETAIL.ORDERS SWAP WITH RAW_RETAIL.ORDERS_STG",
        "ALTER TABLE RAW_RETAIL.CUSTOMERS SWAP WITH RAW_RETAIL.CUSTOMERS_STG",
    ]


def test_first_load_rollback_drops_retail_views_after_swap_back():
    cursor = FakeCursor()
    rollback_publication(cursor, ["CUSTOMERS"], first_load=True)
    assert cursor.statements[0] == (
        "ALTER TABLE RAW_RETAIL.CUSTOMERS SWAP WITH RAW_RETAIL.CUSTOMERS_STG"
    )
    assert "DROP VIEW IF EXISTS RETAIL.CUSTOMER_PROFILE" in cursor.statements
    assert "DROP VIEW IF EXISTS RETAIL.ORDER_REVIEWS" in cursor.statements
    assert all("CORE" not in statement for statement in cursor.statements)


def test_replace_rollback_recreates_views_over_restored_tables():
    cursor = FakeCursor()
    rollback_publication(cursor, ["ORDERS"], first_load=False)
    assert cursor.statements[0] == "ALTER TABLE RAW_RETAIL.ORDERS SWAP WITH RAW_RETAIL.ORDERS_STG"
    assert any(
        statement.startswith("CREATE OR REPLACE VIEW RETAIL.ORDER_SUMMARY")
        for statement in cursor.statements
    )


def test_published_row_count_mismatch_reverses_completed_swaps():
    cursor = PublishCursor(mismatch_table="ORDER_PAYMENTS")
    with pytest.raises(RetailLoadError, match="ORDER_PAYMENTS row count"):
        publish_staging(cursor, publish_replace=False)

    swap_statements = [sql for sql in cursor.statements if " SWAP WITH " in sql]
    assert swap_statements == [
        "ALTER TABLE RAW_RETAIL.CUSTOMERS SWAP WITH RAW_RETAIL.CUSTOMERS_STG",
        "ALTER TABLE RAW_RETAIL.ORDERS SWAP WITH RAW_RETAIL.ORDERS_STG",
        "ALTER TABLE RAW_RETAIL.ORDER_ITEMS SWAP WITH RAW_RETAIL.ORDER_ITEMS_STG",
        "ALTER TABLE RAW_RETAIL.ORDER_PAYMENTS SWAP WITH RAW_RETAIL.ORDER_PAYMENTS_STG",
        "ALTER TABLE RAW_RETAIL.ORDER_PAYMENTS SWAP WITH RAW_RETAIL.ORDER_PAYMENTS_STG",
        "ALTER TABLE RAW_RETAIL.ORDER_ITEMS SWAP WITH RAW_RETAIL.ORDER_ITEMS_STG",
        "ALTER TABLE RAW_RETAIL.ORDERS SWAP WITH RAW_RETAIL.ORDERS_STG",
        "ALTER TABLE RAW_RETAIL.CUSTOMERS SWAP WITH RAW_RETAIL.CUSTOMERS_STG",
    ]
    assert all(count == 0 for count in cursor.published.values())
    assert all("ORDER_REVIEWS SWAP" not in sql for sql in swap_statements)


def test_cli_reports_publication_failure(monkeypatch: pytest.MonkeyPatch):
    def fail_main() -> None:
        raise RetailLoadError("Published ORDER_PAYMENTS row count 103885 != expected 103886")

    monkeypatch.setattr("load_olist_retail.main", fail_main)
    with pytest.raises(SystemExit, match="ORDER_PAYMENTS row count") as exc:
        cli()
    assert exc.value.code != 0


def test_reconciliation_launch_failure_recovers_publication(monkeypatch: pytest.MonkeyPatch):
    cursor = FakeCursor()
    conn = FakeConnection(cursor)

    def fail_launch(*args: object, **kwargs: object) -> None:
        raise FileNotFoundError("reconcile_olist_retail.py")

    monkeypatch.setattr("load_olist_retail.subprocess.run", fail_launch)
    with pytest.raises(RetailLoadError, match="failed to start"):
        complete_publication(
            conn,
            "servicing_setup",
            True,
            ["CUSTOMERS", "ORDERS", "ORDER_ITEMS"],
            True,
        )
    assert cursor.statements[:3] == [
        "ALTER TABLE RAW_RETAIL.ORDER_ITEMS SWAP WITH RAW_RETAIL.ORDER_ITEMS_STG",
        "ALTER TABLE RAW_RETAIL.ORDERS SWAP WITH RAW_RETAIL.ORDERS_STG",
        "ALTER TABLE RAW_RETAIL.CUSTOMERS SWAP WITH RAW_RETAIL.CUSTOMERS_STG",
    ]
    assert "DROP VIEW IF EXISTS RETAIL.ORDER_SUMMARY" in cursor.statements
    assert all("CORE" not in statement for statement in cursor.statements)
