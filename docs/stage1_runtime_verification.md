# Stage 1 runtime verification

Verified 19 Dec 2026. Secrets are omitted.

## Connectivity
- Direct MCP HTTP `execute_sql` works with the local `.env` PAT. Session role is still `ACCOUNTADMIN`.
- Cursor Snowflake MCP namespaces still fail tool discovery because the Cursor process environment does not have `SNOWFLAKE_MCP_SERVER_URL` or `SNOWFLAKE_PAT_TOKEN`.
- `launchctl setenv` was used so a later Cursor reload can pick up those variables. This agent process still does not see them. Direct HTTP success is not Cursor MCP success.
- Python connector PAT login works when `user` is the Snowflake `LOGIN_NAME`. The user object `NAME` is not sufficient for this account.
- Application credentials live outside the repo in `~/.snowflake/connections.toml` and `~/.snowflake/pat.token` with mode `600`.

## Roles
| Role | Purpose | Verified result |
|---|---|---|
| `ACCOUNTADMIN` | Setup only | Used to create schemas, roles, and grants |
| `SERVICING_APP_ROLE` | Application runtime | Session succeeded. `AI_COMPLETE` returned `"Pong"`. `CREATE TABLE` blocked. Escalation `INSERT` succeeded. Escalation `DELETE` blocked |
| `SERVICING_MCP_RO` | Read-only inspection | `SELECT` succeeded. Escalation `INSERT` blocked when secondary roles were disabled |
| `SERVICING_SEARCH_OWNER` | Search create path | Created `PUBLIC_POLICY_SEARCH` with secondary roles disabled |

This user currently has `DEFAULT_SECONDARY_ROLES = ALL`. Restricted-role tests are valid only after `USE SECONDARY ROLES NONE`. Application sessions must do the same.

The current PAT has an empty role restriction. Cursor MCP still authenticates as `ACCOUNTADMIN`. Switching MCP to `SERVICING_MCP_RO` needs a new PAT with `ROLE_RESTRICTION`, created by the candidate in Snowflake. No new PAT was minted here.

## Cortex and warehouse
- Warehouse: `COMPUTE_WH`
- Cortex base models listed: 131, including `OPENAI-GPT-5` and `CLAUDE-SONNET-4-5`
- SQL `AI_COMPLETE` works for the app role
- Structured JSON routing smoke test with `AI_COMPLETE` returned `{"intent":"account_inquiry","tool":"lookup_account"}`
- Cortex REST `POST /api/v2/cortex/v1/chat/completions` returned HTTP 403: account is not allowed to access this endpoint
- Orchestration default for later stages: structured JSON routing with `AI_COMPLETE`. Do not add the `openai` package unless REST access is later enabled
- Organization remaining-balance view on 19 Dec 2026: `FREE_USAGE_BALANCE` 360.00 USD. This view can lag

## Search privilege path
- `SERVICING_SEARCH_OWNER` has `CREATE CORTEX SEARCH SERVICE` on `SERVICING_POC_DB.SEARCH`, `SELECT` on the public corpus, warehouse `USAGE`, and `SNOWFLAKE.CORTEX_USER`
- `SEARCH.PUBLIC_CORPUS` has change tracking enabled
- `PUBLIC_POLICY_SEARCH` was created and queried through `SNOWFLAKE.CORTEX.SEARCH_PREVIEW`
- Query for outage credit returned `SRC_OUTAGE_V2`
- Query for the internal retention offer did not return `SRC_INTERNAL_RETENTION`
- Search filters remain non-authorizing. The service runs with owner rights and indexes only the public corpus

## Remaining Stage 1 limitations
- Reload Cursor before expecting IDE Snowflake MCP tools to work
- MCP remains `ACCOUNTADMIN` until a restricted PAT is created
- REST tool calling is unavailable on this account today
- No application source was added
