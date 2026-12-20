# Retail support history and public knowledge

Status: empty SUPPORT and retail knowledge objects were created with the reviewed setup connection. Candidate-authored tickets, approved public documents, and evaluation expectations remain pending. `RETAIL_POLICY_SEARCH` is not activated.

Private support history is retrieved with customer-scoped SQL. Public policies, product guides, FAQs and servicing procedures use a separate retail knowledge corpus. Telecom `CORE`, `SEARCH.PUBLIC_CORPUS`, and `SEARCH.PUBLIC_POLICY_SEARCH` stay unchanged.

## Layout

```text
data/synthetic/          Candidate-authored ticket, event, transcript, and note fixtures
knowledge/policies/      Candidate-authored policy documents
knowledge/products/      Candidate-authored product guides
knowledge/faqs/          Optional public FAQ documents
knowledge/procedures/    Optional public customer procedures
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
- Cortex Search filters are not authorization. Results are post-filtered to public, currently effective documents, matching product category, and `DATA_ORIGIN = SYNTHETIC`.
- Customer-visible citations use `source_id`, title, version, effective dates, and provenance. They do not include evaluation answers.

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

## Publishing shared knowledge independently

The loader discovers Markdown files recursively under `knowledge/`. No customer fixture, scenario, tool registration or orchestration change is needed for additional documents in the supported classes. The physical table name `RETAIL_POLICY_DOCUMENTS` is historical; `DOC_TYPE` distinguishes the classes.

1. Copy a blank knowledge template to a new `.md` file. Use plain `key: value` lines between `---` markers and an independently authored, nonempty public body. Use `POLICY` for delivery, return, cancellation, refund, warranty or other policy families; `PRODUCT_GUIDE` for item guidance; `FAQ` for public questions; `PROCEDURE` for customer-facing instructions. Never include internal procedures, order/payment details, reviews, transcripts, notes, tickets or gold answers. A human must review the text for privacy and approval. Metadata validation alone cannot establish either.
2. Set `source_id` (unique per version), `doc_type`, `title`, `version`, `effective_from` (YYYY-MM-DD), optional inclusive `effective_to`, `visibility: PUBLIC` and `data_origin: SYNTHETIC`. Use a stable `policy_id` for each policy family. For other types this field can hold a stable document family ID; if omitted, title is the family key. Do not change a fallback title between versions. Leave `product_id` and `product_category` blank for company-wide material. A guide needs at least one. If both are present, the same authorized order item must match both.
3. Within each type, family and product scope, version labels must be distinct and date ranges cannot overlap. To supersede open-ended content, end the earlier file before the new start and include both files. Reusing a source ID for a different family, scope or version is rejected. Incremental publication does not remove omitted files; end-date withdrawn versions explicitly.
4. Run the local validator above. Review every populated Markdown file, since the next step submits the complete local public batch. **Only after explicit setup approval**, with the existing reviewed objects and credentials, the publication command is:

```bash
uv run python scripts/load_support_knowledge.py --knowledge-only --connection servicing_setup --reviewed-setup
```

This path does not read or modify support fixtures or tables, does not permit `--replace-all`, and does not create a service. It updates both public tables transactionally. Serialize publishers. The first Search activation and grants require separate review of `sql/12_retail_search_service.sql`. After index refresh, run the non-preset verification in the README with `REQUIRE_PUBLIC_SEARCH=1`. Search candidates must match the public SQL view, effective version and product scope; mismatched or stale hits are withheld. Literal excerpts must match a retrieved source. Human review is still required for relevance and interpretation.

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

Default loads are incremental and transactional. Incoming ticket IDs and knowledge `source_id` values are replaced in place. Other previously loaded journeys stay in Snowflake. Full table replacement requires both `--replace-all` and `--confirm-replace`. A failed load rolls back to the previous rows.

One complete customer journey is enough. The loader does not require all six demo customers. Each loaded ticket needs at least one event.

Create `sql/12_retail_search_service.sql` only after approved public documents are loaded. Do not index tickets, transcripts, notes, internal policies, raw operational data, or evaluation answers.

## Live isolation check

```bash
REQUIRE_SUPPORT_APP=1 uv run pytest tests/integration/test_support_retrieval.py
```

Until candidate content is loaded, the live check expects unavailable missing tickets, no applicable pending policy, and denied access to raw, private, and corpus tables. After a Customer B ticket is loaded, Customer A must receive the same unavailable result for that ticket, its events, transcripts, and case notes.

Evaluation readiness reads only `evals/expected_outcomes/`. Scenario input files do not count as completed expected outcomes.

## First journey: minimum files and required fields

Load can proceed with one authored journey. Leave unused policy and product files blank.

For the stricter **Customer B release gate**, use `customer_unique_id` `7c9413ff10fed052fb495b0ad0cec637` and `order_id` `a3ba21f961c9d61f7502766974371616` (reference `371616`). By `2018-04-01 12:00:00` the linked ticket needs an event, a CUSTOMER transcript, a CUSTOMER note and an INTERNAL note. The delivery policy in `knowledge/policies/delivery.md` must identify a policy with non-overlapping versions covering that replay and `2018-04-18 00:00:00`. Use distinct source IDs. Effective end dates are inclusive. The candidate supplies the events, wording, dates, rules and intended decisions. Do not backdate content just to satisfy a test.

`uv run python scripts/validate_support_knowledge.py --require-b` is local only. The ordinary incremental load requirements below are less strict. Passing local validation does not establish publication or live retrieval. See the [release checks](../README.md#customer-b-release-check).

Required for the first load:

| File | Required fields |
|---|---|
| `data/synthetic/tickets.json` | `ticket_id`, `customer_unique_id`, `order_id`, `category`, `subject`, `opened_at` |
| `data/synthetic/ticket_events.json` | `event_id`, `ticket_id`, `customer_unique_id`, `occurred_at`, `status`, `event_type`, `customer_summary` |
| `data/synthetic/transcripts.json` | `[]`, or `interaction_id`, `ticket_id`, `customer_unique_id`, `interaction_ts`, `transcript_text`, `visibility` |
| `data/synthetic/case_notes.json` | `[]`, or `note_id`, `ticket_id`, `customer_unique_id`, `note_ts`, `note_text`, `visibility` |
| At least one completed file under `knowledge/policies/` or `knowledge/products/category_guides.md` | `source_id`, `doc_type`, `title`, `version`, `effective_from`, `visibility: PUBLIC`, `data_origin: SYNTHETIC`, and a non-empty body |

Additional knowledge rules:

- Policy documents also need `policy_id`.
- Product guides need `product_category` or `product_id`.
- `effective_to` is optional.
- `customer_unique_id` and `order_id` must match a verified Olist order owner.
- `visibility` is `CUSTOMER` or `INTERNAL`.
- Optional `data_origin` defaults to `SYNTHETIC`.

Not required for the first load:

- The other five customer journeys
- Blank policy files that the journey does not use
- `evals/scenarios/` or `evals/expected_outcomes/`

Evaluation files can be authored in parallel. Use the [paired evaluation contract](../README.md#evaluation) including `expected_tools`. Keep those answers out of application code and public Search.

## Candidate templates

Copy the blanks. Do not treat them as approved facts.

- `evals/scenarios/scenario_template.yaml`
- `evals/expected_outcomes/outcome_template.yaml`
- `knowledge/policies/*.md`
- `knowledge/products/category_guides.md`
- `data/synthetic/*.json`

Keep expected behavior in `evals/expected_outcomes/`, separate from scenario inputs and application code.
