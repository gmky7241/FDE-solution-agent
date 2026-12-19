from load_olist_retail import recover_swaps, rollback_publication


class FakeCursor:
    def __init__(self) -> None:
        self.statements: list[str] = []

    def execute(self, sql: str) -> None:
        self.statements.append(sql)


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
