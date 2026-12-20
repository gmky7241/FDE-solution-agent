# Retail support history and public knowledge

Status: empty SUPPORT and retail knowledge objects were created with the reviewed setup connection. Candidate-authored tickets, policy text, product guides, and evaluation expectations remain pending. `RETAIL_POLICY_SEARCH` is not created. Orchestration and Streamlit are unchanged.

Private support history is retrieved with customer-scoped SQL. Public policies and product guides are retrieved from a separate retail knowledge corpus. Telecom `CORE`, `SEARCH.PUBLIC_CORPUS`, and `SEARCH.PUBLIC_POLICY_SEARCH` stay unchanged.

## Layout

```text
data/synthetic/          Candidate-authored ticket, event, transcript, and note fixtures
knowledge/policies/      Candidate-authored policy documents
knowledge/products/      Candidate-authored product guides
evals/scenarios/         Scenario inputs, not loaded into the agent
evals/expected_outcomes/ Evaluation answers, inaccessible to the agent
```

Blank files are templates. They are not approved business content.

## Retrieval contracts

Session inputs remain `customer_unique_id` and `as_of`.

| Tool | Other inputs | Result |
|---|---|---|
| `list_tickets` | optional `order_id` | Tickets opened by `as_of`, with latest visible status |
| `get_ticket` | `ticket_id` | Ticket, related order, latest visible event, or unavailable |
| `get_ticket_events` | `ticket_id` | Visible status history |
| `get_interactions` | `ticket_id` | Customer-visible transcripts and notes |
| `search_retail_guidance` | question, optional category | Public documents effective at `as_of` |
| `get_applicable_policy` | `policy_id` | Public policy version effective at `as_of`, or unavailable |

Unauthorized and missing ticket IDs return the same unavailable result. Orders and tickets stay separate.

Customer tools read:

- `SUPPORT.CUSTOMER_TICKETS`
- `SUPPORT.CUSTOMER_TICKET_EVENTS`
- `SUPPORT.CUSTOMER_TRANSCRIPTS`
- `SUPPORT.CUSTOMER_CASE_NOTES`
- `SEARCH.RETAIL_PUBLIC_DOCUMENTS`

They do not read SUPPORT base tables, internal views, evaluation files, or telecom search.

## Replay and visibility

- Tickets opened after `as_of` are hidden.
- Ticket status comes from the latest event at or before `as_of`.
- Transcripts and notes after `as_of` are hidden.
- Customer tools return only `VISIBILITY = 'CUSTOMER'`.
- Policy versions are selected by `EFFECTIVE_FROM` / `EFFECTIVE_TO` against the session `as_of`.
- Cortex Search filters are not authorization. Results are post-filtered to public, currently effective documents.

Internal notes remain on SUPPORT base tables for a later conflict-check grant. They are not granted to `SERVICING_APP_ROLE` in this milestone.

## Grants

Review `sql/13_support_app_grants.sql` before execution. `SERVICING_APP_ROLE` receives:

- `USAGE` on `SUPPORT`
- `SELECT` on the four customer SUPPORT views
- `SELECT` on `SEARCH.RETAIL_PUBLIC_DOCUMENTS`

It does not receive `RAW_RETAIL`, SUPPORT base tables, internal views, or the retail search corpus table. Search service usage is granted only after `sql/12_retail_search_service.sql` is executed.

`SEARCH` already grants `SELECT` on future tables to `SERVICING_APP_ROLE`. The grant script revokes those retail knowledge table grants after the tables are created.

## Local validation

```bash
uv run python scripts/validate_support_knowledge.py
uv run pytest tests/unit/test_support_knowledge.py tests/unit/test_support_setup.py
```

Empty fixtures and blank knowledge templates are valid and reported as pending.

## Reviewed Snowflake setup

Use `servicing_setup`, not `servicing_app` and not Cursor MCP. The local setup connection currently uses `ACCOUNTADMIN`, so pass `--reviewed-setup`.

```bash
uv run python scripts/setup_support_knowledge.py \
  --connection servicing_setup \
  --reviewed-setup
```

That command creates empty SUPPORT tables and views, empty retail knowledge tables, and runtime grants. It does not load invented tickets or policies, and it does not create `RETAIL_POLICY_SEARCH`.

After the candidate authors the fixtures and documents:

```bash
uv run python scripts/validate_support_knowledge.py
uv run python scripts/load_support_knowledge.py \
  --connection servicing_setup \
  --reviewed-setup
```

The loader refuses pending content, checks ticket order ownership against `RETAIL.ORDER_SUMMARY`, and writes only public knowledge rows into the search corpus.

Create `sql/12_retail_search_service.sql` only after approved public documents are loaded. Do not index tickets, transcripts, notes, internal policies, raw operational data, or evaluation answers.

## Live isolation check

```bash
REQUIRE_SUPPORT_APP=1 uv run pytest tests/integration/test_support_retrieval.py
```

Until candidate content is loaded, the live check expects empty ticket lists, unavailable missing tickets, no applicable pending policy, and denied access to raw, private, and corpus tables.

## Candidate templates

Copy the blanks. Do not treat them as approved facts.

- `evals/scenarios/scenario_template.yaml`
- `evals/expected_outcomes/outcome_template.yaml`
- `knowledge/policies/*.md`
- `knowledge/products/category_guides.md`
- `data/synthetic/*.json`

Keep expected behavior in `evals/expected_outcomes/`, separate from scenario inputs and application code.
