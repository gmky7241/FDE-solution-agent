# Maple enterprise retrieval runbook

Status: Milestone 4 identity and reporter-scoped retrieval tools remain in place. Maple orchestration and Streamlit now call those tools. Retail rollback stays on `retail_streamlit_app.py`.

Retail tools, `SERVICING_APP_ROLE`, and `SERVICING_POC_DB` are unchanged.

## Session identity

Enterprise tools accept a trusted simulated `EnterpriseSession`:

- `account_id`
- `user_id`
- `authorization_scope` (`reporter`)
- optional `as_of`

The model cannot choose or override those fields. Tools do not take account, user, or scope arguments.

Membership is checked against `CRM.CUSTOMER_USER_MEMBERSHIP`. The user must be an active customer on the selected account. Account membership does not grant access to every ticket in that organization. Private ticket paths also require `REPORTER_ID` to match the session user.

Runtime uses `ENTERPRISE_SERVICING_APP_ROLE` on `ENTERPRISE_SERVICING_DB` with secondary roles disabled.

## Tools

| Tool | Result |
|---|---|
| `get_account_profile` | Customer-safe account identity fields |
| `list_my_tickets` | Paginated reporter tickets, default 10, max 25 |
| `get_ticket_details` | Owned ticket snapshot, or unavailable |
| `get_ticket_conversation` | Paginated public comments for an owned ticket |
| `get_latest_ticket_update` | Latest public comment, or ticket snapshot if none exist |
| `list_available_product_guidance` | Paginated allowlisted public articles |
| `get_knowledge_article` | One allowlisted public article |
| `search_product_guidance` | Allowlisted Cortex Search results, or unavailable while Search is inactive |

Unauthorized and nonexistent tickets return the same unavailable ticket result.

Ticket status is labeled `DATASET_SNAPSHOT`. The source does not provide historical status events. Optional `as_of` filters ticket and comment `created_at` values. It does not reconstruct status history.

## Customer-safe exposure

Customer views omit commercial CRM fields, opportunities, contracts, engineering issues, internal comments, and transcripts.

Free-text ticket and comment fields are scanned for foreign `ACC-` identifiers and ticket identifiers the session reporter does not own. Matching references are redacted before return.

`SUPPORT.QUALITY_FLAGS` is enforced through `SUPPORT.CUSTOMER_QUALITY_FLAGS`. Unreliable transcripts stay ungranted. Ticket relationships are not inferred from shared components or keywords.

## Apply identity views

```bash
uv run python scripts/apply_enterprise_identity.py \
  --connection servicing_setup \
  --reviewed-setup
```

Do not use Cursor MCP. Do not grant `CRM.USERS`, base `SUPPORT.QUALITY_FLAGS`, transcripts, RAW tables, or `SERVICING_POC_DB` objects to the enterprise app role.

## Verification

```bash
uv run pytest tests/unit/test_enterprise_tools.py tests/unit/test_enterprise_identity_sql.py tests/unit/test_enterprise_setup.py
REQUIRE_ENTERPRISE_APP=1 uv run pytest -q -rs tests/integration/test_enterprise_retrieval.py
```
