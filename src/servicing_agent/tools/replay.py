"""Historical replay helpers. Visible progress comes from timestamps, not final status."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any


def as_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    text = str(value)
    if not text:
        return None
    return datetime.fromisoformat(text)


def visible_timestamp(value: Any, as_of: datetime) -> datetime | None:
    parsed = as_datetime(value)
    if parsed is None or parsed > as_of:
        return None
    return parsed


def chronology_flags(row: dict[str, Any], as_of: datetime) -> list[str]:
    purchase = visible_timestamp(row.get("order_purchase_timestamp"), as_of)
    approved = visible_timestamp(row.get("order_approved_at"), as_of)
    carrier = visible_timestamp(row.get("order_delivered_carrier_date"), as_of)
    delivered = visible_timestamp(row.get("order_delivered_customer_date"), as_of)
    flags: list[str] = []
    if purchase and approved and approved < purchase:
        flags.append("approved_before_purchase")
    if approved and carrier and carrier < approved:
        flags.append("carrier_before_approval")
    if purchase and carrier and carrier < purchase:
        flags.append("carrier_before_purchase")
    if approved and delivered and delivered < approved:
        flags.append("delivered_before_approval")
    if carrier and delivered and delivered < carrier:
        flags.append("delivered_before_carrier")
    if purchase and delivered and delivered < purchase:
        flags.append("delivered_before_purchase")
    return flags


def visible_progress(row: dict[str, Any], as_of: datetime) -> str | None:
    purchase = as_datetime(row.get("order_purchase_timestamp"))
    if purchase is None or purchase > as_of:
        return None
    delivered = visible_timestamp(row.get("order_delivered_customer_date"), as_of)
    carrier = visible_timestamp(row.get("order_delivered_carrier_date"), as_of)
    approved = visible_timestamp(row.get("order_approved_at"), as_of)
    if delivered:
        return "delivered"
    if carrier:
        return "in_transit"
    if approved:
        return "approved"
    return "purchased"


def overdue_days(row: dict[str, Any], as_of: datetime) -> int | None:
    if visible_timestamp(row.get("order_delivered_customer_date"), as_of):
        return 0
    estimated = as_datetime(row.get("order_estimated_delivery_date"))
    if estimated is None:
        return None
    delta = (as_of.date() - estimated.date()).days
    return max(0, delta)


def delivery_delay_days(row: dict[str, Any], as_of: datetime) -> int | None:
    delivered = visible_timestamp(row.get("order_delivered_customer_date"), as_of)
    estimated = as_datetime(row.get("order_estimated_delivery_date"))
    if delivered is None or estimated is None:
        return None
    return (delivered.date() - estimated.date()).days


def review_content_visible(answer_timestamp: Any, as_of: datetime) -> bool:
    answered = as_datetime(answer_timestamp)
    return answered is not None and answered <= as_of
