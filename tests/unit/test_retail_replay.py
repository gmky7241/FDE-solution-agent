from datetime import datetime

from servicing_agent.models.retail import RetailSession
from servicing_agent.tools.replay import (
    chronology_flags,
    delivery_delay_days,
    overdue_days,
    review_content_visible,
    visible_progress,
)
from servicing_agent.tools.retail import _visible_order_row

B_ORDER = {
    "order_id": "a3ba21f961c9d61f7502766974371616",
    "customer_unique_id": "7c9413ff10fed052fb495b0ad0cec637",
    "customer_city": "goianira",
    "customer_state": "GO",
    "order_purchase_timestamp": datetime(2018, 3, 4, 8, 56, 57),
    "order_approved_at": datetime(2018, 3, 4, 9, 9, 52),
    "order_delivered_carrier_date": datetime(2018, 3, 7, 20, 35, 21),
    "order_delivered_customer_date": datetime(2018, 4, 17, 21, 34, 51),
    "order_estimated_delivery_date": datetime(2018, 3, 27, 0, 0, 0),
    "item_count": 1,
    "item_total": "59.99",
    "freight_total": "16.18",
    "payment_count": 1,
    "payment_total": "76.17",
    "payment_types": "credit_card",
}


def test_customer_b_is_overdue_before_delivery_without_future_dates():
    as_of = datetime(2018, 4, 1, 12, 0, 0)
    session = RetailSession(
        customer_unique_id=B_ORDER["customer_unique_id"],
        as_of=as_of,
    )
    visible = _visible_order_row(B_ORDER, session)
    assert visible is not None
    assert visible.visible_progress == "in_transit"
    assert visible.overdue_days == 5
    assert visible.order_delivered_customer_date is None
    assert visible.delivery_delay_days is None
    dumped = visible.model_dump()
    assert "source_order_status" not in dumped
    assert datetime(2018, 4, 17, 21, 34, 51) not in dumped.values()


def test_customer_b_delivery_is_visible_after_delivery_timestamp():
    as_of = datetime(2018, 4, 18, 0, 0, 0)
    assert visible_progress(B_ORDER, as_of) == "delivered"
    assert delivery_delay_days(B_ORDER, as_of) == 21
    assert overdue_days(B_ORDER, as_of) == 0


def test_review_content_waits_for_answer_timestamp():
    created = datetime(2018, 3, 29, 0, 0, 0)
    answered = datetime(2018, 3, 31, 8, 44, 15)
    assert created < datetime(2018, 3, 30, 12, 0, 0) < answered
    assert review_content_visible(answered, datetime(2018, 3, 30, 12, 0, 0)) is False
    assert review_content_visible(answered, datetime(2018, 4, 1, 12, 0, 0)) is True
    assert review_content_visible(None, datetime(2018, 4, 1, 12, 0, 0)) is False


def test_identical_visible_histories_ignore_future_delivery_outcomes():
    as_of = datetime(2018, 4, 1, 12, 0, 0)
    future_delivery = dict(B_ORDER)
    missing_delivery = {**B_ORDER, "order_delivered_customer_date": None}
    assert visible_progress(future_delivery, as_of) == visible_progress(missing_delivery, as_of)
    assert visible_progress(future_delivery, as_of) == "in_transit"
    session = RetailSession(customer_unique_id=B_ORDER["customer_unique_id"], as_of=as_of)
    visible_future = _visible_order_row(future_delivery, session)
    visible_missing = _visible_order_row(missing_delivery, session)
    assert visible_future is not None and visible_missing is not None
    assert visible_future.visible_progress == visible_missing.visible_progress
    assert visible_future.delivery_visible is False
    assert visible_missing.delivery_visible is False
    assert visible_future.chronology_flags == visible_missing.chronology_flags


def test_chronology_flags_ignore_future_delivery():
    as_of = datetime(2018, 4, 1, 12, 0, 0)
    future_inconsistent = {
        **B_ORDER,
        "order_delivered_customer_date": datetime(2018, 4, 17, 21, 34, 51),
        "order_delivered_carrier_date": datetime(2018, 4, 20, 0, 0, 0),
    }
    visible_inconsistent = {
        **B_ORDER,
        "order_delivered_customer_date": datetime(2018, 3, 1, 0, 0, 0),
    }
    assert chronology_flags(future_inconsistent, as_of) == []
    assert "delivered_before_purchase" in chronology_flags(
        visible_inconsistent, datetime(2018, 3, 5, 0, 0, 0)
    )


def test_missing_intermediate_dates_do_not_hide_a_conflict():
    as_of = datetime(2018, 4, 1, 12)
    row = dict(B_ORDER, order_approved_at=None, order_delivered_carrier_date=datetime(2018, 3, 1))
    assert chronology_flags(row, as_of) == ["carrier_before_purchase"]
    row = dict(
        B_ORDER,
        order_delivered_carrier_date=None,
        order_delivered_customer_date=datetime(2018, 3, 4, 9),
    )
    assert chronology_flags(row, as_of) == ["delivered_before_approval"]


def test_no_items_does_not_imply_a_free_order():
    session = RetailSession(
        customer_unique_id=B_ORDER["customer_unique_id"], as_of=datetime(2018, 4, 1)
    )
    order = _visible_order_row(dict(B_ORDER, item_count=0, item_total=0, freight_total=0), session)
    assert order and order.item_total is None and order.freight_total is None
    order = _visible_order_row(dict(B_ORDER, item_total=None, freight_total=0), session)
    assert order and order.item_total is None and order.freight_total == 0
