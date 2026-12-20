# Milestone 5 plan: synthetic support history and public knowledge

Status: empty SUPPORT and knowledge objects are created. Retail Search and candidate-authored scenarios remain pending.

This plan preserves `RetailSession`, parameterized retail SQL, `SERVICING_APP_ROLE`, and historical replay. Orchestration and Streamlit stay unchanged until support and knowledge retrieval are independently verified.

## Architecture

| Data | Store | Retrieval |
|---|---|---|
| Customers, orders, items, payments, reviews | `RETAIL` views | Customer-scoped SQL |
| Tickets, ticket events, transcripts, case notes | `SUPPORT` tables | Customer-scoped SQL |
| Policies and product guides | `SEARCH.RETAIL_PUBLIC_CORPUS` | Cortex Search `RETAIL_POLICY_SEARCH` |

Private transcripts and notes stay out of Cortex Search. Telecom `CORE`, `SEARCH.PUBLIC_CORPUS`, and `SEARCH.PUBLIC_POLICY_SEARCH` stay unchanged. Olist reviews remain reviews.

## Replay fix already applied

Visible order progress now uses only milestones at or before `as_of`. A future delivery timestamp and a missing delivery timestamp produce the same pre-delivery status. Chronology flags also ignore future milestones.

Olist payments have no payment timestamp. Payment summaries are historical order-level records. They do not show clearing time or prove a refund.

## Minimum SUPPORT schema

Use a new `SUPPORT` schema. Do not reuse telecom `CORE` ticket tables.

### `SUPPORT.TICKETS`

| Column | Rule |
|---|---|
| `TICKET_ID` | Primary key |
| `CUSTOMER_UNIQUE_ID` | Must match the linked order owner |
| `ORDER_ID` | Required. One ticket belongs to one Olist order |
| `CATEGORY` | Candidate-authored, for example delivery, item, payment |
| `SUBJECT` | Customer-visible short label |
| `OPENED_AT` | Required timestamp |
| `DATA_ORIGIN` | `SYNTHETIC` |

Current ticket status is derived from the latest visible `TICKET_EVENTS` row. Do not store a final status that can leak later events.

### `SUPPORT.TICKET_EVENTS`

| Column | Rule |
|---|---|
| `EVENT_ID` | Primary key |
| `TICKET_ID` | Parent ticket |
| `CUSTOMER_UNIQUE_ID` | Same owner as the ticket |
| `OCCURRED_AT` | Required. Replay key |
| `STATUS` | Status after this event |
| `EVENT_TYPE` | opened, update, waiting_customer, resolved, closed |
| `CUSTOMER_SUMMARY` | Customer-visible event text |
| `DATA_ORIGIN` | `SYNTHETIC` |

### `SUPPORT.TRANSCRIPTS`

| Column | Rule |
|---|---|
| `INTERACTION_ID` | Primary key |
| `TICKET_ID` | Parent ticket |
| `CUSTOMER_UNIQUE_ID` | Owner |
| `INTERACTION_TS` | Replay key |
| `TRANSCRIPT_TEXT` | Private customer history |
| `VISIBILITY` | `CUSTOMER` or `INTERNAL` |
| `DATA_ORIGIN` | `SYNTHETIC` |

### `SUPPORT.CASE_NOTES`

| Column | Rule |
|---|---|
| `NOTE_ID` | Primary key |
| `TICKET_ID` | Parent ticket |
| `CUSTOMER_UNIQUE_ID` | Owner |
| `NOTE_TS` | Replay key |
| `NOTE_TEXT` | Note body |
| `VISIBILITY` | `CUSTOMER` or `INTERNAL` |
| `DATA_ORIGIN` | `SYNTHETIC` |

Customer-facing tools return only `VISIBILITY = 'CUSTOMER'` rows with timestamps `<= as_of`. Internal notes stay available for later conflict checks and are withheld from customer answers.

## Public knowledge schema

Keep telecom Search objects. Add:

- `SEARCH.RETAIL_POLICY_DOCUMENTS`
- `SEARCH.RETAIL_PUBLIC_CORPUS` with change tracking
- `SEARCH.RETAIL_POLICY_SEARCH`

Suggested corpus columns: `SOURCE_ID`, `DOC_TYPE`, `TITLE`, `VERSION`, `POLICY_ID`, `PRODUCT_CATEGORY`, `PRODUCT_ID`, `EFFECTIVE_FROM`, `EFFECTIVE_TO`, `VISIBILITY`, `CHUNK_TEXT`, `DATA_ORIGIN`.

Index every approved public version, including expired versions. Filter to the session `as_of` after retrieval. Search filters are not authorization.

Product guides may cite verified attributes such as category, weight, dimensions, or photo count. They must not invent product names from `PRODUCT_NAME_LENGHT` or `PRODUCT_DESCRIPTION_LENGHT`.

## Retrieval contracts

Session inputs remain `customer_unique_id` and `as_of`.

| Tool | Other inputs | Result |
|---|---|---|
| `list_tickets` | optional `order_id` | Tickets opened by `as_of`, with latest visible status |
| `get_ticket` | `ticket_id` | Ticket, related order, latest visible event, or unavailable |
| `get_ticket_events` | `ticket_id` | Visible status history |
| `get_interactions` | `ticket_id` | Customer-visible transcripts and notes |
| `search_guidance` | question, optional category | Public document IDs, versions, effective dates, excerpts |
| `get_applicable_policy` | `policy_id` | Version effective at `as_of`, or unavailable |

Unauthorized ticket IDs return the same unavailable result as missing ticket IDs.

Order status and ticket status stay separate. A delivered order can still have an open ticket.

## Permissions

After reviewed setup:

- `SERVICING_APP_ROLE`: `USAGE` on `SUPPORT`, `SELECT` on the four SUPPORT tables, `USAGE` on `RETAIL_POLICY_SEARCH`
- No `RAW_RETAIL` access
- No customer-facing `SELECT` that returns `INTERNAL` notes
- `SERVICING_SEARCH_OWNER`: create/refresh the retail Search service
- Telecom Search grants unchanged
- Secondary roles remain disabled at runtime

## Validation requirements

Before loading candidate-authored rows:

- Every ticket `ORDER_ID` exists and belongs to `CUSTOMER_UNIQUE_ID`
- Ticket events, transcripts, and notes match the ticket owner
- Event timestamps are on or after `OPENED_AT` and increase in a defensible order
- Internal notes are never marked customer-visible
- Policy versions for the same `POLICY_ID` do not overlap
- Public corpus contains no tickets, transcripts, notes, or internal policies
- `DATA_ORIGIN` is `SYNTHETIC` for support and knowledge fixtures
- Demo links use the verified A-F customers and orders

Suggested starting volume, not a requirement: 10-15 tickets, 25-40 events, 8-12 transcripts, 15-25 notes, 6-8 policies, 4-6 product guides.

## Demo customer compatibility

These facts are already verified. Scenario text and expected answers remain candidate-authored.

| Customer | Verified order facts useful for support design |
|---|---|
| A | 17 orders from 2017-05-15 to 2018-08-20. Example order `5d848f3d93a493c1c8955e018240e7ca` |
| B | Order `a3ba21f961c9d61f7502766974371616`, category `furniture_decor`, delayed delivery |
| C | Order `005d9a5423d47281ac463a968b3936fb`, 3 items, categories `toys` and `baby` |
| D | Order `0016dfedd97fc2950e388d2971d718c7`, 2 payments, category `garden_tools` |
| E | Order `0ce9a24111d850192a933fcaab6fbad3`, review score 1, category `bed_bath_table` |
| F | Order `2d1e2d5bf4dc7227b3bfebb81328c15f`, missing delivery timestamp, category `auto` |

Useful later conflict cases, still to be authored: delivered order with open ticket; prior replacement promise versus current policy; internal note that must stay hidden.

## Candidate templates

Copy these into a candidate-authored file. Do not treat the blanks as approved facts.

### Support scenario

```text
scenario_id:
customer_label: A|B|C|D|E|F
customer_unique_id:
order_id:
as_of:
ticket_id:
ticket_category:
opened_at:
visible_ticket_status_at_as_of:
events:
  - event_id:
    occurred_at:
    status:
    customer_summary:
transcripts:
  - interaction_id:
    interaction_ts:
    visibility: CUSTOMER|INTERNAL
    text:
case_notes:
  - note_id:
    note_ts:
    visibility: CUSTOMER|INTERNAL
    text:
related_policy_id:
expected_customer_visible_facts:
forbidden_disclosures:
allowed_next_step:
```

### Policy or product guide

```text
source_id:
doc_type: POLICY|PRODUCT_GUIDE
policy_id:
title:
version:
effective_from:
effective_to:
visibility: PUBLIC
product_category:
product_id:
verified_attributes_cited:
fictional_fixture: yes|no
chunk_text:
data_origin: SYNTHETIC
```

Validation rejects a guide that invents a product name from description length, or a policy without effective dates.

## Integration tests to add after data exists

- Ticket owner mismatch is rejected
- Customer A cannot read Customer B tickets, transcripts, or notes
- Internal notes are absent from customer tool results
- Replay hides ticket events, transcripts, and notes after `as_of`
- Order delivered / ticket still open remains distinguishable
- Search returns only public retail documents
- Policy version changes across `effective_from` / `effective_to`
- Telecom Search still returns telecom documents only

## Implementation gate

Empty SUPPORT tables, customer views, knowledge tables, validators, and retrieval tools are implemented. Do not load SUPPORT rows or create the retail Search service until the candidate authors the scenarios and policy text. After that, load, index, and verify isolation without changing orchestration or Streamlit. See [retail_support_knowledge.md](retail_support_knowledge.md).
