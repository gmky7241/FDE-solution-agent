import streamlit as st

from servicing_agent.agent.orchestrator import run_turn
from servicing_agent.services.snowflake import DatabaseError, prepare_session
from servicing_agent.tools.customer import list_customers
from servicing_agent.tools.escalation import list_open_escalations

st.set_page_config(page_title="Servicing agent", page_icon=":material/support_agent:")

st.session_state.setdefault("messages", [])
st.session_state.setdefault("traces", [])
st.session_state.setdefault("receipt", None)
st.session_state.setdefault("session_customer", None)

st.title("Servicing agent")
st.caption("Simulated customer identity for the telecom POC. This is not production sign-in.")


def reset_customer_state() -> None:
    st.session_state.messages = []
    st.session_state.traces = []
    st.session_state.receipt = None


try:
    conn = prepare_session(st.connection("servicing_app", type="snowflake").raw_connection)
    customers = list_customers(conn)
except DatabaseError as exc:
    st.error(str(exc), title="Database session blocked")
    st.stop()
except Exception:  # noqa: BLE001
    st.error("The servicing database is unavailable.", title="Connection failed")
    st.stop()

labels = {
    row["customer_id"]: f"{row['customer_id']} · {row['display_name']} · {row['account_status']}"
    for row in customers
}
selected = st.selectbox(
    "Session customer",
    options=list(labels),
    format_func=lambda customer_id: labels[customer_id],
    key="customer_selector",
)
if selected is None:
    st.error("Select a session customer.", title="Customer required")
    st.stop()

if st.session_state.session_customer != selected:
    reset_customer_state()
    st.session_state.session_customer = selected

st.caption("Questions use only this selected customer. Changing the customer clears the chat.")

for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        if message.get("source_ids"):
            st.caption("Sources: " + ", ".join(message["source_ids"]))

prompt = st.chat_input(
    "Ask about this account, a ticket, or a policy",
    key="chat_prompt",
    submit_mode="disable",
)
if prompt:
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)
    with st.chat_message("assistant"):
        with st.spinner("Checking the selected account"):
            try:
                result = run_turn(conn, selected, prompt)
            except Exception:  # noqa: BLE001
                st.error("The servicing request could not be completed.", title="Request failed")
                st.stop()
        st.markdown(result["answer"])
        if result.get("source_ids"):
            st.caption("Sources: " + ", ".join(result["source_ids"]))
    st.session_state.messages.append(
        {
            "role": "assistant",
            "content": result["answer"],
            "source_ids": result.get("source_ids") or [],
        }
    )
    st.session_state.traces.append(
        {
            "customer_id": selected,
            "action": result["action"],
            "latency_ms": result["latency_ms"],
            "tools": ", ".join(step["tool"] for step in result["trace"]),
            "outcome": result["trace"][-1]["outcome"] if result["trace"] else result["action"],
        }
    )
    st.session_state.receipt = result.get("receipt")

if st.session_state.receipt:
    receipt = st.session_state.receipt
    with st.container(border=True):
        st.subheader("Handoff receipt")
        st.table(
            {
                "Field": ["Escalation", "Time", "Reason", "Summary", "Next step"],
                "Value": [
                    receipt["escalation_id"],
                    receipt["timestamp"],
                    receipt["reason"],
                    receipt["summary"],
                    receipt["next_step"],
                ],
            },
            alt="Latest simulated escalation receipt",
            border="horizontal",
            width="content",
        )

trace_panel = st.expander("Execution trace", on_change="rerun")
if trace_panel.open:
    with trace_panel:
        if st.session_state.traces:
            st.dataframe(
                st.session_state.traces,
                hide_index=True,
                alt="Sanitized tool trace for this session",
            )
        else:
            st.caption("No turns recorded yet.")

eval_panel = st.expander("Session evaluation", on_change="rerun")
if eval_panel.open:
    with eval_panel:
        st.caption("These rows are session observations, not gold-set scores.")
        if st.session_state.traces:
            st.dataframe(
                [
                    {
                        "turns": len(st.session_state.traces),
                        "answers": sum(
                            1 for row in st.session_state.traces if row["action"] == "answer"
                        ),
                        "clarifications": sum(
                            1 for row in st.session_state.traces if row["action"] == "clarify"
                        ),
                        "escalations": sum(
                            1 for row in st.session_state.traces if row["action"] == "escalate"
                        ),
                        "refusals": sum(
                            1 for row in st.session_state.traces if row["action"] == "refuse"
                        ),
                    }
                ],
                hide_index=True,
                alt="Counts of answer, clarification, escalation, and refusal actions in this session",
            )
        escalations = list_open_escalations(conn, selected)
        if escalations:
            st.dataframe(
                escalations,
                hide_index=True,
                alt="Persisted simulated escalations for the selected customer",
            )
        else:
            st.caption("No escalation rows for this customer yet.")
