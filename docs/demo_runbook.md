# Maple Payments demonstration runbook

Use this runbook for a local Maple Payments proof-of-concept demonstration. The application uses simulated customer identity and a synthetic Enterprise-Bench snapshot.

Do not commit credentials, `connections.toml`, screenshots, or verification exports.

## Prerequisites

- macOS or another local environment with Python 3.13 available to uv
- [uv](https://docs.astral.sh/uv/)
- Snowflake named connections in `~/.snowflake/connections.toml`:
  - `servicing_app` for the application
  - `servicing_setup` for Search resume and suspend
- `ENTERPRISE_SERVICING_DB` already loaded
- Cortex Search service `ENTERPRISE_SERVICING_DB.SEARCH.ENTERPRISE_KNOWLEDGE_SEARCH` already created

Verified on this workstation:

- system `python3`: 3.15.2
- `uv`: 0.14.0
- `uv run python`: 3.13.18

The application runtime is Python 3.13 through uv.

## Check Python and uv

```bash
uv --version
uv run python --version
```

Expected application interpreter: Python 3.13.x.

## Install locked dependencies

```bash
uv sync --frozen
```

## Check Snowflake connectivity and application role

```bash
uv run python - <<'PY'
from servicing_agent.services.enterprise_snowflake import connect_enterprise

conn = connect_enterprise()
try:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT CURRENT_ROLE(), CURRENT_WAREHOUSE(), CURRENT_DATABASE(), CURRENT_SECONDARY_ROLES()"
        )
        print(cur.fetchone())
finally:
    conn.close()
PY
```

Expected result:

- role `ENTERPRISE_SERVICING_APP_ROLE`
- warehouse `COMPUTE_WH`
- database `ENTERPRISE_SERVICING_DB`
- secondary roles empty

Do not use Cursor MCP for this check.

## Resume the existing Cortex Search service

Resume only the existing service. Do not create a new service or warehouse.

```bash
uv run python - <<'PY'
import snowflake.connector

conn = snowflake.connector.connect(connection_name="servicing_setup")
cur = conn.cursor()
try:
    cur.execute("USE DATABASE ENTERPRISE_SERVICING_DB")
    cur.execute("USE SCHEMA SEARCH")
    cur.execute("ALTER CORTEX SEARCH SERVICE ENTERPRISE_KNOWLEDGE_SEARCH RESUME")
    cur.execute("DESCRIBE CORTEX SEARCH SERVICE ENTERPRISE_KNOWLEDGE_SEARCH")
    cols = [c[0].lower() for c in cur.description]
    row = dict(zip(cols, cur.fetchone()))
    print(row["indexing_state"], row["serving_state"], row["source_data_num_rows"])
finally:
    cur.close()
    conn.close()
PY
```

Equivalent SQL, using a setup role with `OPERATE` on the service:

```sql
USE DATABASE ENTERPRISE_SERVICING_DB;
USE SCHEMA SEARCH;
ALTER CORTEX SEARCH SERVICE ENTERPRISE_KNOWLEDGE_SEARCH RESUME;
DESCRIBE CORTEX SEARCH SERVICE ENTERPRISE_KNOWLEDGE_SEARCH;
```

## Check Search readiness

Ready when:

- `INDEXING_STATE` is `ACTIVE`
- `SERVING_STATE` is `ACTIVE`
- `SOURCE_DATA_NUM_ROWS` is `56`

Approved articles remain `ART-001` through `ART-054`. `ART-055` stays excluded.

While Search is suspended, product search returns unavailable. Direct lookup by an approved article ID still works.

## Start Streamlit

```bash
uv run streamlit run streamlit_app.py
```

Open `http://localhost:8501`.

## Confirm application health

The landing page should show:

- title `Maple Payments Customer Support`
- caption `Simulated session · GlobalCommerce Solutions · USER-004`
- collapsed `Demo Controls`
- four suggested questions
- chat input

A simple health question is `What is my organization, and who is the selected customer?`

## Switch demonstration customers

1. Open `Demo Controls`.
2. Choose a simulated session.
3. Confirm the caption updates and the conversation clears.

Verified sessions:

| Session | Organization | Use |
|---|---|---|
| `ACC-002` / `USER-004` | GlobalCommerce Solutions | Open tickets, conversations, product guidance |
| `ACC-001` / `USER-003` | TechFlow Payments Inc | Same-account isolation against `USER-061` |
| `ACC-001` / `USER-061` | TechFlow Payments Inc | Other reporter on the same account |
| `ACC-008` / `USER-056` | MercadoPay | No support history |
| `ACC-129139` / `USER-206959` | Bishop Ceramics LLC | Invoice ticket plus product guidance |
| `ACC-013` / `USER-059` | Vantara | Conflicting ticket evidence on `TKT-119` |

## Reset a conversation

Open `Demo Controls` and click `Start a new chat`.

## Access developer diagnostics

Open `Demo Controls`, then `Developer diagnostics`. The tables show session observations, not evaluation scores.

## Recover from common connection failures

- If Streamlit reports that records could not be checked, confirm `servicing_app` still connects and the application role is `ENTERPRISE_SERVICING_APP_ROLE`.
- If product questions say guidance is unavailable, resume Search and confirm both indexing and serving are `ACTIVE`.
- If the named connection is missing, restore `~/.snowflake/connections.toml` outside this repository. Do not paste secrets into the app or Git.
- Restart Streamlit after correcting the connection.

## Stop Streamlit

In the Streamlit terminal, press `Ctrl+C`.

## Suspend Cortex Search after use

Suspend the existing service after the demonstration, including after a failed verification.

```bash
uv run python - <<'PY'
import snowflake.connector

conn = snowflake.connector.connect(connection_name="servicing_setup")
cur = conn.cursor()
try:
    cur.execute("USE DATABASE ENTERPRISE_SERVICING_DB")
    cur.execute("USE SCHEMA SEARCH")
    cur.execute("ALTER CORTEX SEARCH SERVICE ENTERPRISE_KNOWLEDGE_SEARCH SUSPEND")
    cur.execute("DESCRIBE CORTEX SEARCH SERVICE ENTERPRISE_KNOWLEDGE_SEARCH")
    cols = [c[0].lower() for c in cur.description]
    row = dict(zip(cols, cur.fetchone()))
    print(row["indexing_state"], row["serving_state"])
finally:
    cur.close()
    conn.close()
PY
```

Confirm both `INDEXING_STATE` and `SERVING_STATE` are `SUSPENDED`.

Equivalent SQL:

```sql
USE DATABASE ENTERPRISE_SERVICING_DB;
USE SCHEMA SEARCH;
ALTER CORTEX SEARCH SERVICE ENTERPRISE_KNOWLEDGE_SEARCH SUSPEND;
DESCRIBE CORTEX SEARCH SERVICE ENTERPRISE_KNOWLEDGE_SEARCH;
```

## Offline contingency

If live Snowflake or Cortex connectivity fails, do not invent answers or simulate successful model calls.

Use the captured screenshots under the ignored local directory:

`data/processed/demo_verification/screenshots/`

1. `01-landing.png`
2. `02-demo-controls.png`
3. `03-account.png`
4. `04-open-tickets.png`
5. `05-ticket-status.png`
6. `06-conversation.png`
7. `07-product-guidance.png`
8. `08-combined.png`
9. `09-follow-up.png`
10. `10-unauthorized.png`
11. `11-insufficient.png`
12. `12-diagnostics.png`

State clearly that the screenshots are from an earlier verified live run.

## Limitations to keep visible

- Simulated customer authentication
- Synthetic Enterprise-Bench dataset
- Snapshot ticket status
- Limited authorized transcript coverage
- No persistent human escalation
- No measured production business impact
