"""Human-readable retail order labels and follow-up resolution."""

from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal
from typing import Any

ORDINAL_WORDS = {
    "first": 1,
    "1st": 1,
    "second": 2,
    "2nd": 2,
    "third": 3,
    "3rd": 3,
    "fourth": 4,
    "4th": 4,
    "fifth": 5,
    "5th": 5,
}
ORDINAL_RE = re.compile(
    r"\b(?:the\s+)?(first|1st|second|2nd|third|3rd|fourth|4th|fifth|5th|"
    r"order\s+\d{1,2}|number\s+\d{1,2})(?:\s+one)?\b",
    re.IGNORECASE,
)


def short_order_ref(order_id: str) -> str:
    text = (order_id or "").strip().lower()
    return text[-6:] if len(text) >= 6 else text


def brl(value: Any) -> str:
    if value is None:
        return "Not recorded"
    amount = f"{Decimal(str(value)):,.2f}".translate(str.maketrans(".,", ",."))
    return f"R$ {amount}"


def format_amount(item_total: Any, freight_total: Any) -> str:
    if item_total is None or freight_total is None:
        return "Not recorded"
    return brl(Decimal(str(item_total)) + Decimal(str(freight_total)))


def category_label(name: str | None) -> str:
    return (
        (name or "Category not recorded")
        .replace("_", " ")
        .replace("costruction tools tools", "construction tools")
        .replace("sports leisure", "sports & leisure")
        .capitalize()
    )


def format_purchase_date(value: Any) -> str:
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d")
    text = str(value or "")
    return text[:10]


def customer_progress_text(order: dict[str, Any]) -> str:
    if order.get("chronology_flags"):
        return "Conflicting dates"
    if order.get("delivery_visible") or order.get("order_delivered_customer_date"):
        return "Customer delivery recorded"
    if order.get("order_delivered_carrier_date"):
        return "Handed to carrier; customer delivery not recorded"
    if order.get("order_approved_at"):
        return "Approved; carrier handoff not recorded"
    if order.get("order_purchase_timestamp"):
        return "Purchased; later milestones not recorded"
    return "No recorded milestone"


def last_recorded_milestone(order: dict[str, Any]) -> str:
    if order.get("order_delivered_customer_date"):
        return (
            f"customer delivery on {format_purchase_date(order['order_delivered_customer_date'])}"
        )
    if order.get("order_delivered_carrier_date"):
        return f"carrier handoff on {format_purchase_date(order['order_delivered_carrier_date'])}"
    if order.get("order_approved_at"):
        return f"approval on {format_purchase_date(order['order_approved_at'])}"
    if order.get("order_purchase_timestamp"):
        return f"purchase on {format_purchase_date(order['order_purchase_timestamp'])}"
    return "no recorded milestone"


def mentioned_ordinal(prompt: str) -> int | None:
    if re.fullmatch(r"\s*#?\d{1,2}\s*", prompt):
        return int(prompt.strip().lstrip("#"))
    match = ORDINAL_RE.search(prompt or "")
    if not match:
        return None
    token = match.group(1).lower()
    if token in ORDINAL_WORDS:
        return ORDINAL_WORDS[token]
    digits = re.search(r"\d+", token)
    return int(digits.group(0)) if digits else None


def resolve_ordinal_order(prompt: str, displayed_order_ids: list[str]) -> str | None:
    ordinal = mentioned_ordinal(prompt)
    if ordinal is None or ordinal < 1 or ordinal > len(displayed_order_ids):
        return None
    return displayed_order_ids[ordinal - 1]


def resolve_short_ref(prompt: str, displayed_order_ids: list[str]) -> str | None:
    text = (prompt or "").lower()
    hits = [
        order_id
        for order_id in displayed_order_ids
        if short_order_ref(order_id)
        and re.search(rf"\b{re.escape(short_order_ref(order_id))}\b", text)
    ]
    if len(hits) == 1:
        return hits[0]
    return None


def customer_facing_order(order: dict[str, Any]) -> dict[str, Any]:
    if not order or order.get("available") is False:
        return order
    order_id = str(order.get("order_id") or "")
    if not order_id:
        return order
    return {
        "order_id": order_id,
        "reference": short_order_ref(order_id),
        "purchased": format_purchase_date(order.get("order_purchase_timestamp")),
        "amount": format_amount(order.get("item_total"), order.get("freight_total")),
        "customer_progress": customer_progress_text(order),
        "last_recorded_milestone": last_recorded_milestone(order),
        "delivery_visible": bool(order.get("delivery_visible")),
        "estimated_delivery": format_purchase_date(order.get("order_estimated_delivery_date")),
        "recorded_delivery": format_purchase_date(order.get("order_delivered_customer_date")),
        "overdue_days": order.get("overdue_days"),
        "delivery_delay_days": order.get("delivery_delay_days"),
        "item_count": order.get("item_count"),
    }


def replace_full_order_ids(answer: str, order_ids: list[str]) -> str:
    text = answer or ""
    for order_id in sorted({item for item in order_ids if item}, key=len, reverse=True):
        text = text.replace(order_id, short_order_ref(order_id))
        text = text.replace(order_id.upper(), short_order_ref(order_id))
    return text


def order_table_rows(orders: list[dict[str, Any]]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for index, order in enumerate(orders, start=1):
        order_id = str(order.get("order_id") or "")
        rows.append(
            {
                "choice": str(index),
                "reference": short_order_ref(order_id),
                "purchased": format_purchase_date(order.get("order_purchase_timestamp")),
                "category": category_label(order.get("categories")),
                "amount": format_amount(order.get("item_total"), order.get("freight_total")),
                "progress": customer_progress_text(order)
                .split(";")[0]
                .replace("Customer delivery recorded", "Delivered"),
            }
        )
    return rows
