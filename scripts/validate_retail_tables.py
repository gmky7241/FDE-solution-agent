"""Validate RAW_RETAIL published or staging tables before or after publication."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from retail_olist import LOAD_TABLES, RAW_SCHEMA
from validate_olist import REFERENCE_COUNTS

NONBLANK_COMMENT_PREDICATE = (
    "NULLIF(TRIM(REVIEW_COMMENT_MESSAGE, ' ' || CHAR(9) || CHAR(10) || CHAR(13)), '') IS NOT NULL"
)


def table_name(base: str, suffix: str = "") -> str:
    return f"{RAW_SCHEMA}.{base}{suffix}"


def as_money(value: object) -> str:
    return str(Decimal(str(value)).quantize(Decimal("0.01")))


def fetch_one(cur: Any, sql: str) -> tuple[Any, ...]:
    cur.execute(sql)
    row = cur.fetchone()
    if not row:
        raise SystemExit(f"Validation query returned no rows: {sql}")
    return tuple(row)


def validate_retail_tables(cur: Any, suffix: str = "") -> dict[str, Any]:
    failures: list[str] = []
    counts: dict[str, int] = {}
    for spec in LOAD_TABLES:
        table = spec["published"]
        count = int(fetch_one(cur, f"SELECT COUNT(*) FROM {table_name(table, suffix)}")[0])
        counts[table] = count
        if count != spec["expected_rows"]:
            failures.append(f"{table}{suffix} count {count} != {spec['expected_rows']}")

    distinct_customers = int(
        fetch_one(
            cur,
            f"SELECT COUNT(DISTINCT CUSTOMER_UNIQUE_ID) FROM {table_name('CUSTOMERS', suffix)}",
        )[0]
    )
    counts["DISTINCT_CUSTOMER_UNIQUE_ID"] = distinct_customers
    if distinct_customers != REFERENCE_COUNTS["distinct_customer_unique_id"]:
        failures.append(
            "distinct customer_unique_id "
            f"{distinct_customers} != {REFERENCE_COUNTS['distinct_customer_unique_id']}"
        )

    unique_checks = {
        "customer_id": (
            f"SELECT COUNT(*) - COUNT(DISTINCT CUSTOMER_ID) FROM {table_name('CUSTOMERS', suffix)}"
        ),
        "order_id": f"SELECT COUNT(*) - COUNT(DISTINCT ORDER_ID) FROM {table_name('ORDERS', suffix)}",
        "product_id": (
            f"SELECT COUNT(*) - COUNT(DISTINCT PRODUCT_ID) FROM {table_name('PRODUCTS', suffix)}"
        ),
        "seller_id": (
            f"SELECT COUNT(*) - COUNT(DISTINCT SELLER_ID) FROM {table_name('SELLERS', suffix)}"
        ),
        "category_name": (
            "SELECT COUNT(*) - COUNT(DISTINCT PRODUCT_CATEGORY_NAME) "
            f"FROM {table_name('CATEGORY_TRANSLATIONS', suffix)}"
        ),
        "order_item_key": (
            "SELECT COUNT(*) - COUNT(DISTINCT ORDER_ID || '|' || ORDER_ITEM_ID) "
            f"FROM {table_name('ORDER_ITEMS', suffix)}"
        ),
        "order_payment_key": (
            "SELECT COUNT(*) - COUNT(DISTINCT ORDER_ID || '|' || PAYMENT_SEQUENTIAL) "
            f"FROM {table_name('ORDER_PAYMENTS', suffix)}"
        ),
    }
    duplicates = {name: int(fetch_one(cur, sql)[0]) for name, sql in unique_checks.items()}
    for name, value in duplicates.items():
        if value:
            failures.append(f"duplicate {name}{suffix}={value}")

    customers = table_name("CUSTOMERS", suffix)
    orders = table_name("ORDERS", suffix)
    items = table_name("ORDER_ITEMS", suffix)
    payments = table_name("ORDER_PAYMENTS", suffix)
    reviews = table_name("ORDER_REVIEWS", suffix)
    products = table_name("PRODUCTS", suffix)
    sellers = table_name("SELLERS", suffix)
    orphans = fetch_one(
        cur,
        f"""
        SELECT
          (SELECT COUNT(*) FROM {orders} O
             LEFT JOIN {customers} C ON C.CUSTOMER_ID = O.CUSTOMER_ID
             WHERE C.CUSTOMER_ID IS NULL),
          (SELECT COUNT(*) FROM {items} I
             LEFT JOIN {orders} O ON O.ORDER_ID = I.ORDER_ID
             WHERE O.ORDER_ID IS NULL),
          (SELECT COUNT(*) FROM {items} I
             LEFT JOIN {products} P ON P.PRODUCT_ID = I.PRODUCT_ID
             WHERE P.PRODUCT_ID IS NULL),
          (SELECT COUNT(*) FROM {items} I
             LEFT JOIN {sellers} S ON S.SELLER_ID = I.SELLER_ID
             WHERE S.SELLER_ID IS NULL),
          (SELECT COUNT(*) FROM {payments} P
             LEFT JOIN {orders} O ON O.ORDER_ID = P.ORDER_ID
             WHERE O.ORDER_ID IS NULL),
          (SELECT COUNT(*) FROM {reviews} R
             LEFT JOIN {orders} O ON O.ORDER_ID = R.ORDER_ID
             WHERE O.ORDER_ID IS NULL)
        """,
    )
    orphan_names = (
        "orders_missing_customer",
        "items_missing_order",
        "items_missing_product",
        "items_missing_seller",
        "payments_missing_order",
        "reviews_missing_order",
    )
    orphan_counts = {name: int(value) for name, value in zip(orphan_names, orphans, strict=True)}
    for name, value in orphan_counts.items():
        if value:
            failures.append(f"{name}{suffix}={value}")

    review_dupes = fetch_one(
        cur,
        f"""
        SELECT
          COUNT(*) - COUNT(DISTINCT REVIEW_ID),
          COUNT(DISTINCT IFF(REVIEW_ID_COUNT > 1, REVIEW_ID, NULL))
        FROM (
          SELECT REVIEW_ID, COUNT(*) AS REVIEW_ID_COUNT
          FROM {reviews}
          GROUP BY REVIEW_ID
        )
        """,
    )
    excess_review_rows = int(review_dupes[0])
    repeated_review_ids = int(review_dupes[1])
    if excess_review_rows != 814 or repeated_review_ids != 789:
        failures.append(
            f"review_id duplicates{suffix} "
            f"excess_rows={excess_review_rows} repeated_ids={repeated_review_ids}"
        )

    delay = fetch_one(
        cur,
        f"""
        SELECT
          COUNT(*),
          COUNT_IF(
            ORDER_DELIVERED_CUSTOMER_DATE IS NOT NULL
            AND ORDER_ESTIMATED_DELIVERY_DATE IS NOT NULL
          ),
          COUNT_IF(
            ORDER_DELIVERED_CUSTOMER_DATE IS NOT NULL
            AND ORDER_ESTIMATED_DELIVERY_DATE IS NOT NULL
            AND ORDER_DELIVERED_CUSTOMER_DATE::DATE <= ORDER_ESTIMATED_DELIVERY_DATE::DATE
          ),
          COUNT_IF(
            ORDER_DELIVERED_CUSTOMER_DATE IS NOT NULL
            AND ORDER_ESTIMATED_DELIVERY_DATE IS NOT NULL
            AND ORDER_DELIVERED_CUSTOMER_DATE::DATE > ORDER_ESTIMATED_DELIVERY_DATE::DATE
          )
        FROM {orders}
        WHERE ORDER_STATUS = 'delivered'
        """,
    )
    delivered, usable, ontime, late = (int(value) for value in delay)
    if delivered != REFERENCE_COUNTS["delivered"]:
        failures.append(f"delivered{suffix} {delivered} != {REFERENCE_COUNTS['delivered']}")
    if usable != REFERENCE_COUNTS["usable_paired_dates"]:
        failures.append(
            f"usable_paired_dates{suffix} {usable} != {REFERENCE_COUNTS['usable_paired_dates']}"
        )
    if ontime != REFERENCE_COUNTS["ontime"] or late != REFERENCE_COUNTS["late"]:
        failures.append(f"ontime/late{suffix} {ontime}/{late}")

    payment_total = fetch_one(cur, f"SELECT ROUND(SUM(PAYMENT_VALUE), 2) FROM {payments}")[0]
    item_total = fetch_one(cur, f"SELECT ROUND(SUM(PRICE), 2) FROM {items}")[0]
    freight_total = fetch_one(cur, f"SELECT ROUND(SUM(FREIGHT_VALUE), 2) FROM {items}")[0]
    if as_money(payment_total) != "16008872.12":
        failures.append(f"payment_total{suffix} {payment_total} != 16008872.12")
    if as_money(item_total) != "13591643.70":
        failures.append(f"item_price_total{suffix} {item_total} != 13591643.70")
    if as_money(freight_total) != "2251909.54":
        failures.append(f"freight_total{suffix} {freight_total} != 2251909.54")
    nonblank_comments = int(
        fetch_one(
            cur,
            f"SELECT COUNT(*) FROM {reviews} WHERE {NONBLANK_COMMENT_PREDICATE}",
        )[0]
    )
    if nonblank_comments != REFERENCE_COUNTS["nonblank_review_comments"]:
        failures.append(
            f"nonblank_review_comments{suffix} {nonblank_comments} != "
            f"{REFERENCE_COUNTS['nonblank_review_comments']}"
        )

    return {
        "ok": not failures,
        "failures": failures,
        "suffix": suffix,
        "counts": counts,
        "duplicates": duplicates,
        "orphans": orphan_counts,
        "review_duplicates": {
            "excess_duplicate_rows": excess_review_rows,
            "distinct_repeated_review_ids": repeated_review_ids,
        },
        "delivery": {
            "delivered": delivered,
            "usable_paired_dates": usable,
            "ontime": ontime,
            "late": late,
        },
        "aggregates": {
            "payment_total": payment_total,
            "item_price_total": item_total,
            "freight_total": freight_total,
            "nonblank_review_comments": nonblank_comments,
        },
    }
