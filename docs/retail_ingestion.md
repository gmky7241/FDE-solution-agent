# Retail ingestion runbook

Status: first load executed with `servicing_setup`. Published retail tables and views reconciled against the verified local Olist profile.

Milestone 3 loads the verified local Olist files into isolated `RAW_RETAIL` tables and `RETAIL` views. Telecom `CORE`, `SEARCH`, and `APP` objects stay in place. The running Streamlit app remains the telecom baseline.

Available local connection names, without credential details:

- `servicing_setup` — setup connection for reviewed ingestion
- `servicing_app` — application runtime only; do not use for load

## Required privileges

Use `servicing_setup`, not `SERVICING_APP_ROLE` or `SERVICING_MCP_RO`.

The setup session needs:

- `USAGE` on warehouse `COMPUTE_WH`
- `USAGE` on database `SERVICING_POC_DB`
- `CREATE SCHEMA` on `SERVICING_POC_DB`
- `CREATE TABLE`, `CREATE STAGE`, `CREATE FILE FORMAT`, and `CREATE VIEW` on the new retail schemas
- permission to `PUT` and `COPY INTO` the retail staging tables

The local `servicing_setup` connection currently uses `ACCOUNTADMIN`, so pass `--reviewed-setup`. Do not use that connection for application runtime or autonomous agent SQL.

Do not grant `SERVICING_APP_ROLE` access to `RAW_RETAIL` or `RETAIL` in this milestone. The application still reads telecom tables.

## Local preflight

```bash
uv run python scripts/prepare_olist_data.py
uv run python scripts/preflight_olist_load.py
```

The loader always runs this preflight. There is no skip flag.

## Review, then first load

1. Review the retail SQL and loader scripts.
2. Confirm `servicing_setup` is the setup connection.
3. Run the first load only after that review:

```bash
uv run python scripts/load_olist_retail.py \
  --connection servicing_setup \
  --reviewed-setup
```

The loader:

1. Runs local preflight.
2. Creates retail objects if they do not exist.
3. Loads only staging tables.
4. Validates staging counts, unique keys, referential integrity, delay totals, payment/item sums, and nonblank comments.
5. Publishes only after staging validation succeeds.
6. Records each completed swap and swaps back if a later swap or published row-count check fails.
7. Creates retail views.
8. Runs post-publication reconciliation. If views or reconciliation fail, including a reconciliation launch failure, it swaps published tables back. A failed first load also drops the retail views. A failed replacement recreates views over the restored previous tables. Publication failures exit nonzero.

`--publish-replace` is not part of the first load. Use it only after a later review if published tables already contain data. It clones the current published tables to `*_PREV` and refuses to overwrite nonempty recovery copies when published tables are incomplete.

## Reconciliation

```bash
uv run python scripts/reconcile_olist_retail.py \
  --connection servicing_setup \
  --reviewed-setup
```

Expected published counts remain the verified local profile, including 40,950 nonblank review comments after trimming spaces, tabs, and newlines.

## Replay notes

`RETAIL.ORDER_SUMMARY` exposes `SOURCE_ORDER_STATUS`, final `DELIVERY_DELAY_DAYS`, and milestone timestamps. Retrieval must derive visible progress from timestamps and the session as-of time. `RETAIL.ORDER_REVIEWS` stays at review-row grain so future reviews can be hidden. `RETAIL.CUSTOMER_PROFILE` stores identity only. Location comes from the same order-scoped customer row on `ORDER_SUMMARY`. Session location is the latest applicable order location at the as-of time.

A first successful load has no `*_PREV` snapshot. Default rollback then drops retail views and leaves published retail tables in place. Restore from `*_PREV` is available only after a reviewed `--publish-replace`.

## Recovery and rollback

If publication fails after some swaps, the loader swaps those tables back with staging.

If recovery copies exist:

```bash
uv run python scripts/recover_olist_retail.py \
  --connection servicing_setup \
  --reviewed-setup \
  --confirm-restore
```

Review `sql/07_retail_rollback.sql` and `sql/08_retail_restore.sql` before running them. Default rollback drops retail views. Restore swaps published retail tables with `*_PREV`. Neither path drops telecom schemas or `SEARCH.PUBLIC_POLICY_SEARCH`.
