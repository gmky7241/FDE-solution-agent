import time
from typing import Any

import streamlit as st

from servicing_agent.agent.retail_orchestrator import run_retail_turn
from servicing_agent.config import RETAIL_DEMO_CUSTOMERS, RETAIL_ORDER_PAGE_SIZE
from servicing_agent.models.retail import RetailSession
from servicing_agent.tools import escalation_retail as handoff
from servicing_agent.ui.orders import short_order_ref
from servicing_agent.ui.runtime import open_retail_connection, parse_as_of

st.set_page_config(page_title="Order support", page_icon=":material/support_agent:")

st.session_state.setdefault("session_key", None)

CUSTOMERS = {row["key"]: row for row in RETAIL_DEMO_CUSTOMERS}
SUGGESTIONS = {
    "orders": ("receipt_long", "Show my recent orders"),
    "track": ("local_shipping", "Where is my latest order?"),
    "items": ("inventory_2", "Show item prices and freight"),
    "payment": ("payments", "How did I pay?"),
}


def reset_conversation() -> None:
    st.session_state.messages = []
    st.session_state.diagnostics = []
    st.session_state.order_limit = RETAIL_ORDER_PAGE_SIZE
    st.session_state.pending_prompt = None
    st.session_state.context = {}
    st.session_state.offer = None
    for key in ("handoff_reference", "chat_prompt", "developer_diagnostics"):
        st.session_state.pop(key, None)


def ask(question: str) -> None:
    st.session_state.pending_prompt = question


def show_more() -> None:
    latest = st.session_state.messages[-1]
    st.session_state.order_limit += RETAIL_ORDER_PAGE_SIZE
    latest["limit"] = st.session_state.order_limit
    st.session_state.context["displayed_order_ids"] = latest["choices"][: latest["limit"]]


def show_message(message: dict[str, Any], index: int) -> None:
    avatar = ":material/support_agent:" if message["role"] == "assistant" else ":material/person:"
    with st.chat_message(message["role"], avatar=avatar):
        st.text(message["content"])
        if rows := message.get("rows"):
            active = index == len(st.session_state.messages) - 1
            with st.container(gap="xxsmall"):
                for row in rows[: message["limit"]]:
                    n = row["choice"]
                    label = (
                        f"{n} · {row['category']} · {row['purchased']} · {row['amount']} "
                        f"· {row['progress']} · #{row['reference']}"
                    )
                    if active:
                        st.button(
                            label,
                            type="tertiary",
                            key=f"order_{index}_{n}",
                            on_click=ask,
                            args=(f"Order {n}",),
                            wrap=True,
                        )
                    else:
                        st.text(label)
                if active and len(rows) > message["limit"]:
                    st.button("Show more orders", key="show_more_orders", on_click=show_more)
        if message.get("refs") or message.get("citations"):
            with st.expander("Sources", type="compact", key=f"history_evidence_{index}"):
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


with st.container(gap="xxsmall"):
    identity = st.empty()
    controls = st.expander("Demo Controls", type="compact", key="demo_controls")

with controls:
    selected_key = st.selectbox(
        "Simulated customer",
        options=list(CUSTOMERS),
        format_func=lambda key: CUSTOMERS[key]["label"],
        key="customer_selector",
    )
    if selected_key is None or selected_key not in CUSTOMERS:
        st.error("Select a session customer.", title="Customer required")
        st.stop()
    as_of_label = st.selectbox(
        "Replay time",
        options=list(CUSTOMERS[selected_key]["as_of_options"]),
        key="replay_selector",
    )
    if as_of_label is None or as_of_label not in CUSTOMERS[selected_key]["as_of_options"]:
        st.error("Select a replay time.", title="Replay time required")
        st.stop()
    st.caption("Changing the customer or replay time clears the conversation.")
    st.button("Start a new chat", key="new_chat", on_click=reset_conversation)

session_key = f"{selected_key}|{as_of_label}"
if st.session_state.session_key != session_key:
    reset_conversation()
    st.session_state.session_key = session_key

session = RetailSession(
    customer_unique_id=CUSTOMERS[selected_key]["customer_unique_id"],
    as_of=parse_as_of(as_of_label),
)
identity.caption(
    f"Simulated identity: {CUSTOMERS[selected_key]['label']} · Replay: {session.as_of:%d %b %Y, %H:%M}"
)

if handoff.enabled():
    with st.expander("Check a handoff", type="compact"):
        reference = st.text_input("Handoff reference", key="handoff_reference")
        if st.button("Check handoff status", disabled=not reference.strip(), key="check_status"):
            try:
                receipt = handoff.status(
                    open_retail_connection(), session, reference.strip().upper()
                )
                st.text(
                    show_receipt(receipt) if receipt else "No matching handoff at this replay time."
                )
            except Exception:  # noqa: BLE001
                st.warning("Could not verify handoff status.")

typed_prompt = st.chat_input(
    "Ask about an order, delivery, payment or review",
    key="chat_prompt",
    submit_mode="disable",
)
prompt = st.session_state.pending_prompt or typed_prompt
if not st.session_state.messages and not prompt:
    st.title("How can I help with your order?")
    with st.grid(2, min_column_width=260, gap="small"):
        for key, (icon, question) in SUGGESTIONS.items():
            st.button(
                question,
                icon=f":material/{icon}:",
                key=f"suggest_{key}",
                on_click=ask,
                args=(question,),
                wrap=True,
                width="stretch",
            )
else:
    st.subheader("Order support")

for index, message in enumerate(st.session_state.messages):
    show_message(message, index)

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
        with st.spinner("Checking your records…"):
            result = run_retail_turn(
                open_retail_connection(),
                session,
                prompt,
                history=history,
                order_limit=st.session_state.order_limit,
                context=st.session_state.context,
            )
    except Exception:  # noqa: BLE001
        st.session_state.context = {}
        st.error("I couldn’t check your records. Please try again.", title="Request failed")
        st.stop()
    st.session_state.context = result.get("context") or {}
    st.session_state.offer = handoff.prepare_offer(session, result)
    if result["action"] == "escalate" and not st.session_state.offer:
        result["answer"] += " Handoff submission is unavailable."
    labels = {
        o["order_id"]: f"Order {short_order_ref(o['order_id'])}" for o in result["displayed_orders"]
    }
    if selected := st.session_state.context.get("order_id"):
        labels[selected] = f"Order {short_order_ref(selected)}"
    labels[session.customer_unique_id] = "Customer profile"
    if result.get("order_rows"):
        st.session_state.order_limit = len(result["displayed_orders"])
    st.session_state.messages.append(
        {
            "role": "assistant",
            "content": result["answer"],
            "rows": result.get("order_rows"),
            "choices": result.get("order_choices"),
            "limit": st.session_state.order_limit,
            "refs": [
                labels.get(k, k if len(k) < 32 else f"Record …{k[-6:]}")
                for k in result["source_ids"]
            ]
            if not result.get("order_rows")
            else [],
            "citations": result.get("citations", []),
        }
    )
    st.session_state.diagnostics.append(result.get("diagnostics") or {})
    st.rerun()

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

trace_panel = controls.expander(
    "Developer diagnostics", key="developer_diagnostics", on_change="rerun"
)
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
