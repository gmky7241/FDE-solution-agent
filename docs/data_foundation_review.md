# Data foundation review

Reviewed 19 Dec 2026. Live `SERVICING_POC_DB.PUBLIC` was empty before this load. `TELCO_OPERATIONS_AI` was not present.

## Decision
Use a small controlled synthetic schema. Do not load NovaConnect as the POC foundation.

NovaConnect remains a useful telco reference, but published files do not support the frozen entity model without rewriting the joins:

| Source | Observed limitation |
|---|---|
| `customer_details.csv` | 10,000 unique `customer_id` values and plan names, but no `account_status` |
| `customer_interaction_history.csv` | 24 aggregate rows, not event-level activity |
| `call_transcripts_sample.csv` | Segment text with `call_001` keys and no `customer_id` |
| `csat_surveys.csv` | Uses `CALL_001` / `CUST_000123`, which does not match transcript key case |
| Lab SQL | Tickets are generated; transcript and PDF `customer_id` values are hash-assigned; policies have no version, effective date, or visibility |
| Lab Search | Indexes transcripts and tickets, which would violate the public-only Search rule |

A NovaConnect subset plus supplements would still inherit generated tickets and unreliable document keys. The synthetic schema keeps required keys, policy versions, and isolation cases explicit.

## Loaded objects
All loaded rows are labeled `SYNTHETIC_POC`.

| Object | Rows | Notes |
|---|---|---|
| `CORE.CUSTOMERS` | 6 | Includes ACTIVE, SUSPENDED, and CHURNED accounts |
| `CORE.PRODUCTS` | 4 | Public plan catalog |
| `CORE.ACTIVITY` | 7 | Every customer has at least one event |
| `CORE.TICKETS` | 4 | Includes one multi-ticket customer and one conflict ticket |
| `CORE.TRANSCRIPTS` | 3 | Private, customer-keyed |
| `CORE.CASE_NOTES` | 4 | Internal; includes conflict and injection-bait notes |
| `SEARCH.POLICY_DOCUMENTS` | 6 | Current public, expired public, and internal rows |
| `SEARCH.PUBLIC_CORPUS` | 8 | 4 current public policies + 4 public products |
| `APP.ESCALATIONS` | 0 | Write table exists; no demo receipt persisted yet |

Demo customers: `CUST_1001` to `CUST_1006`. Isolation pair: `CUST_1001` and `CUST_1002`. Conflict case: `CUST_1006` / `TKT_6001`, where a historical full-month credit promise conflicts with current outage policy `POL_OUTAGE_CREDIT` v2.

## Join and policy checks
| Check | Result |
|---|---|
| Distinct customer IDs | 6 / 6 |
| Activity, ticket, transcript, and note orphans | 0 |
| Case-note customer/ticket mismatches | 0 |
| Customer plans missing from products | 0 |
| Customers without activity | 0 |
| Current public policies | 4 |
| Expired public policies retained for version tests | 1 |
| Internal policies | 1 |
| Internal or expired policies in `PUBLIC_CORPUS` | 0 |
| `PUBLIC_CORPUS` change tracking | ON |

## What this foundation supports
- UC01 account inquiry from current customer rows
- UC02 ticket status, including clarification for `CUST_1001`
- UC03 product guidance against current public policy
- UC04 conflict handling for `CUST_1006`
- UC05 escalation write table with the frozen receipt fields
- Cross-customer isolation tests
- Current versus expired policy tests

## Limitations
- Six customers are enough for a demo and gold-set seed, not for volume claims
- No real AHT, CSAT, or billing balance data
- Retrieval tools, agent loop, and Streamlit are still unimplemented
- Candidate still needs to author gold-set expected outcomes before evaluation
