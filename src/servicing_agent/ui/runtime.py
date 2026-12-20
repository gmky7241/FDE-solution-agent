"""Maple Streamlit runtime helpers."""

from __future__ import annotations

from typing import Any

import streamlit as st

from servicing_agent.services.enterprise_snowflake import prepare_enterprise_session


def open_enterprise_connection() -> Any:
    return prepare_enterprise_session(
        st.connection("servicing_app", type="snowflake").raw_connection
    )
