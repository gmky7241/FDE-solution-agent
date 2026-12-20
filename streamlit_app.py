import time
from typing import Any

import streamlit as st

from servicing_agent.agent.retail_orchestrator import run_retail_turn
from servicing_agent.config import RETAIL_DEMO_CUSTOMERS, RETAIL_ORDER_PAGE_SIZE
from servicing_agent.models.retail import RetailSession
from servicing_agent.tools import escalation_retail as handoff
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
    st.session_state.context = {}
    st.session_state.offer = None
    st.session_state.categories = {}
    for key in ("order_selector", "handoff_reference", "visible_orders", "chat_prompt"):
        st.session_state.pop(key, None)


def show_message(message: dict[str, Any], index: int) -> None:
    with st.chat_message(message["role"]):
        st.text(message["content"])
        if message.get("refs") or message.get("citations"):
            with st.expander("Evidence references", key=f"history_evidence_{index}"):
                for citation in message.get("citations", []):
                    st.text(
                        f"{citation['title']} · {citation['version']} · effective {citation['effective_from']} · {citation['source_id']} (synthetic)"
                    )
                if message.get("refs"):
                    st.text(", ".join(message["refs"]))


def show_receipt(receipt: dict[str, Any]) -> str:
    return (
        f"Simulated handoff · {receipt['status']} · {receipt['escalation_id']}\n"
        f"{receipt['timestamp']} · {receipt['reason'].replace('_', ' ')}\n"
        f"{receipt['summary']}\n{receipt['next_step']}"
    )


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
try:
    with st.spinner("Checking order history"):
        conn = open_retail_connection()
        if "visible_orders" not in st.session_state:
            st.session_state.visible_orders = load_visible_orders(conn, session)
        visible_orders = st.session_state.visible_orders
        shown_orders = visible_orders[: st.session_state.order_limit]
        categories = st.session_state.categories
        missing = [o for o in shown_orders if o["order_id"] not in categories]
        if missing:
            categories.update(load_order_categories(conn, session, missing))
except Exception:  # noqa: BLE001
    st.error("The servicing database is unavailable or the session could not be verified.")
    st.stop()
displayed_order_ids = [str(order["order_id"]) for order in shown_orders]

if handoff.enabled():
    with st.sidebar:
        reference = st.text_input("Handoff reference", key="handoff_reference")
        if st.button("Check handoff status", disabled=not reference.strip(), key="check_status"):
            try:
                receipt = handoff.status(conn, session, reference.strip().upper())
                st.text(
                    show_receipt(receipt) if receipt else "No matching handoff at this replay time."
                )
            except Exception:  # noqa: BLE001
                st.warning("Could not verify handoff status.")

st.caption(
    f"{CUSTOMERS[selected_key]['label']} · replay `{as_of_label}` · "
    f"{len(visible_orders)} visible {'order' if len(visible_orders) == 1 else 'orders'}"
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
    show_message(message, index)

typed_prompt = st.chat_input(
    "Ask about purchases, an order, delivery evidence, or a policy",
    key="chat_prompt",
    submit_mode="disable",
)
prompt = st.session_state.pending_prompt or typed_prompt
if prompt:
    st.session_state.pending_prompt = None
    st.session_state.offer = None
    history = [
        {"role": message["role"], "content": message["content"]}
        for message in st.session_state.messages
    ]
    st.session_state.messages.append({"role": "user", "content": prompt})
    show_message(st.session_state.messages[-1], len(st.session_state.messages) - 1)
    try:
        with st.spinner("Checking the selected customer"):
            result = run_retail_turn(
                conn,
                session,
                prompt,
                history=history,
                displayed_order_ids=displayed_order_ids,
                order_limit=st.session_state.order_limit,
                context=st.session_state.context,
            )
    except Exception:  # noqa: BLE001
        st.session_state.context = {}
        st.error("The servicing request could not be completed.", title="Request failed")
        st.stop()
    st.session_state.context = result.get("context") or {}
    st.session_state.offer = handoff.prepare_offer(session, result)
    if result["action"] == "escalate" and not st.session_state.offer:
        result["answer"] += " Handoff submission is unavailable."
    labels = {o["order_id"]: f"Order {short_order_ref(o['order_id'])}" for o in visible_orders}
    labels[session.customer_unique_id] = "Customer profile"
    st.session_state.messages.append(
        {
            "role": "assistant",
            "content": result["answer"],
            "refs": [
                labels.get(k, k if len(k) < 32 else f"Record …{k[-6:]}")
                for k in result["source_ids"]
            ],
            "citations": result.get("citations", []),
        }
    )
    show_message(st.session_state.messages[-1], len(st.session_state.messages) - 1)
    st.session_state.diagnostics.append(result.get("diagnostics") or {})

offer = st.session_state.offer
if offer and handoff.enabled():
    scope = f"Order {short_order_ref(offer.order)}" if offer.order else "Customer account"
    if offer.ticket:
        scope += f" · Ticket {offer.ticket}"
    st.text(
        f"{scope} · {offer.reason.replace('_', ' ')}\nSave a simulated handoff for human review?"
    )
    with st.container(horizontal=True):
        confirm = st.button("Confirm handoff", type="primary", key=f"confirm_{offer.token}")
        decline = st.button("No thanks", key=f"decline_{offer.token}")
    if confirm or decline:
        start = time.perf_counter()
        response = "Handoff declined."
        outcome = "declined"
        if confirm:
            with st.spinner("Verifying handoff"):
                try:
                    verified = handoff.confirm(session, offer, confirmed_token=offer.token)
                except Exception:  # noqa: BLE001
                    verified = None
            outcome = "verified" if verified else "unverified"
            response = (
                show_receipt(verified)
                if verified
                else "Could not verify a saved handoff. You can retry confirmation."
            )
        if outcome != "unverified":
            st.session_state.offer = None
        st.session_state.messages.append({"role": "assistant", "content": response})
        elapsed = int(1000 * (time.perf_counter() - start))
        st.session_state.diagnostics.append(
            {
                "action": outcome,
                "intent": "handoff",
                "latency_ms": elapsed,
                "model_calls": 0,
                "tool_outcomes": [{"tool": "handoff", "outcome": outcome}],
            }
        )
        st.rerun()

trace_panel = st.expander("Developer diagnostics", key="developer_diagnostics", on_change="rerun")
if trace_panel.open:
    with trace_panel:
        st.caption("These rows are session observations, not evaluation scores.")
        if st.session_state.diagnostics:
            st.dataframe(
                [
                    {
                        "intent": row.get("intent"),
                        "action": row.get("action"),
                        "reason": row.get("decision_reason"),
                        "fallback": row.get("fallback"),
                        "latency_ms": row.get("latency_ms"),
                        "routing_ms": row.get("routing_ms"),
                        "sql_ms": row.get("sql_ms"),
                        "search_ms": row.get("search_ms"),
                        "answer_ms": row.get("answer_ms"),
                        "model_ms": row.get("model_ms"),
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
                st.caption("Cited: " + ", ".join(latest["evidence_ids"]))
            if latest.get("retrieved_ids"):
                st.caption("Retrieved: " + ", ".join(latest["retrieved_ids"]))
        else:
            st.caption("No turns recorded yet.")
