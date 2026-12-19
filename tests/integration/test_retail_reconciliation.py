from __future__ import annotations

import os

import pytest
import snowflake.connector

from reconcile_olist_retail import reconcile, require_session

pytestmark = pytest.mark.skipif(
    os.environ.get("REQUIRE_RETAIL_SNOWFLAKE") != "1",
    reason="Retail Snowflake reconciliation runs only after a reviewed load",
)


def test_retail_reconciliation_requires_setup_connection():
    connection = os.environ.get("SNOWFLAKE_SETUP_CONNECTION_NAME")
    if not connection:
        pytest.fail("SNOWFLAKE_SETUP_CONNECTION_NAME is required for retail integration tests")
    conn = snowflake.connector.connect(connection_name=connection)
    try:
        with conn.cursor() as cur:
            require_session(cur, reviewed_setup=True)
            report = reconcile(cur)
    finally:
        conn.close()
    assert report["ok"] is True
    assert report["counts"]["ORDERS"] == 99441
    assert report["demo_customers"]["A"]["order_count"] == 17
    assert report["demo_customers"]["B"]["order_count"] == 1
