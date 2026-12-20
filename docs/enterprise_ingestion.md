# Maple Payments ingestion runbook

Status: isolated load executed with `servicing_setup`. Published `ENTERPRISE_SERVICING_DB` objects reconciled against the verified local profile.

`SERVICING_POC_DB` remains in Snowflake and is unused by this application. Do not drop it.

## Connections

- `servicing_setup` — reviewed setup connection; currently `ACCOUNTADMIN`
- `servicing_app` — named application connection; Streamlit switches it to `ENTERPRISE_SERVICING_APP_ROLE`
- `ENTERPRISE_SERVICING_APP_ROLE` — least-privilege Maple runtime role

Do not use Cursor MCP. Substitute the local Snowflake user in `sql/enterprise/08_app_grants.sql` before applying grants.

## Load

```bash
uv run python scripts/preflight_enterprise_load.py
uv run python scripts/load_enterprise_maple.py \
  --connection servicing_setup \
  --reviewed-setup \
  --execute-load
uv run python scripts/reconcile_enterprise_maple.py \
  --connection servicing_setup \
  --reviewed-setup
```

The loader refuses to replace previously populated published tables. Cortex Search activation is a separate reviewed step.

## Rollback

Enterprise unload is isolated and candidate-executed only:

```sql
-- Do not drop SERVICING_POC_DB.
DROP DATABASE IF EXISTS ENTERPRISE_SERVICING_DB;
DROP ROLE IF EXISTS ENTERPRISE_SERVICING_APP_ROLE;
```
