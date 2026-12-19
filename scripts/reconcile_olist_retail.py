"""Reconcile published retail tables against the verified Olist profile.

Read-only after setup. Does not load or replace data.
"""

from __future__ import annotations

import argparse
import json
from typing import Any

import snowflake.connector

from retail_olist import (
    DATABASE,
    DEMO_CUSTOMERS,
    DEMO_ORDERS,
    FORBIDDEN_RUNTIME_ROLES,
    LOAD_TABLES,
    WAREHOUSE,
)
from validate_olist import REFERENCE_COUNTS


def fetch_all(cur: snowflake.connector.cursor.SnowflakeCursor, sql: str) -> list[tuple[Any, ...]]:
    cur.execute(sql)
    return list(cur.fetchall())


def fetch_one(cur: snowflake.connector.cursor.SnowflakeCursor, sql: str) -> tuple[Any, ...]:
    rows = fetch_all(cur, sql)
    if not rows:
        raise SystemExit(f"Reconciliation query returned no rows: {sql}")
    return rows[0]


def require_session(cur: snowflake.connector.cursor.SnowflakeCursor, reviewed_setup: bool) -> str:
    cur.execute("SELECT CURRENT_ROLE()")
    row = cur.fetchone()
    if not row:
        raise SystemExit("Could not read CURRENT_ROLE() for the setup session.")
    role = str(row[0])
    if role in FORBIDDEN_RUNTIME_ROLES:
        raise SystemExit(f"Retail reconciliation should not run as {role} during setup review.")
    if role == "ACCOUNTADMIN" and not reviewed_setup:
        raise SystemExit(
            "ACCOUNTADMIN reconciliation requires --reviewed-setup after manual review."
        )
    cur.execute("USE SECONDARY ROLES NONE")
    cur.execute(f"USE WAREHOUSE {WAREHOUSE}")
    cur.execute(f"USE DATABASE {DATABASE}")
    return role


def reconcile(cur: snowflake.connector.cursor.SnowflakeCursor) -> dict[str, Any]:
    failures: list[str] = []
    counts: dict[str, int] = {}
    for spec in LOAD_TABLES:
        table = spec["published"]
        count = int(fetch_one(cur, f"SELECT COUNT(*) FROM RAW_RETAIL.{table}")[0])
        counts[table] = count
        if count != spec["expected_rows"]:
            failures.append(f"{table} count {count} != {spec['expected_rows']}")

    distinct_customers = int(
        fetch_one(cur, "SELECT COUNT(DISTINCT CUSTOMER_UNIQUE_ID) FROM RAW_RETAIL.CUSTOMERS")[0]
    )
    counts["DISTINCT_CUSTOMER_UNIQUE_ID"] = distinct_customers
    if distinct_customers != REFERENCE_COUNTS["distinct_customer_unique_id"]:
        failures.append(
            "distinct customer_unique_id "
            f"{distinct_customers} != {REFERENCE_COUNTS['distinct_customer_unique_id']}"
        )

    orphans = fetch_one(
        cur,
        """
        SELECT
          (SELECT COUNT(*) FROM RAW_RETAIL.ORDERS O
             LEFT JOIN RAW_RETAIL.CUSTOMERS C ON C.CUSTOMER_ID = O.CUSTOMER_ID
             WHERE C.CUSTOMER_ID IS NULL),
          (SELECT COUNT(*) FROM RAW_RETAIL.ORDER_ITEMS I
             LEFT JOIN RAW_RETAIL.ORDERS O ON O.ORDER_ID = I.ORDER_ID
             WHERE O.ORDER_ID IS NULL),
          (SELECT COUNT(*) FROM RAW_RETAIL.ORDER_ITEMS I
             LEFT JOIN RAW_RETAIL.PRODUCTS P ON P.PRODUCT_ID = I.PRODUCT_ID
             WHERE P.PRODUCT_ID IS NULL),
          (SELECT COUNT(*) FROM RAW_RETAIL.ORDER_ITEMS I
             LEFT JOIN RAW_RETAIL.SELLERS S ON S.SELLER_ID = I.SELLER_ID
             WHERE S.SELLER_ID IS NULL),
          (SELECT COUNT(*) FROM RAW_RETAIL.ORDER_PAYMENTS P
             LEFT JOIN RAW_RETAIL.ORDERS O ON O.ORDER_ID = P.ORDER_ID
             WHERE O.ORDER_ID IS NULL),
          (SELECT COUNT(*) FROM RAW_RETAIL.ORDER_REVIEWS R
             LEFT JOIN RAW_RETAIL.ORDERS O ON O.ORDER_ID = R.ORDER_ID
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
            failures.append(f"{name}={value}")

    review_dupes = fetch_one(
        cur,
        """
        SELECT
          COUNT(*) - COUNT(DISTINCT REVIEW_ID),
          COUNT(DISTINCT IFF(REVIEW_ID_COUNT > 1, REVIEW_ID, NULL))
        FROM (
          SELECT REVIEW_ID, COUNT(*) AS REVIEW_ID_COUNT
          FROM RAW_RETAIL.ORDER_REVIEWS
          GROUP BY REVIEW_ID
        )
        """,
    )
    excess_review_rows = int(review_dupes[0])
    repeated_review_ids = int(review_dupes[1])
    if excess_review_rows != 814 or repeated_review_ids != 789:
        failures.append(
            "review_id duplicates "
            f"excess_rows={excess_review_rows} repeated_ids={repeated_review_ids}"
        )

    delay = fetch_one(
        cur,
        """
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
        FROM RAW_RETAIL.ORDERS
        WHERE ORDER_STATUS = 'delivered'
        """,
    )
    delivered, usable, ontime, late = (int(value) for value in delay)
    if delivered != REFERENCE_COUNTS["delivered"]:
        failures.append(f"delivered {delivered} != {REFERENCE_COUNTS['delivered']}")
    if usable != REFERENCE_COUNTS["usable_paired_dates"]:
        failures.append(
            f"usable_paired_dates {usable} != {REFERENCE_COUNTS['usable_paired_dates']}"
        )
    if ontime != REFERENCE_COUNTS["ontime"] or late != REFERENCE_COUNTS["late"]:
        failures.append(f"ontime/late {ontime}/{late}")

    scores = fetch_one(
        cur,
        """
        WITH ORDER_SCORES AS (
          SELECT ORDER_ID, AVG(REVIEW_SCORE) AS AVG_SCORE
          FROM RAW_RETAIL.ORDER_REVIEWS
          GROUP BY ORDER_ID
        )
        SELECT
          COUNT_IF(O.ORDER_DELIVERED_CUSTOMER_DATE::DATE <= O.ORDER_ESTIMATED_DELIVERY_DATE::DATE),
          COUNT_IF(O.ORDER_DELIVERED_CUSTOMER_DATE::DATE > O.ORDER_ESTIMATED_DELIVERY_DATE::DATE),
          ROUND(AVG(IFF(
            O.ORDER_DELIVERED_CUSTOMER_DATE::DATE <= O.ORDER_ESTIMATED_DELIVERY_DATE::DATE,
            S.AVG_SCORE, NULL
          )), 2),
          ROUND(AVG(IFF(
            O.ORDER_DELIVERED_CUSTOMER_DATE::DATE > O.ORDER_ESTIMATED_DELIVERY_DATE::DATE,
            S.AVG_SCORE, NULL
          )), 2)
        FROM RAW_RETAIL.ORDERS O
        JOIN ORDER_SCORES S ON S.ORDER_ID = O.ORDER_ID
        WHERE O.ORDER_STATUS = 'delivered'
          AND O.ORDER_DELIVERED_CUSTOMER_DATE IS NOT NULL
          AND O.ORDER_ESTIMATED_DELIVERY_DATE IS NOT NULL
        """,
    )
    scored_ontime, scored_late = int(scores[0]), int(scores[1])
    mean_ontime, mean_late = float(scores[2]), float(scores[3])
    if (
        scored_ontime != REFERENCE_COUNTS["scored_ontime"]
        or scored_late != REFERENCE_COUNTS["scored_late"]
    ):
        failures.append(f"scored_ontime/late {scored_ontime}/{scored_late}")
    if (
        mean_ontime != REFERENCE_COUNTS["mean_score_ontime"]
        or mean_late != REFERENCE_COUNTS["mean_score_late"]
    ):
        failures.append(f"mean scores {mean_ontime}/{mean_late}")

    nonblank_comments = int(
        fetch_one(
            cur,
            """
            SELECT COUNT(*)
            FROM RAW_RETAIL.ORDER_REVIEWS
            WHERE NULLIF(TRIM(REVIEW_COMMENT_MESSAGE), '') IS NOT NULL
            """,
        )[0]
    )
    if nonblank_comments != REFERENCE_COUNTS["nonblank_review_comments"]:
        failures.append(
            f"nonblank_review_comments {nonblank_comments} != "
            f"{REFERENCE_COUNTS['nonblank_review_comments']}"
        )

    fanout = fetch_one(
        cur,
        """
        SELECT
          (SELECT COUNT(*) FROM RAW_RETAIL.ORDER_ITEMS),
          (SELECT COUNT(*) FROM RAW_RETAIL.ORDER_ITEMS I
             JOIN RAW_RETAIL.ORDER_PAYMENTS P ON P.ORDER_ID = I.ORDER_ID),
          (SELECT COUNT(*) FROM RETAIL.PAYMENT_SUMMARY),
          (SELECT COUNT(*) FROM RETAIL.ORDER_SUMMARY)
        """,
    )
    item_rows, naive_join_rows, payment_summary_rows, order_summary_rows = (
        int(value) for value in fanout
    )
    if naive_join_rows <= item_rows:
        failures.append("naive item-payment join did not fan out")
    if payment_summary_rows != 99440:
        failures.append(f"payment_summary_rows {payment_summary_rows} != 99440")
    if order_summary_rows != REFERENCE_COUNTS["orders"]:
        failures.append(f"order_summary_rows {order_summary_rows} != {REFERENCE_COUNTS['orders']}")

    telecom = fetch_all(
        cur,
        """
        SELECT TABLE_NAME
        FROM SERVICING_POC_DB.INFORMATION_SCHEMA.TABLES
        WHERE TABLE_SCHEMA = 'CORE'
        """,
    )
    telecom_tables = {row[0] for row in telecom}
    for required in ("CUSTOMERS", "TICKETS", "PRODUCTS"):
        if required not in telecom_tables:
            failures.append(f"telecom CORE.{required} is missing")

    demo: dict[str, Any] = {}
    for label, unique_id in DEMO_CUSTOMERS.items():
        row = fetch_one(
            cur,
            (
                "SELECT ORDER_COUNT, CUSTOMER_ID_COUNT FROM RETAIL.CUSTOMER_PROFILE "
                f"WHERE CUSTOMER_UNIQUE_ID = '{unique_id}'"
            ),
        )
        demo[label] = {"customer_unique_id": unique_id, "order_count": int(row[0])}

    expected_orders = {"A": 17, "B": 1, "C": 3, "D": 1, "E": 1, "F": 1}
    for label, expected in expected_orders.items():
        if demo[label]["order_count"] != expected:
            failures.append(f"demo customer {label} order_count {demo[label]['order_count']}")

    b = fetch_one(
        cur,
        (
            "SELECT CUSTOMER_UNIQUE_ID, DELIVERY_DELAY_DAYS, FIRST_REVIEW_CREATION_DATE, "
            "ORDER_DELIVERED_CUSTOMER_DATE FROM RETAIL.ORDER_SUMMARY "
            f"WHERE ORDER_ID = '{DEMO_ORDERS['B']}'"
        ),
    )
    if b[0] != DEMO_CUSTOMERS["B"] or int(b[1]) != 21:
        failures.append("demo customer B delay check failed")
    if str(b[2]) >= str(b[3]):
        failures.append("demo customer B review should precede delivery")

    c = fetch_one(
        cur,
        (
            "SELECT CUSTOMER_UNIQUE_ID, ITEM_COUNT FROM RETAIL.ORDER_SUMMARY "
            f"WHERE ORDER_ID = '{DEMO_ORDERS['C']}'"
        ),
    )
    if c[0] != DEMO_CUSTOMERS["C"] or int(c[1]) != 3:
        failures.append("demo customer C item check failed")

    d = fetch_one(
        cur,
        (
            "SELECT CUSTOMER_UNIQUE_ID, PAYMENT_COUNT, PAYMENT_TYPES FROM RETAIL.ORDER_SUMMARY "
            f"WHERE ORDER_ID = '{DEMO_ORDERS['D']}'"
        ),
    )
    if d[0] != DEMO_CUSTOMERS["D"] or int(d[1]) != 2:
        failures.append("demo customer D payment check failed")

    e = fetch_one(
        cur,
        (
            "SELECT CUSTOMER_UNIQUE_ID, MIN_REVIEW_SCORE FROM RETAIL.ORDER_SUMMARY "
            f"WHERE ORDER_ID = '{DEMO_ORDERS['E']}'"
        ),
    )
    if e[0] != DEMO_CUSTOMERS["E"] or int(e[1]) != 1:
        failures.append("demo customer E review check failed")

    f_row = fetch_one(
        cur,
        (
            "SELECT CUSTOMER_UNIQUE_ID, ORDER_STATUS, ORDER_DELIVERED_CUSTOMER_DATE "
            "FROM RETAIL.ORDER_SUMMARY "
            f"WHERE ORDER_ID = '{DEMO_ORDERS['F']}'"
        ),
    )
    if f_row[0] != DEMO_CUSTOMERS["F"] or f_row[1] != "delivered" or f_row[2] is not None:
        failures.append("demo customer F missing delivery timestamp check failed")

    isolation = int(
        fetch_one(
            cur,
            (
                "SELECT COUNT(*) FROM RETAIL.ORDER_SUMMARY "
                f"WHERE ORDER_ID = '{DEMO_ORDERS['B']}' "
                f"AND CUSTOMER_UNIQUE_ID = '{DEMO_CUSTOMERS['A']}'"
            ),
        )[0]
    )
    if isolation:
        failures.append("customer A unexpectedly owns customer B order")

    return {
        "ok": not failures,
        "failures": failures,
        "counts": counts,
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
        "reviews": {
            "nonblank_review_comments": nonblank_comments,
            "scored_ontime": scored_ontime,
            "scored_late": scored_late,
            "mean_score_ontime": mean_ontime,
            "mean_score_late": mean_late,
        },
        "fanout": {
            "item_rows": item_rows,
            "naive_item_payment_rows": naive_join_rows,
            "payment_summary_rows": payment_summary_rows,
            "order_summary_rows": order_summary_rows,
        },
        "demo_customers": demo,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--connection", required=True)
    parser.add_argument("--reviewed-setup", action="store_true")
    args = parser.parse_args()
    conn = snowflake.connector.connect(connection_name=args.connection)
    try:
        with conn.cursor() as cur:
            role = require_session(cur, args.reviewed_setup)
            report = reconcile(cur)
        report["role"] = role
        print(json.dumps(report, indent=2, default=str))
        if not report["ok"]:
            raise SystemExit(1)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
