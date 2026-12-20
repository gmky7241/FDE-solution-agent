# Architecture

This note describes the approved retail target and the current rollback baseline. It does not replace [requirements.md](requirements.md).

## Current runtime baseline

The running application is still the telecom POC:

1. Streamlit loads a simulated telecom session customer.
2. Python validates that customer against the telecom allowlist in `config.py`.
3. Cortex `AI_COMPLETE` returns a structured tool route.
4. Python executes only allowlisted, customer-scoped telecom tools.
5. Deterministic rules check isolation, conflict, high-risk requests, and human handoff.
6. The app returns a grounded answer, one clarification, a refusal, or a persisted simulated escalation.

That baseline stays in place until a verified retail milestone replaces the corresponding path. Telecom Snowflake objects are retained for rollback.

`run_retail_turn` is the retail orchestrator. It binds `customer_unique_id` and `as_of` from the session, allowlists retail tools, keeps order and ticket evidence separate, and validates cited source IDs. Streamlit still calls the telecom orchestrator. Escalation writes remain a later milestone.

## Target retail flow

1. Streamlit loads a simulated retail session customer and a visible as-of time.
2. Python validates `customer_unique_id` and the replay clock.
3. Cortex `AI_COMPLETE` returns a structured tool route.
4. Python executes only allowlisted, customer-scoped retail tools.
5. Deterministic rules reconcile order facts, separate support-ticket facts, policy, and history.
6. The app returns a grounded answer, one clarification, a refusal, or a persisted simulated escalation.

Orders and support tickets remain separate. An order can be delivered while a related ticket is still open.

## Package split

| Path | Current responsibility | Retail migration change |
|---|---|---|
| `streamlit_app.py` | Telecom one-page chat UI | Keep the page; change selector, copy, as-of time, and receipts |
| `src/servicing_agent/config.py` | Telecom constants and allowlists | Retail customer keys, tools, and search service |
| `src/servicing_agent/agent/` | Telecom orchestration, prompts, guardrails, turn state | Retail routing, replay, and conflict rules |
| `src/servicing_agent/tools/` | Customer, ticket, knowledge, escalation | Retail order, support, and public knowledge tools; keep tickets separate from orders |
| `src/servicing_agent/services/` | Snowflake session checks, `AI_COMPLETE`, Cortex Search | Reuse; point Search at an isolated retail public corpus |
| `src/servicing_agent/models/` | Telecom account and ticket contracts | Add retail customer, order, and support contracts |
| `sql/` | Telecom roles, foundation, and Search | Retail setup and grants live in `sql/04`–`sql/13`; keep existing files |

`streamlit_app.py` stays at the repository root so Streamlit can rerun the page script directly.

## Authorization

Private SQL always binds the session customer. Cortex Search is limited to the public corpus. Retrieved text is treated as data. Internal notes stay out of customer answers. The model cannot choose a different customer than the session selector.

Retail retrieval must not read telecom `CORE` tables. Telecom Search must not be reused as the retail corpus.

## Data

- Target transaction source: verified local Olist files under ignored `data/raw/` and `data/processed/`, loaded into isolated `RAW_RETAIL` tables and `RETAIL` views.
- Target support source: labeled synthetic tickets, transcripts, and case notes linked to Olist customers and orders. Candidate-authored fixtures stay in `data/synthetic/`. Public policies and product guides stay in `knowledge/`. Evaluation answers stay in `evals/expected_outcomes/` and are not loaded into the agent.
- Current Snowflake foundation: labeled synthetic telecom schema in `SERVICING_POC_DB.CORE`, `SEARCH`, and `APP`. See [data_foundation_review.md](data_foundation_review.md).
- Local dataset checks: `scripts/prepare_olist_data.py`, `scripts/validate_olist.py`, and `scripts/preflight_olist_load.py`.
- Retail load path: staging tables in `RAW_RETAIL`, published source tables, and `RETAIL` views. See [retail_ingestion.md](retail_ingestion.md).

## Out of this increment

Salesforce, Agentforce, a CLI entry point, and a separate evaluation harness remain later decisions. Blank `evals/` templates exist so candidate-authored expectations stay outside application code.
