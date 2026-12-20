"""Typed retail retrieval contracts. Session identity stays outside tool arguments."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field


class RetailSession(BaseModel):
    customer_unique_id: str
    as_of: datetime


class UnavailableRecord(BaseModel):
    available: Literal[False] = False
    record_type: str


class CustomerProfile(BaseModel):
    available: Literal[True] = True
    customer_unique_id: str
    customer_city: str | None
    customer_state: str | None
    customer_zip_code_prefix: str | None
    visible_order_count: int
    first_visible_purchase: datetime | None
    last_visible_purchase: datetime | None
    as_of: datetime
    data_origin: str = "DERIVED"


class OrderSummary(BaseModel):
    available: Literal[True] = True
    order_id: str
    customer_unique_id: str
    customer_city: str | None
    customer_state: str | None
    visible_progress: str
    order_purchase_timestamp: datetime
    order_approved_at: datetime | None
    order_delivered_carrier_date: datetime | None
    order_delivered_customer_date: datetime | None
    order_estimated_delivery_date: datetime | None
    delivery_visible: bool
    overdue_days: int | None
    delivery_delay_days: int | None
    chronology_flags: list[str] = Field(default_factory=list)
    item_count: int
    item_total: Decimal | None
    freight_total: Decimal | None
    categories: str | None = None
    payment_count: int | None
    payment_total: Decimal | None
    payment_types: str | None
    data_origin: str = "DERIVED"


class OrderItem(BaseModel):
    order_id: str
    order_item_id: int
    product_id: str
    seller_id: str
    shipping_limit_date: datetime | None
    price: Decimal | None
    freight_value: Decimal | None
    product_category_name: str | None
    product_category_name_english: str | None
    product_weight_g: int | None
    product_length_cm: int | None
    product_height_cm: int | None
    product_width_cm: int | None
    product_photos_qty: int | None
    data_origin: str = "OLIST"


class PaymentSummary(BaseModel):
    available: Literal[True] = True
    order_id: str
    payment_count: int
    payment_total: Decimal | None
    payment_types: str | None
    record_kind: Literal["historical_order_payment"] = "historical_order_payment"
    payment_timestamp_available: Literal[False] = False
    clearing_or_refund_inferred: Literal[False] = False
    data_origin: str = "OLIST"


class OrderReview(BaseModel):
    review_id: str
    order_id: str
    review_score: int | None
    review_comment_title: str | None
    review_comment_message: str | None
    review_creation_date: datetime | None
    review_answer_timestamp: datetime
    has_nonblank_comment: bool
    data_origin: str = "OLIST"
