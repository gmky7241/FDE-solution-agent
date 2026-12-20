# Maple Payments ingestion runbook

Status: first isolated load executed with `servicing_setup` on branch `enterprise/maple-payments`. Published `ENTERPRISE_SERVICING_DB` objects reconciled against the verified local profile.

Retail and telecom objects remain on `SERVICING_POC_DB`. The running Streamlit app is still the retail rollback path.

## Connections

- `servicing_setup` — reviewed setup connection; currently `ACCOUNTADMIN`
- `servicing_app` — retail runtime only; do not use for enterprise load
- `ENTERPRISE_SERVICING_APP_ROLE` — least-privilege enterprise runtime role; not wired into Streamlit yet

Do not use Cursor MCP for this milestone.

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

The loader refuses to replace previously populated published tables. Cortex Search is not created.

## Rollback

Enterprise unload is isolated:

```sql
-- Candidate-executed only. Do not drop SERVICING_POC_DB.
DROP DATABASE IF EXISTS ENTERPRISE_SERVICING_DB;
DROP ROLE IF EXISTS ENTERPRISE_SERVICING_APP_ROLE;
```

Retail rollback remains the existing retail application, Olist files, and `SERVICING_POC_DB`.
