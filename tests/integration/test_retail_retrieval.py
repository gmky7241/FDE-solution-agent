from __future__ import annotations

import os
from datetime import datetime

import pytest
import snowflake.connector

from servicing_agent.models.retail import (
    CustomerProfile,
    OrderSummary,
    PaymentSummary,
    RetailSession,
    UnavailableRecord,
)
from servicing_agent.services.snowflake import connect, fetch_value
from servicing_agent.tools.retail import (
    get_customer_profile,
    get_order_details,
    get_order_items,
    get_order_reviews,
    get_payment_summary,
    list_customer_orders,
)

pytestmark = pytest.mark.skipif(
    os.environ.get("REQUIRE_RETAIL_APP") != "1",
    reason="Retail app-role retrieval tests run only after reviewed grants",
)

CUSTOMERS = {
    "A": "8d50f5eadf50201ccdcedfb9e2ac8455",
    "B": "7c9413ff10fed052fb495b0ad0cec637",
    "C": "6204c4e582a95b6a350adf6988623bfb",
    "D": "33febb33a42a35f5826a22584b127f9d",
    "E": "75a8009b779f5925f34196f17b19962a",
    "F": "13467e882eb3a701826435ee4424f2bd",
}
ORDERS = {
    "B": "a3ba21f961c9d61f7502766974371616",
    "C": "005d9a5423d47281ac463a968b3936fb",
    "D": "0016dfedd97fc2950e388d2971d718c7",
    "E": "0ce9a24111d850192a933fcaab6fbad3",
    "F": "2d1e2d5bf4dc7227b3bfebb81328c15f",
}


def _session(label: str, as_of: datetime) -> RetailSession:
    return RetailSession(customer_unique_id=CUSTOMERS[label], as_of=as_of)


def test_runtime_role_cannot_read_raw_retail():
    conn = connect()
    try:
        with pytest.raises(snowflake.connector.errors.ProgrammingError):
            fetch_value(conn, "SELECT COUNT(*) FROM RAW_RETAIL.ORDERS")
    finally:
        conn.close()


def test_demo_retrieval_replay_and_isolation():
    conn = connect()
    try:
        after_a = datetime(2018, 8, 21, 0, 0, 0)
        profile_a = get_customer_profile(conn, _session("A", after_a))
        orders_a = list_customer_orders(conn, _session("A", after_a))
        assert isinstance(profile_a, CustomerProfile)
        assert profile_a.visible_order_count == 17
        assert len(orders_a) == 17

        before_b = get_order_details(
            conn, _session("B", datetime(2018, 4, 1, 12, 0, 0)), ORDERS["B"]
        )
        after_b = get_order_details(
            conn, _session("B", datetime(2018, 4, 18, 0, 0, 0)), ORDERS["B"]
        )
        assert isinstance(before_b, OrderSummary)
        assert before_b.visible_progress == "in_transit"
        assert before_b.overdue_days == 5
        assert before_b.order_delivered_customer_date is None
        assert isinstance(after_b, OrderSummary)
        assert after_b.visible_progress == "delivered"
        assert after_b.delivery_delay_days == 21

        hidden_review = get_order_reviews(
            conn, _session("B", datetime(2018, 3, 30, 12, 0, 0)), ORDERS["B"]
        )
        visible_review = get_order_reviews(
            conn, _session("B", datetime(2018, 4, 1, 12, 0, 0)), ORDERS["B"]
        )
        assert hidden_review == []
        assert isinstance(visible_review, list)
        assert len(visible_review) == 1

        items_c = get_order_items(conn, _session("C", datetime(2018, 3, 4, 0, 0, 0)), ORDERS["C"])
        details_c = get_order_details(
            conn, _session("C", datetime(2018, 3, 4, 0, 0, 0)), ORDERS["C"]
        )
        assert isinstance(items_c, list)
        assert len(items_c) == 3
        assert isinstance(details_c, OrderSummary)
        assert details_c.item_count == 3
        assert str(details_c.item_total) == "99.97"

        payments_d = get_payment_summary(
            conn, _session("D", datetime(2017, 6, 2, 0, 0, 0)), ORDERS["D"]
        )
        assert isinstance(payments_d, PaymentSummary)
        assert payments_d.payment_count == 2
        assert payments_d.payment_types == "credit_card,voucher"

        reviews_e = get_order_reviews(
            conn, _session("E", datetime(2017, 12, 17, 0, 0, 0)), ORDERS["E"]
        )
        assert isinstance(reviews_e, list)
        assert len(reviews_e) == 1
        assert reviews_e[0].review_score == 1

        details_f = get_order_details(
            conn, _session("F", datetime(2018, 1, 1, 0, 0, 0)), ORDERS["F"]
        )
        assert isinstance(details_f, OrderSummary)
        assert details_f.delivery_timestamp_missing is True
        assert details_f.visible_progress == "delivery_unknown"
        assert details_f.order_delivered_customer_date is None

        foreign = get_order_details(conn, _session("A", after_a), ORDERS["B"])
        missing = get_order_details(conn, _session("A", after_a), "missing-order")
        assert foreign == missing == UnavailableRecord(record_type="order")
    finally:
        conn.close()
