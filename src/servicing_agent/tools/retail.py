"""Customer-scoped retail retrieval tools.

Session identity and as-of time come from RetailSession. Order ownership is
enforced in SQL. Unauthorized and missing orders return the same unavailable result.
"""

from __future__ import annotations

from typing import Any

from servicing_agent.models.retail import (
    CustomerProfile,
    OrderItem,
    OrderReview,
    OrderSummary,
    PaymentSummary,
    RetailSession,
    UnavailableRecord,
)
from servicing_agent.services.snowflake import fetch_all, fetch_one
from servicing_agent.tools.replay import (
    chronology_flags,
    delivery_delay_days,
    overdue_days,
    review_content_visible,
    visible_progress,
    visible_timestamp,
)

UNAVAILABLE_ORDER = UnavailableRecord(record_type="order")
UNAVAILABLE_CUSTOMER = UnavailableRecord(record_type="customer")

# ORDER_SUMMARY coalesces missing sums to zero. Use the scoped item rows to
# distinguish a genuinely free item/shipment from a missing or partial total.
ORDER_QUERY = """
WITH scoped AS (
    SELECT ORDER_ID, CUSTOMER_UNIQUE_ID, CUSTOMER_CITY, CUSTOMER_STATE,
           ORDER_PURCHASE_TIMESTAMP, ORDER_APPROVED_AT, ORDER_DELIVERED_CARRIER_DATE,
           ORDER_DELIVERED_CUSTOMER_DATE, ORDER_ESTIMATED_DELIVERY_DATE,
           ITEM_COUNT, PAYMENT_COUNT, PAYMENT_TOTAL, PAYMENT_TYPES
    FROM RETAIL.ORDER_SUMMARY
    WHERE (%s IS NULL OR ORDER_ID = %s)
      AND CUSTOMER_UNIQUE_ID = %s AND ORDER_PURCHASE_TIMESTAMP <= %s
), items AS (
    SELECT I.ORDER_ID, COUNT(*) AS N,
           IFF(COUNT(I.PRICE) = COUNT(*), SUM(I.PRICE), NULL) AS PRICES,
           IFF(COUNT(I.FREIGHT_VALUE) = COUNT(*), SUM(I.FREIGHT_VALUE), NULL) AS FREIGHT,
           LISTAGG(DISTINCT COALESCE(I.PRODUCT_CATEGORY_NAME_ENGLISH, I.PRODUCT_CATEGORY_NAME),
                   ', ') AS CATEGORIES
    FROM RETAIL.ORDER_ITEM_DETAILS I
    JOIN scoped S ON S.ORDER_ID = I.ORDER_ID AND S.CUSTOMER_UNIQUE_ID = I.CUSTOMER_UNIQUE_ID
    GROUP BY I.ORDER_ID
)
SELECT S.*, I.CATEGORIES, IFF(S.ITEM_COUNT = I.N, I.PRICES, NULL) AS ITEM_TOTAL,
       IFF(S.ITEM_COUNT = I.N, I.FREIGHT, NULL) AS FREIGHT_TOTAL
FROM scoped S LEFT JOIN items I ON S.ORDER_ID = I.ORDER_ID
ORDER BY S.ORDER_PURCHASE_TIMESTAMP DESC, S.ORDER_ID DESC
"""


def _visible_order_row(row: dict[str, Any], session: RetailSession) -> OrderSummary | None:
    progress = visible_progress(row, session.as_of)
    purchase = visible_timestamp(row.get("order_purchase_timestamp"), session.as_of)
    if progress is None or purchase is None:
        return None
    delivered = visible_timestamp(row.get("order_delivered_customer_date"), session.as_of)
    return OrderSummary(
        order_id=row["order_id"],
        customer_unique_id=row["customer_unique_id"],
        customer_city=row.get("customer_city"),
        customer_state=row.get("customer_state"),
        visible_progress=progress,
        order_purchase_timestamp=purchase,
        order_approved_at=visible_timestamp(row.get("order_approved_at"), session.as_of),
        order_delivered_carrier_date=visible_timestamp(
            row.get("order_delivered_carrier_date"), session.as_of
        ),
        order_delivered_customer_date=delivered,
        order_estimated_delivery_date=row.get("order_estimated_delivery_date"),
        delivery_visible=delivered is not None,
        overdue_days=overdue_days(row, session.as_of),
        delivery_delay_days=delivery_delay_days(row, session.as_of),
        chronology_flags=chronology_flags(row, session.as_of),
        item_count=int(row.get("item_count") or 0),
        item_total=row.get("item_total") if row.get("item_count") else None,
        freight_total=row.get("freight_total") if row.get("item_count") else None,
        categories=row.get("categories") or None,
        payment_count=row.get("payment_count"),
        payment_total=row.get("payment_total"),
        payment_types=row.get("payment_types"),
    )


def _owned_visible_order(conn: Any, session: RetailSession, order_id: str) -> dict[str, Any] | None:
    return fetch_one(
        conn,
        """
        SELECT ORDER_ID
        FROM RETAIL.ORDER_SUMMARY
        WHERE ORDER_ID = %s
          AND CUSTOMER_UNIQUE_ID = %s
          AND ORDER_PURCHASE_TIMESTAMP <= %s
        """,
        (order_id, session.customer_unique_id, session.as_of),
    )


def get_customer_profile(conn: Any, session: RetailSession) -> CustomerProfile | UnavailableRecord:
    rows = fetch_all(
        conn,
        """
        SELECT CUSTOMER_CITY, CUSTOMER_STATE, CUSTOMER_ZIP_CODE_PREFIX, ORDER_PURCHASE_TIMESTAMP
        FROM RETAIL.ORDER_SUMMARY
        WHERE CUSTOMER_UNIQUE_ID = %s
          AND ORDER_PURCHASE_TIMESTAMP <= %s
        ORDER BY ORDER_PURCHASE_TIMESTAMP DESC, ORDER_ID DESC
        """,
        (session.customer_unique_id, session.as_of),
    )
    if not rows:
        return UNAVAILABLE_CUSTOMER
    latest = rows[0]
    purchases = [row["order_purchase_timestamp"] for row in rows]
    return CustomerProfile(
        customer_unique_id=session.customer_unique_id,
        customer_city=latest.get("customer_city"),
        customer_state=latest.get("customer_state"),
        customer_zip_code_prefix=latest.get("customer_zip_code_prefix"),
        visible_order_count=len(rows),
        first_visible_purchase=min(purchases),
        last_visible_purchase=max(purchases),
        as_of=session.as_of,
    )


def list_customer_orders(conn: Any, session: RetailSession) -> list[OrderSummary]:
    rows = fetch_all(
        conn,
        ORDER_QUERY,
        (None, None, session.customer_unique_id, session.as_of),
    )
    orders: list[OrderSummary] = []
    for row in rows:
        visible = _visible_order_row(row, session)
        if visible is not None:
            orders.append(visible)
    return orders


def get_order_details(
    conn: Any, session: RetailSession, order_id: str
) -> OrderSummary | UnavailableRecord:
    if not order_id:
        return UNAVAILABLE_ORDER
    row = fetch_one(
        conn, ORDER_QUERY, (order_id, order_id, session.customer_unique_id, session.as_of)
    )
    if row is None:
        return UNAVAILABLE_ORDER
    visible = _visible_order_row(row, session)
    return visible if visible is not None else UNAVAILABLE_ORDER


def get_order_items(
    conn: Any, session: RetailSession, order_id: str
) -> list[OrderItem] | UnavailableRecord:
    if _owned_visible_order(conn, session, order_id) is None:
        return UNAVAILABLE_ORDER
    rows = fetch_all(
        conn,
        """
        SELECT ORDER_ID, ORDER_ITEM_ID, PRODUCT_ID, SELLER_ID, SHIPPING_LIMIT_DATE,
               PRICE, FREIGHT_VALUE, PRODUCT_CATEGORY_NAME, PRODUCT_CATEGORY_NAME_ENGLISH,
               PRODUCT_WEIGHT_G, PRODUCT_LENGTH_CM, PRODUCT_HEIGHT_CM, PRODUCT_WIDTH_CM,
               PRODUCT_PHOTOS_QTY, DATA_ORIGIN
        FROM RETAIL.ORDER_ITEM_DETAILS
        WHERE ORDER_ID = %s
          AND CUSTOMER_UNIQUE_ID = %s
          AND ORDER_PURCHASE_TIMESTAMP <= %s
        ORDER BY ORDER_ITEM_ID
        """,
        (order_id, session.customer_unique_id, session.as_of),
    )
    items: list[OrderItem] = []
    for row in rows:
        items.append(
            OrderItem(
                order_id=row["order_id"],
                order_item_id=int(row["order_item_id"]),
                product_id=row["product_id"],
                seller_id=row["seller_id"],
                shipping_limit_date=visible_timestamp(
                    row.get("shipping_limit_date"), session.as_of
                ),
                price=row["price"],
                freight_value=row["freight_value"],
                product_category_name=row.get("product_category_name"),
                product_category_name_english=row.get("product_category_name_english"),
                product_weight_g=row.get("product_weight_g"),
                product_length_cm=row.get("product_length_cm"),
                product_height_cm=row.get("product_height_cm"),
                product_width_cm=row.get("product_width_cm"),
                product_photos_qty=row.get("product_photos_qty"),
                data_origin=row.get("data_origin") or "OLIST",
            )
        )
    return items


def get_payment_summary(
    conn: Any, session: RetailSession, order_id: str
) -> PaymentSummary | UnavailableRecord:
    if _owned_visible_order(conn, session, order_id) is None:
        return UNAVAILABLE_ORDER
    row = fetch_one(
        conn,
        """
        SELECT P.ORDER_ID, P.PAYMENT_COUNT, P.PAYMENT_TOTAL, P.PAYMENT_TYPES, P.DATA_ORIGIN
        FROM RETAIL.PAYMENT_SUMMARY P
        JOIN RETAIL.ORDER_SUMMARY O
          ON O.ORDER_ID = P.ORDER_ID
        WHERE P.ORDER_ID = %s
          AND O.CUSTOMER_UNIQUE_ID = %s
          AND O.ORDER_PURCHASE_TIMESTAMP <= %s
        """,
        (order_id, session.customer_unique_id, session.as_of),
    )
    if row is None:
        return UNAVAILABLE_ORDER
    return PaymentSummary.model_validate(row)


def get_order_reviews(
    conn: Any, session: RetailSession, order_id: str | None = None
) -> list[OrderReview] | UnavailableRecord:
    if order_id is not None and _owned_visible_order(conn, session, order_id) is None:
        return UNAVAILABLE_ORDER
    rows = fetch_all(
        conn,
        """
        SELECT R.REVIEW_ID, R.ORDER_ID, R.REVIEW_SCORE, R.REVIEW_COMMENT_TITLE,
               R.REVIEW_COMMENT_MESSAGE, R.REVIEW_CREATION_DATE, R.REVIEW_ANSWER_TIMESTAMP,
               R.HAS_NONBLANK_COMMENT, R.DATA_ORIGIN
        FROM RETAIL.ORDER_REVIEWS R
        JOIN RETAIL.ORDER_SUMMARY O
          ON O.ORDER_ID = R.ORDER_ID
        WHERE O.CUSTOMER_UNIQUE_ID = %s
          AND O.ORDER_PURCHASE_TIMESTAMP <= %s
          AND (%s IS NULL OR R.ORDER_ID = %s)
        ORDER BY R.REVIEW_ANSWER_TIMESTAMP, R.REVIEW_ID
        """,
        (session.customer_unique_id, session.as_of, order_id, order_id),
    )
    reviews: list[OrderReview] = []
    for row in rows:
        if not review_content_visible(row.get("review_answer_timestamp"), session.as_of):
            continue
        reviews.append(OrderReview.model_validate(row))
    return reviews
