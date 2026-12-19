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
    WAREHOUSE,
)
from validate_olist import REFERENCE_COUNTS
from validate_retail_tables import NONBLANK_COMMENT_PREDICATE, validate_retail_tables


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
    table_report = validate_retail_tables(cur)
    failures: list[str] = list(table_report["failures"])
    counts = table_report["counts"]
    orphan_counts = table_report["orphans"]
    excess_review_rows = table_report["review_duplicates"]["excess_duplicate_rows"]
    repeated_review_ids = table_report["review_duplicates"]["distinct_repeated_review_ids"]
    delivered = table_report["delivery"]["delivered"]
    usable = table_report["delivery"]["usable_paired_dates"]
    ontime = table_report["delivery"]["ontime"]
    late = table_report["delivery"]["late"]
    nonblank_comments = table_report["aggregates"]["nonblank_review_comments"]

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

    view_nonblank = int(
        fetch_one(
            cur,
            f"SELECT COUNT(*) FROM RETAIL.ORDER_REVIEWS WHERE {NONBLANK_COMMENT_PREDICATE}",
        )[0]
    )
    if view_nonblank != REFERENCE_COUNTS["nonblank_review_comments"]:
        failures.append(
            f"view nonblank_review_comments {view_nonblank} != "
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
            (f"SELECT COUNT(*) FROM RETAIL.ORDER_SUMMARY WHERE CUSTOMER_UNIQUE_ID = '{unique_id}'"),
        )
        demo[label] = {"customer_unique_id": unique_id, "order_count": int(row[0])}

    expected_orders = {"A": 17, "B": 1, "C": 3, "D": 1, "E": 1, "F": 1}
    for label, expected in expected_orders.items():
        if demo[label]["order_count"] != expected:
            failures.append(f"demo customer {label} order_count {demo[label]['order_count']}")

    b = fetch_one(
        cur,
        (
            "SELECT CUSTOMER_UNIQUE_ID, DELIVERY_DELAY_DAYS, ORDER_DELIVERED_CUSTOMER_DATE "
            "FROM RETAIL.ORDER_SUMMARY "
            f"WHERE ORDER_ID = '{DEMO_ORDERS['B']}'"
        ),
    )
    b_review = fetch_one(
        cur,
        (
            "SELECT MIN(REVIEW_CREATION_DATE) FROM RETAIL.ORDER_REVIEWS "
            f"WHERE ORDER_ID = '{DEMO_ORDERS['B']}'"
        ),
    )
    if b[0] != DEMO_CUSTOMERS["B"] or int(b[1]) != 21:
        failures.append("demo customer B delay check failed")
    if str(b_review[0]) >= str(b[2]):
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
            "SELECT MIN(REVIEW_SCORE) FROM RETAIL.ORDER_REVIEWS "
            f"WHERE ORDER_ID = '{DEMO_ORDERS['E']}'"
        ),
    )
    e_owner = fetch_one(
        cur,
        (
            "SELECT CUSTOMER_UNIQUE_ID FROM RETAIL.ORDER_SUMMARY "
            f"WHERE ORDER_ID = '{DEMO_ORDERS['E']}'"
        ),
    )
    if e_owner[0] != DEMO_CUSTOMERS["E"] or int(e[0]) != 1:
        failures.append("demo customer E review check failed")

    f_row = fetch_one(
        cur,
        (
            "SELECT CUSTOMER_UNIQUE_ID, SOURCE_ORDER_STATUS, ORDER_DELIVERED_CUSTOMER_DATE "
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
