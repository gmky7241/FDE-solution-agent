# Architecture

This note describes the approved retail target and the current rollback baseline. It does not replace [requirements.md](requirements.md).

## Current runtime baseline

The running application is the retail Streamlit chat:

1. Streamlit loads a simulated retail session customer and a visible as-of time.
2. Python binds `customer_unique_id` and `as_of` from that session.
3. Cortex `AI_COMPLETE` returns a structured tool route.
4. Python executes only allowlisted, customer-scoped retail tools.
5. Deterministic rules keep orders and tickets separate, filter citations, and gate handoff.
6. The app returns an answer, one clarification, or a pending handoff. Purchase lists use the order table without a second model call. Operational answers use source checks and deterministic fallbacks. For support and policy questions the model selects verbatim excerpts and flags uncertainty; Python verifies source membership and substring matches. These checks do not prove semantic correctness.
7. Only a session-bound confirmation button can initiate a simulated write. The model has no write tool. Switching customer or replay resets conversation, order cache, selection, diagnostics and pending confirmation.

Telecom Snowflake objects and tools remain isolated. The previous Streamlit baseline remains in Git history for rollback.

### Handoff boundary

`RETAIL_HANDOFF_ENABLED` defaults off. `tools/escalation_retail.py` rechecks ownership and builds a summary from visible facts in a separate restricted session. The proposed `sql/14_retail_escalations.sql` uses an enforced unique open key (customer, order, ticket, normalized reason, OPEN). An ordinary Snowflake table's informational uniqueness constraint would not serialize concurrent inserts. Hybrid tables require account availability and cost review. The app role receives no update/delete privileges. Any future close workflow must retire the open key atomically.

The lookup binds both customer and replay. Across replays the same open key prevents a second insert without exposing another replay's receipt. After an insert, collision or ambiguous commit, the app reads back through a fresh restricted session with latest writes enabled. No verified row means no receipt. This is simulated persistence, not external dispatch.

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
| `streamlit_app.py` | Retail one-page chat UI | Simulated customer selector, replay clock, order table, chat, and separate diagnostics |
| `src/servicing_agent/config.py` | Telecom constants and allowlists | Retail customer keys, tools, and search service |
| `src/servicing_agent/agent/` | Telecom orchestration, prompts, guardrails, turn state | Retail routing, replay, and conflict rules |
| `src/servicing_agent/tools/` | Customer, ticket, knowledge, escalation | Retail order, support, and public knowledge tools; keep tickets separate from orders |
| `src/servicing_agent/services/` | Snowflake session checks, `AI_COMPLETE`, Cortex Search | Reuse; point Search at an isolated retail public corpus |
| `src/servicing_agent/models/` | Telecom account and ticket contracts | Add retail customer, order, and support contracts |
| `sql/` | Telecom roles, foundation, and Search | Retail setup and grants live in `sql/04`–`sql/14`; review new changes separately |

`streamlit_app.py` stays at the repository root so Streamlit can rerun the page script directly.

## Authorization

The runtime accepts a trusted `RetailSession`, not a demo label. Streamlit simulates this boundary with six presets. The application hosting a production deployment must authenticate and authorize the customer and supply the replay clock; constructing a Python session is not authentication. Private tools bind its customer and time. Neither prompt text nor model arguments can change the session. Order and ticket IDs are lookups within that scope, not credentials. The bounded integration-test sampler is not an application tool.

General company questions discard private tool proposals and prior order/ticket selections. They search shared public documents or read a named policy without loading a customer profile or purchase history for the turn. Streamlit's separate initial order table remains session-scoped. Product-specific documents require a verified match. Private orders, payments, reviews, tickets, transcripts and notes remain in SQL and are never indexed. The model may select excerpts but not authorize an action. See [public document ingestion](retail_support_knowledge.md#publishing-shared-knowledge-independently).

Retail retrieval must not read telecom `CORE` tables. Telecom Search must not be reused as the retail corpus.

## Data

- Target transaction source: verified local Olist files under ignored `data/raw/` and `data/processed/`, loaded into isolated `RAW_RETAIL` tables and `RETAIL` views.
- Target support source: labeled synthetic tickets, transcripts, and case notes linked to Olist customers and orders. Candidate-authored fixtures stay in `data/synthetic/`. Public policies and product guides stay in `knowledge/`. Evaluation answers stay in `evals/expected_outcomes/` and are not loaded into the agent.
- Current Snowflake foundation: labeled synthetic telecom schema in `SERVICING_POC_DB.CORE`, `SEARCH`, and `APP`. See [data_foundation_review.md](data_foundation_review.md).
- Local dataset checks: `scripts/prepare_olist_data.py`, `scripts/validate_olist.py`, and `scripts/preflight_olist_load.py`.
- Retail load path: staging tables in `RAW_RETAIL`, published source tables, and `RETAIL` views. See [retail_ingestion.md](retail_ingestion.md).

## Out of this increment

Salesforce and Agentforce remain production options only. `scripts/evaluate_retail.py` is a separate read-only test driver, not another customer application. It exports sanitized observations outside the runtime corpus. SQL and search timers cover whole tool calls, including connector and validation overhead; model-call counts measure attempts, not billed tokens. Session diagnostics exclude raw prompts, model reasoning and internal note text.
