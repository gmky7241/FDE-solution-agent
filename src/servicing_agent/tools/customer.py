"""Customer-scoped account tools. Every private query binds the session customer."""

from __future__ import annotations

from typing import Any

from servicing_agent.config import ALLOWED_CUSTOMER_IDS
from servicing_agent.models.customer import CustomerAccount
from servicing_agent.services.snowflake import fetch_all, fetch_one


def assert_session_customer(customer_id: str) -> str:
    if customer_id not in ALLOWED_CUSTOMER_IDS:
        raise ValueError("Unknown session customer.")
    return customer_id


def list_customers(conn: Any) -> list[dict[str, Any]]:
    return fetch_all(
        conn,
        """
        SELECT CUSTOMER_ID, DISPLAY_NAME, PLAN_NAME, ACCOUNT_STATUS
        FROM CORE.CUSTOMERS
        ORDER BY CUSTOMER_ID
        """,
    )


def lookup_account(conn: Any, customer_id: str) -> dict[str, Any] | None:
    customer_id = assert_session_customer(customer_id)
    row = fetch_one(
        conn,
        """
        SELECT CUSTOMER_ID, DISPLAY_NAME, PLAN_ID, PLAN_NAME, ACCOUNT_STATUS,
               REGION, TENURE_MONTHS, DATA_ORIGIN
        FROM CORE.CUSTOMERS
        WHERE CUSTOMER_ID = %s
        """,
        (customer_id,),
    )
    return CustomerAccount.model_validate(row).model_dump() if row else None


def lookup_activity(conn: Any, customer_id: str) -> list[dict[str, Any]]:
    customer_id = assert_session_customer(customer_id)
    return fetch_all(
        conn,
        """
        SELECT EVENT_ID, EVENT_TYPE, EVENT_TS, DETAIL, DATA_ORIGIN
        FROM CORE.ACTIVITY
        WHERE CUSTOMER_ID = %s
        ORDER BY EVENT_TS DESC
        """,
        (customer_id,),
    )


def lookup_product(conn: Any, plan_id: str) -> dict[str, Any] | None:
    return fetch_one(
        conn,
        """
        SELECT PRODUCT_ID, PLAN_ID, PLAN_NAME, FEATURES, MONTHLY_PRICE, VISIBILITY, DATA_ORIGIN
        FROM CORE.PRODUCTS
        WHERE PLAN_ID = %s AND VISIBILITY = 'PUBLIC'
        """,
        (plan_id,),
    )
