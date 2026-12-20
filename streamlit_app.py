from typing import Any

import streamlit as st

from servicing_agent.agent.enterprise_orchestrator import run_enterprise_turn
from servicing_agent.config import ENTERPRISE_DEMO_SESSIONS, ENTERPRISE_TICKET_PAGE_SIZE
from servicing_agent.models.enterprise import EnterpriseSession
from servicing_agent.services.app_log import log_request_failure
from servicing_agent.ui.runtime import open_enterprise_connection

st.set_page_config(
    page_title="Maple Payments Customer Support",
    page_icon=":material/support_agent:",
)

st.session_state.setdefault("session_key", None)

SESSIONS = {row["key"]: row for row in ENTERPRISE_DEMO_SESSIONS}
SUGGESTIONS = {
    "open": ("inbox", "Show my open tickets."),
    "status": ("confirmation_number", "Check a ticket status."),
    "history": ("forum", "Review my previous conversations."),
    "product": ("menu_book", "Help me with a product."),
}


def reset_conversation() -> None:
    st.session_state.messages = []
    st.session_state.diagnostics = []
    st.session_state.pending_prompt = None
    st.session_state.context = {}
    st.session_state.ticket_page = 1
    for key in ("chat_prompt", "developer_diagnostics"):
        st.session_state.pop(key, None)


def ask(question: str) -> None:
    st.session_state.pending_prompt = question


def show_more() -> None:
    st.session_state.ticket_page = int(st.session_state.get("ticket_page") or 1) + 1
    st.session_state.pending_prompt = "Show more tickets"
    st.session_state.context["page"] = st.session_state.ticket_page


def show_message(message: dict[str, Any], index: int) -> None:
    avatar = ":material/support_agent:" if message["role"] == "assistant" else ":material/person:"
    with st.chat_message(message["role"], avatar=avatar):
        if message["role"] == "assistant":
            st.markdown(message["content"])
        else:
            st.text(message["content"])
        if rows := message.get("ticket_rows"):
            active = index == len(st.session_state.messages) - 1
            with st.container(gap="xxsmall"):
                for row in rows:
                    label = f"{row['ticket_id']} · {row.get('status')} · {row.get('subject')}"
                    if active:
                        st.button(
                            label,
                            type="tertiary",
                            key=f"ticket_{index}_{row['ticket_id']}",
                            on_click=ask,
                            args=(row["ticket_id"],),
                            wrap=True,
                        )
                    else:
                        st.text(label)
                if active and message.get("has_more"):
                    st.button("Show more tickets", key="show_more_tickets", on_click=show_more)
        if message.get("refs"):
            with st.expander("Sources", type="compact", key=f"history_evidence_{index}"):
                st.text(", ".join(message["refs"]))


with st.container(gap="xxsmall"):
    identity = st.empty()
    controls = st.expander("Demo Controls", type="compact", key="demo_controls")

with controls:
    selected_key = st.selectbox(
        "Simulated session",
        options=list(SESSIONS),
        format_func=lambda key: f"{SESSIONS[key]['organization']} · {SESSIONS[key]['user_id']}",
        key="session_selector",
    )
    if selected_key is None or selected_key not in SESSIONS:
        st.error("Select a session.", title="Session required")
        st.stop()
    st.caption("Changing the session clears the conversation.")
    st.button("Start a new chat", key="new_chat", on_click=reset_conversation)

if st.session_state.session_key != selected_key:
    reset_conversation()
    st.session_state.session_key = selected_key

preset = SESSIONS[selected_key]
session = EnterpriseSession(account_id=preset["account_id"], user_id=preset["user_id"])
identity.caption(f"Simulated session · {preset['organization']} · {preset['user_id']}")

typed_prompt = st.chat_input(
    "Ask about your account, tickets, conversations, or Maple product guidance",
    key="chat_prompt",
    submit_mode="disable",
)
prompt = st.session_state.pending_prompt or typed_prompt
if not st.session_state.messages and not prompt:
    st.title("Maple Payments Customer Support")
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
    st.subheader("Maple Payments Customer Support")

for index, message in enumerate(st.session_state.messages):
    show_message(message, index)

if prompt:
    st.session_state.pending_prompt = None
    history = [
        {"role": message["role"], "content": message["content"]}
        for message in st.session_state.messages
    ]
    st.session_state.messages.append({"role": "user", "content": prompt})
    show_message(st.session_state.messages[-1], len(st.session_state.messages) - 1)
    context = dict(st.session_state.context or {})
    context["page"] = int(st.session_state.get("ticket_page") or 1)
    try:
        with st.spinner("Checking your records…"):
            result = run_enterprise_turn(
                open_enterprise_connection(),
                session,
                prompt,
                history=history,
                context=context,
            )
    except Exception as exc:  # noqa: BLE001
        log_request_failure(exc, account_id=session.account_id, user_id=session.user_id)
        st.session_state.context = {}
        st.error("I couldn’t check your records. Please try again.", title="Request failed")
        st.stop()
    st.session_state.context = result.get("context") or {}
    ticket_rows = (result.get("ticket_rows") or []) if result.get("show_tickets") else []
    st.session_state.messages.append(
        {
            "role": "assistant",
            "content": result["answer"],
            "ticket_rows": ticket_rows[:ENTERPRISE_TICKET_PAGE_SIZE],
            "has_more": result.get("has_more"),
            "refs": result.get("source_ids") or [],
        }
    )
    st.session_state.diagnostics.append(result.get("diagnostics") or {})
    st.rerun()

trace_panel = controls.expander(
    "Developer diagnostics", key="developer_diagnostics", on_change="rerun"
)
if trace_panel.open:
    with trace_panel:
        st.caption("These rows are session observations, not evaluation scores.")
        latest_reason = (st.session_state.diagnostics or [{}])[-1].get("decision_reason")
        if latest_reason == "search_inactive":
            st.caption(
                "Product search is unavailable because the Cortex Search service is suspended."
            )
        if st.session_state.diagnostics:
            st.dataframe(
                [
                    {
                        "intent": row.get("intent"),
                        "action": row.get("action"),
                        "reason": row.get("decision_reason") or "",
                        "latency_ms": row.get("latency_ms"),
                        "sql_ms": row.get("sql_ms"),
                        "search_ms": row.get("search_ms"),
                        "answer_ms": row.get("answer_ms"),
                        "model_calls": row.get("model_calls"),
                    }
                    for row in st.session_state.diagnostics
                ],
                hide_index=True,
                alt="Per-turn intent, action, and retrieval latency",
            )
            latest = st.session_state.diagnostics[-1]
            st.dataframe(
                latest.get("tool_outcomes") or [],
                hide_index=True,
                alt="Tool execution outcomes for the latest turn",
            )
        else:
            st.caption("No turns recorded yet.")
