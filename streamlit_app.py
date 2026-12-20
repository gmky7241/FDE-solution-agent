import streamlit as st

from servicing_agent.agent.retail_orchestrator import run_retail_turn
from servicing_agent.config import RETAIL_DEMO_CUSTOMERS, RETAIL_ORDER_PAGE_SIZE
from servicing_agent.models.retail import RetailSession
from servicing_agent.services.snowflake import DatabaseError
from servicing_agent.ui.orders import order_choice_label, order_table_rows, short_order_ref
from servicing_agent.ui.runtime import (
    load_order_categories,
    load_visible_orders,
    open_retail_connection,
    parse_as_of,
)

st.set_page_config(page_title="Customer servicing", page_icon=":material/support_agent:")

st.session_state.setdefault("messages", [])
st.session_state.setdefault("diagnostics", [])
st.session_state.setdefault("session_key", None)
st.session_state.setdefault("order_limit", RETAIL_ORDER_PAGE_SIZE)
st.session_state.setdefault("pending_prompt", None)

st.title("Customer servicing")
st.caption("Simulated customer identity and historical replay. This is not production sign-in.")

CUSTOMERS = {row["key"]: row for row in RETAIL_DEMO_CUSTOMERS}


def reset_conversation() -> None:
    st.session_state.messages = []
    st.session_state.diagnostics = []
    st.session_state.order_limit = RETAIL_ORDER_PAGE_SIZE
    st.session_state.pending_prompt = None


try:
    conn = open_retail_connection()
except DatabaseError as exc:
    st.error(str(exc), title="Database session blocked")
    st.stop()
except Exception:  # noqa: BLE001
    st.error("The servicing database is unavailable.", title="Connection failed")
    st.stop()

with st.sidebar:
    selected_key = st.selectbox(
        "Session customer",
        options=list(CUSTOMERS),
        format_func=lambda key: CUSTOMERS[key]["label"],
        key="customer_selector",
    )
    if selected_key is None:
        st.error("Select a session customer.", title="Customer required")
        st.stop()
    as_of_label = st.selectbox(
        "Replay time",
        options=list(CUSTOMERS[selected_key]["as_of_options"]),
        key="replay_selector",
    )
    if as_of_label is None:
        st.error("Select a replay time.", title="Replay time required")
        st.stop()
    st.caption("Changing the customer or replay time clears the conversation.")

session_key = f"{selected_key}|{as_of_label}"
if st.session_state.session_key != session_key:
    reset_conversation()
    st.session_state.session_key = session_key

session = RetailSession(
    customer_unique_id=CUSTOMERS[selected_key]["customer_unique_id"],
    as_of=parse_as_of(as_of_label),
)
visible_orders = load_visible_orders(conn, session)
shown_orders = visible_orders[: st.session_state.order_limit]
categories = load_order_categories(conn, session, shown_orders)
displayed_order_ids = [str(order["order_id"]) for order in shown_orders]

st.caption(
    f"{CUSTOMERS[selected_key]['label']} · replay {as_of_label} · "
    f"{len(visible_orders)} visible orders"
)

if shown_orders:
    st.dataframe(
        order_table_rows(shown_orders, categories),
        hide_index=True,
        alt="Recent orders visible for the selected customer at the replay time",
        column_config={
            "choice": "No.",
            "reference": "Reference",
            "purchased": "Purchased",
            "category": "Category",
            "amount": "Amount",
            "progress": "Last recorded milestone",
        },
    )
    if len(visible_orders) > len(shown_orders) and st.button(
        "Show more orders", key="show_more_orders"
    ):
        st.session_state.order_limit += RETAIL_ORDER_PAGE_SIZE
        st.rerun()
    selected_choice = st.selectbox(
        "Select an order",
        options=[
            "",
            *[
                order_choice_label(order, index)
                for index, order in enumerate(shown_orders, start=1)
            ],
        ],
        key="order_selector",
    )
    if selected_choice and st.button("Ask about selected order", key="ask_selected_order"):
        index = int(selected_choice.split(".", 1)[0])
        selected_id = str(shown_orders[index - 1]["order_id"])
        st.session_state.pending_prompt = f"Where is order {short_order_ref(selected_id)}?"
        st.rerun()
else:
    st.caption("No orders are visible for this customer at the selected replay time.")

for index, message in enumerate(st.session_state.messages):
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        if message.get("source_ids"):
            refs = ", ".join(message["source_ids"])
            evidence = st.expander(
                "Evidence references",
                key=f"history_evidence_{index}",
                on_change="rerun",
            )
            if evidence.open:
                with evidence:
                    st.caption(refs)

typed_prompt = st.chat_input(
    "Ask about purchases, an order, delivery evidence, or a policy",
    key="chat_prompt",
    submit_mode="disable",
)
prompt = st.session_state.pending_prompt or typed_prompt
if prompt:
    st.session_state.pending_prompt = None
    history = [
        {"role": message["role"], "content": message["content"]}
        for message in st.session_state.messages
    ]
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)
    with st.chat_message("assistant"):
        with st.spinner("Checking the selected customer"):
            try:
                result = run_retail_turn(
                    conn,
                    session,
                    prompt,
                    history=history,
                    displayed_order_ids=displayed_order_ids,
                    order_limit=st.session_state.order_limit,
                )
            except Exception:  # noqa: BLE001
                st.error("The servicing request could not be completed.", title="Request failed")
                st.stop()
        st.markdown(result["answer"])
        if result.get("source_ids"):
            evidence = st.expander(
                "Evidence references",
                key="current_evidence",
                on_change="rerun",
            )
            if evidence.open:
                with evidence:
                    st.caption(", ".join(result["source_ids"]))
    st.session_state.messages.append(
        {
            "role": "assistant",
            "content": result["answer"],
            "source_ids": result.get("source_ids") or [],
        }
    )
    st.session_state.diagnostics.append(result.get("diagnostics") or {})

trace_panel = st.expander("Developer diagnostics", key="developer_diagnostics", on_change="rerun")
if trace_panel.open:
    with trace_panel:
        st.caption("These rows are session observations, not evaluation scores.")
        if st.session_state.diagnostics:
            st.dataframe(
                [
                    {
                        "action": row.get("action"),
                        "latency_ms": row.get("latency_ms"),
                        "routing_ms": row.get("routing_ms"),
                        "sql_ms": row.get("sql_ms"),
                        "search_ms": row.get("search_ms"),
                        "answer_ms": row.get("answer_ms"),
                        "model_calls": row.get("model_calls"),
                    }
                    for row in st.session_state.diagnostics
                ],
                hide_index=True,
                alt="Per-turn routing, retrieval, search, and answer latency",
            )
            latest = st.session_state.diagnostics[-1]
            st.dataframe(
                latest.get("tool_outcomes") or [],
                hide_index=True,
                alt="Tool execution outcomes for the latest turn",
            )
            if latest.get("evidence_ids"):
                st.caption("Evidence IDs: " + ", ".join(latest["evidence_ids"]))
        else:
            st.caption("No turns recorded yet.")
