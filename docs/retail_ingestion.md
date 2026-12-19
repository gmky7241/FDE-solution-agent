# Retail ingestion runbook

Status: prepared for candidate review. These steps have not been executed in Snowflake.

Milestone 3 loads the verified local Olist files into isolated `RAW_RETAIL` tables and `RETAIL` views. Telecom `CORE`, `SEARCH`, and `APP` objects stay in place. The running Streamlit app remains the telecom baseline.

## Required privileges

Use a setup session, not `SERVICING_APP_ROLE` or `SERVICING_MCP_RO`.

The setup session needs:

- `USAGE` on warehouse `COMPUTE_WH`
- `USAGE` on database `SERVICING_POC_DB`
- `CREATE SCHEMA` on `SERVICING_POC_DB`
- `CREATE TABLE`, `CREATE STAGE`, `CREATE FILE FORMAT`, and `CREATE VIEW` on the new retail schemas
- permission to `PUT` and `COPY INTO` the retail staging tables

`ACCOUNTADMIN` can be used for a manually reviewed setup session. Do not use that connection for application runtime or autonomous agent SQL.

Do not grant `SERVICING_APP_ROLE` access to `RAW_RETAIL` or `RETAIL` in this milestone. The application still reads telecom tables.

## Local preflight

```bash
uv run python scripts/prepare_olist_data.py
uv run python scripts/preflight_olist_load.py
```

Preflight fails if validation fails or dataset integrity tests fail or skip.

## Review, then load

1. Review `sql/04_retail_setup.sql`, `sql/05_retail_views.sql`, `scripts/load_olist_retail.py`, and `scripts/reconcile_olist_retail.py`.
2. Confirm the named setup connection in `~/.snowflake/connections.toml`. Do not use `servicing_app`.
3. Run the loader only after that review:

```bash
uv run python scripts/load_olist_retail.py \
  --connection <setup_connection_name> \
  --reviewed-setup
```

`--reviewed-setup` is required when the session role is `ACCOUNTADMIN`.

The loader:

1. Runs local preflight.
2. Creates retail schemas, file format, stage, published tables, staging tables, and previous-snapshot tables if they do not exist.
3. Loads only staging tables.
4. Validates staging row counts.
5. Swaps staging into published tables if the published tables are empty.
6. Stops if published tables already contain data, unless `--publish-replace` is supplied after review.
7. Creates retail views.
8. Runs reconciliation.

`--publish-replace` clones the current published tables to `*_PREV`, then swaps in the validated staging tables. Published tables are not truncated.

## Reconciliation

```bash
uv run python scripts/reconcile_olist_retail.py \
  --connection <setup_connection_name> \
  --reviewed-setup
```

You can also run the queries in `sql/06_retail_reconciliation.sql`.

Expected published counts:

| Object | Expected rows |
|---|---:|
| `RAW_RETAIL.CUSTOMERS` | 99,441 |
| Distinct `CUSTOMER_UNIQUE_ID` | 96,096 |
| `RAW_RETAIL.ORDERS` | 99,441 |
| `RAW_RETAIL.ORDER_ITEMS` | 112,650 |
| `RAW_RETAIL.ORDER_PAYMENTS` | 103,886 |
| `RAW_RETAIL.ORDER_REVIEWS` | 99,224 |
| `RAW_RETAIL.PRODUCTS` | 32,951 |
| `RAW_RETAIL.SELLERS` | 3,095 |
| `RAW_RETAIL.CATEGORY_TRANSLATIONS` | 71 |

Also reproduce delivered 96,478, on-time/late 89,936/6,534, mean review scores 4.29/2.27, 814 excess duplicate review rows, and 789 repeated `review_id` values.

Demo checks:

- Customer A has 17 orders.
- Customer B order `a3ba21f961c9d61f7502766974371616` is 21 days late, and the review timestamp precedes delivery.
- Customer C order `005d9a5423d47281ac463a968b3936fb` has 3 items.
- Customer D order `0016dfedd97fc2950e388d2971d718c7` has 2 payments.
- Customer E order `0ce9a24111d850192a933fcaab6fbad3` has minimum review score 1.
- Customer F order `2d1e2d5bf4dc7227b3bfebb81328c15f` is `delivered` with a null customer delivery timestamp.
- Customer A does not own Customer B's order.

Optional live integration test after a successful load:

```bash
REQUIRE_RETAIL_SNOWFLAKE=1 \
SNOWFLAKE_SETUP_CONNECTION_NAME=<setup_connection_name> \
uv run pytest tests/integration/test_retail_reconciliation.py
```

## Replay notes

`RETAIL.ORDER_SUMMARY` keeps purchase, approval, carrier, customer-delivery, and estimate timestamps. Delay is null when either delivery or estimate is missing. Later retrieval must filter by the session as-of time. Final `ORDER_STATUS` alone is not sufficient for replay.

## Rollback

Review `sql/07_retail_rollback.sql` before running it. The default rollback drops retail views only. Full removal of `RAW_RETAIL` and `RETAIL` is optional, candidate-executed, and must not drop telecom schemas or `SEARCH.PUBLIC_POLICY_SEARCH`.
