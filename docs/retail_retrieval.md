# Retail retrieval runbook

Status: Milestone 4 tools verified with unit tests and live `SERVICING_APP_ROLE` retrieval. Orchestration and Streamlit are unchanged.

Retail tools read approved `RETAIL` views through the existing Snowflake service. Session identity is `customer_unique_id`. The as-of timestamp is supplied by the caller, not by the model.

## Tool contracts

| Tool | Session inputs | Other inputs | Result |
|---|---|---|---|
| `get_customer_profile` | `customer_unique_id`, `as_of` | none | Visible order count and latest applicable location, or unavailable |
| `list_customer_orders` | `customer_unique_id`, `as_of` | none | Orders purchased on or before `as_of` |
| `get_order_details` | `customer_unique_id`, `as_of` | `order_id` | Visible milestones, or unavailable |
| `get_order_items` | `customer_unique_id`, `as_of` | `order_id` | Item and product attributes, or unavailable |
| `get_payment_summary` | `customer_unique_id`, `as_of` | `order_id` | Separately aggregated payments, or unavailable |
| `get_order_reviews` | `customer_unique_id`, `as_of` | optional `order_id` | Reviews whose answer timestamp is visible |

Unauthorized and nonexistent order IDs return the same unavailable order result.

## Replay rules

- Orders purchased after `as_of` are excluded.
- Future approval, carrier, and delivery timestamps are hidden.
- `SOURCE_ORDER_STATUS` and the view's final `DELIVERY_DELAY_DAYS` are not returned.
- Overdue days use the replay date and the estimated delivery date while delivery is not yet visible.
- Visible progress uses only milestones at or before `as_of`. A future delivery timestamp and a missing delivery timestamp produce the same pre-delivery progress.
- After a visible carrier handoff and before a visible customer delivery, progress is `in_transit`.
- Review score and comment text stay hidden until `REVIEW_ANSWER_TIMESTAMP`.
- Profile location and order counts use only orders visible at `as_of`.
- Inconsistent milestone order is reported in `chronology_flags`.

Olist payments have no payment timestamp. Payment summaries are historical order-level payment records for orders already visible at `as_of`. They do not show when a payment cleared, and they do not prove that a refund occurred.

## Grants

Review `sql/09_retail_app_grants.sql` before execution. It grants `SERVICING_APP_ROLE` usage on `RETAIL` and `SELECT` on:

- `RETAIL.ORDER_SUMMARY`
- `RETAIL.ORDER_ITEM_DETAILS`
- `RETAIL.PAYMENT_SUMMARY`
- `RETAIL.ORDER_REVIEWS`

It does not grant `RAW_RETAIL` or `RETAIL.CUSTOMER_PROFILE`.

## Verification

```bash
uv run pytest tests/unit/test_retail_replay.py tests/unit/test_retail_tools.py
REQUIRE_RETAIL_APP=1 uv run pytest tests/integration/test_retail_retrieval.py
```

The live test uses the `servicing_app` connection and `SERVICING_APP_ROLE` with secondary roles disabled.

Milestone 5 support and knowledge retrieval extends these session contracts. See [retail_support_knowledge.md](retail_support_knowledge.md). Orchestration and Streamlit remain unchanged.
