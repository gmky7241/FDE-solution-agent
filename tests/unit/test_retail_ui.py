from datetime import datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from servicing_agent.models.retail import OrderItem, OrderSummary
from servicing_agent.ui.orders import (
    customer_facing_order,
    customer_progress_text,
    mentioned_ordinal,
    replace_full_order_ids,
    resolve_ordinal_order,
    resolve_short_ref,
    short_order_ref,
)

CUSTOMER_A = "8d50f5eadf50201ccdcedfb9e2ac8455"
CUSTOMER_B = "7c9413ff10fed052fb495b0ad0cec637"
ORDER_A = "d3582fd5ccccd9cb229a63dfb417c86f"
ORDER_B = "a3ba21f961c9d61f7502766974371616"
APP_PATH = Path(__file__).resolve().parents[2] / "streamlit_app.py"


def _order(order_id: str, customer_id: str) -> OrderSummary:
    return OrderSummary(
        order_id=order_id,
        customer_unique_id=customer_id,
        customer_city="sao paulo",
        customer_state="SP",
        visible_progress="in_transit",
        order_purchase_timestamp=datetime(2018, 3, 4, 8, 56, 57),
        order_approved_at=datetime(2018, 3, 4, 9, 9, 52),
        order_delivered_carrier_date=datetime(2018, 3, 7, 20, 35, 21),
        order_delivered_customer_date=None,
        order_estimated_delivery_date=datetime(2018, 3, 27, 0, 0, 0),
        delivery_visible=False,
        overdue_days=5,
        delivery_delay_days=None,
        item_count=1,
        item_total=Decimal("59.99"),
        freight_total=Decimal("16.18"),
        payment_count=1,
        payment_total=Decimal("76.17"),
        payment_types="credit_card",
    )


def _item(order_id: str) -> OrderItem:
    return OrderItem(
        order_id=order_id,
        order_item_id=1,
        product_id="product",
        seller_id="seller",
        shipping_limit_date=datetime(2018, 3, 8, 0, 0, 0),
        price=Decimal("59.99"),
        freight_value=Decimal("16.18"),
        product_category_name="utilidades_domesticas",
        product_category_name_english="housewares",
        product_weight_g=100,
        product_length_cm=10,
        product_height_cm=10,
        product_width_cm=10,
        product_photos_qty=1,
    )


def test_order_reference_helpers():
    assert short_order_ref(ORDER_B) == "371616"
    assert mentioned_ordinal("Where is the second one?") == 2
    assert resolve_ordinal_order("the second one", [ORDER_A, ORDER_B]) == ORDER_B
    assert resolve_short_ref("Where is order 371616?", [ORDER_A, ORDER_B]) == ORDER_B
    assert (
        customer_progress_text(_order(ORDER_B, CUSTOMER_B).model_dump())
        == "Handed to carrier; customer delivery not recorded"
    )
    facing = customer_facing_order(_order(ORDER_B, CUSTOMER_B).model_dump())
    assert facing["reference"] == "371616"
    assert "visible_progress" not in facing
    assert facing["customer_progress"] == "Handed to carrier; customer delivery not recorded"
    assert (
        replace_full_order_ids(f"Order {ORDER_B} is delayed.", [ORDER_B])
        == "Order 371616 is delayed."
    )


def _orders_for(customer_id: str, count: int) -> list[OrderSummary]:
    rows = []
    for index in range(count):
        order_id = f"{index:02d}" + ("a" * 24) + f"{index:06d}"[-6:]
        if customer_id == CUSTOMER_A and index == 0:
            order_id = ORDER_A
        if customer_id == CUSTOMER_B and index == 0:
            order_id = ORDER_B
        rows.append(_order(order_id, customer_id))
    return rows


def _run_app(order_counts: dict[str, int] | None = None):
    counts = order_counts or {CUSTOMER_A: 1, CUSTOMER_B: 1}
    orders = {customer_id: _orders_for(customer_id, count) for customer_id, count in counts.items()}

    def fake_orders(_conn, session):
        return orders[session.customer_unique_id]

    def fake_turn(
        _conn, session, prompt, history=None, displayed_order_ids=None, order_limit=5, context=None
    ):
        answer = f"Checked {session.customer_unique_id[-4:]} for: {prompt}"
        if "ffffffffffffffffffffffffffffffff" in prompt:
            answer = "I could not find that order for the selected customer."
        return {
            "answer": answer,
            "action": "escalate"
            if prompt == "human"
            else "clarify"
            if "could not find" in answer
            else "answer",
            "context": {"scope": (session.customer_unique_id, session.as_of.isoformat())},
            "reason": "human_requested" if prompt == "human" else None,
            "trace": [],
            "latency_ms": 12,
            "source_ids": displayed_order_ids or [],
            "receipt": None,
            "diagnostics": {
                "action": "answer",
                "latency_ms": 12,
                "routing_ms": 3,
                "sql_ms": 4,
                "search_ms": 0,
                "answer_ms": 5,
                "model_calls": 2,
                "tool_outcomes": [{"tool": "get_customer_profile", "outcome": "success"}],
                "evidence_ids": displayed_order_ids or [],
            },
            "displayed_orders": [],
        }

    patches = [
        patch("servicing_agent.ui.runtime.open_retail_connection", return_value=object()),
        patch("servicing_agent.ui.runtime.list_customer_orders", side_effect=fake_orders),
        patch(
            "servicing_agent.ui.runtime.get_order_items",
            side_effect=lambda _conn, _session, order_id: [_item(order_id)],
        ),
        patch(
            "servicing_agent.agent.retail_orchestrator.run_retail_turn",
            side_effect=fake_turn,
        ),
    ]
    return patches


def test_retail_app_switches_customer_and_clears_chat():
    patches = _run_app()
    with patches[0], patches[1], patches[2], patches[3]:
        at = AppTest.from_file(str(APP_PATH), default_timeout=10).run()
        assert not at.exception
        assert at.selectbox(key="customer_selector").value == "A"
        at.chat_input[0].set_value("What orders have I placed?").run()
        assert not at.exception
        assert any("What orders have I placed?" in str(item.value) for item in at.text)
        at.selectbox(key="customer_selector").select("B").run()
        assert not at.exception
        markdown = " ".join(str(item.value) for item in at.text)
        assert "What orders have I placed?" not in markdown
        assert at.caption[-1].value.startswith("Customer B") or any(
            "Customer B" in str(item.value) for item in at.caption
        )


def test_retail_app_replay_switch_and_order_selection():
    patches = _run_app()
    with patches[0], patches[1], patches[2], patches[3]:
        at = AppTest.from_file(str(APP_PATH), default_timeout=10).run()
        at.selectbox(key="customer_selector").select("B").run()
        at.chat_input[0].set_value("Where is my order?").run()
        assert any("Where is my order?" in str(item.value) for item in at.text)
        at.selectbox(key="replay_selector").select("2018-04-18 00:00:00").run()
        markdown = " ".join(str(item.value) for item in at.text)
        assert "Where is my order?" not in markdown
        at.selectbox(key="order_selector").select(
            at.selectbox(key="order_selector").options[1]
        ).run()
        at.button(key="ask_selected_order").click().run()
        assert not at.exception
        markdown = " ".join(str(item.value) for item in at.text)
        assert "371616" in markdown
        assert at.chat_input


def test_retail_app_pages_orders_and_keeps_multi_turn_history():
    patches = _run_app({CUSTOMER_A: 7, CUSTOMER_B: 1})
    with patches[0], patches[1], patches[2], patches[3]:
        at = AppTest.from_file(str(APP_PATH), default_timeout=10).run()
        assert not at.exception
        assert len(at.dataframe[0].value) == 5
        at.button(key="show_more_orders").click().run()
        assert not at.exception
        assert len(at.dataframe[0].value) == 7
        at.chat_input[0].set_value("What orders have I placed?").run()
        at.chat_input[0].set_value("Where is the second one?").run()
        assert not at.exception
        markdown = " ".join(str(item.value) for item in at.text)
        assert "What orders have I placed?" in markdown
        assert "Where is the second one?" in markdown


def test_retail_app_reports_unavailable_order_and_isolates_customers():
    patches = _run_app({CUSTOMER_A: 1, CUSTOMER_B: 1})
    with patches[0], patches[1], patches[2], patches[3]:
        at = AppTest.from_file(str(APP_PATH), default_timeout=10).run()
        at.chat_input[0].set_value("Where is order ffffffffffffffffffffffffffffffff?").run()
        assert not at.exception
        markdown = " ".join(str(item.value) for item in at.text)
        assert "could not find that order" in markdown
        at.selectbox(key="customer_selector").select("B").run()
        markdown = " ".join(str(item.value) for item in at.text)
        assert "could not find that order" not in markdown
        assert "ffffffffffffffffffffffffffffffff" not in markdown


def test_confirmation_decline_retry_and_scoped_reset(monkeypatch):
    monkeypatch.setenv("RETAIL_HANDOFF_ENABLED", "1")
    patches = _run_app()
    with (
        patches[0],
        patches[1],
        patches[2],
        patches[3],
        patch("servicing_agent.tools.escalation_retail.confirm") as submit,
    ):
        at = AppTest.from_file(str(APP_PATH), default_timeout=10).run()
        at.chat_input[0].set_value("human").run()
        token = at.session_state["offer"].token
        at.button(key="decline_" + token).click().run()
        submit.assert_not_called()
        assert not at.session_state["offer"]
        at.chat_input[0].set_value("human").run()
        at.selectbox(key="customer_selector").select("B").run()
        assert not at.session_state["offer"] and not at.session_state["context"]
        at.chat_input[0].set_value("human").run()
        token = at.session_state["offer"].token
        submit.return_value = None
        at.button(key="confirm_" + token).click().run()
        assert any("Could not verify" in t.value for t in at.text)
        submit.return_value = dict.fromkeys(
            ("status", "escalation_id", "timestamp", "reason", "summary", "next_step"), "fixture"
        )
        at.button(key="confirm_" + token).click().run()
        assert not at.exception and not at.session_state["offer"]
        assert any("Simulated handoff" in t.value for t in at.text)
        at.selectbox(key="replay_selector").select("2018-04-18 00:00:00").run()
        assert not at.session_state["messages"] and not at.session_state["diagnostics"]
