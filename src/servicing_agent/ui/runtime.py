"""Retail Streamlit runtime helpers.

The UI uses the existing servicing_app connection and customer-scoped retail tools.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import streamlit as st

from servicing_agent.models.retail import RetailSession, UnavailableRecord
from servicing_agent.services.snowflake import prepare_session
from servicing_agent.tools.retail import get_order_items, list_customer_orders


def open_retail_connection() -> Any:
    return prepare_session(st.connection("servicing_app", type="snowflake").raw_connection)


def parse_as_of(value: str) -> datetime:
    return datetime.fromisoformat(value)


def load_visible_orders(conn: Any, session: RetailSession) -> list[dict[str, Any]]:
    return [order.model_dump() for order in list_customer_orders(conn, session)]


def load_order_categories(
    conn: Any, session: RetailSession, orders: list[dict[str, Any]]
) -> dict[str, str]:
    categories: dict[str, str] = {}
    for order in orders:
        order_id = str(order.get("order_id") or "")
        if not order_id:
            continue
        items = get_order_items(conn, session, order_id)
        if isinstance(items, UnavailableRecord) or not items:
            continue
        names = []
        for item in items:
            name = item.product_category_name_english or item.product_category_name
            if name and name not in names:
                names.append(name)
        if names:
            categories[order_id] = ", ".join(names)
    return categories
