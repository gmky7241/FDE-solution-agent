"""Retail Streamlit runtime helpers.

The UI uses the existing servicing_app connection and customer-scoped retail tools.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import streamlit as st

from servicing_agent.services.enterprise_snowflake import prepare_enterprise_session
from servicing_agent.services.snowflake import prepare_session


def open_retail_connection() -> Any:
    return prepare_session(st.connection("servicing_app", type="snowflake").raw_connection)


def open_enterprise_connection() -> Any:
    return prepare_enterprise_session(
        st.connection("servicing_app", type="snowflake").raw_connection
    )


def parse_as_of(value: str) -> datetime:
    return datetime.fromisoformat(value)
