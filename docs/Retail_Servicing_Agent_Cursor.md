# Retail servicing agent | Cursor engineering guide

**Status** — Approved retail architecture direction as of 19 Dec 2026. The active requirements source is [requirements.md](requirements.md) v2.0. This guide remains subject to candidate implementation decisions. It does not establish that retail ingestion, retail agent code, Salesforce access, or retail tests exist. The current running app and Snowflake objects are still the telecom baseline.

## Start here in Cursor

The paste block below is historical review guidance from before the retail domain was approved. Follow [requirements.md](requirements.md) v2.0 and `.cursor/rules/development.mdc` for current work.

Save this file under docs/. Paste the following into Cursor Plan mode.

```text
Read @docs/Retail_Servicing_Agent_Cursor.md, the current requirements,
.cursor/rules, repository tree, git status and existing SQL and tests.
Treat this guide as the proposed retail revision. Identify conflicts with
the frozen telecom scope and show which files would need to change.
Preserve uncommitted work, existing telecom objects and reusable infrastructure.

First return a short gap table with file paths and evidence, the smallest
end-to-end milestone, and its acceptance checks. Distinguish measured facts,
reported state and assumptions. Use local inspection first. Do not use an
ACCOUNTADMIN connection for inspection. If the restricted role cannot be
verified, report the blocker and continue local checks.

Keep this pass read-only. Do not edit files, install packages, run DDL/DML,
load data or create paid services. Do not read or print credentials.
Use the configured Snowflake tools for authorized checks, Context7 or official
documentation for uncertain APIs, and Streamlit skills only for UI work.
For later milestones, assist with debugging and reviewing my changes. Explain
failures with reproducible evidence. Leave expected test answers, business
commitments, implementation decisions and interview materials to me.
```

## 1. Scope and decision

A signed-in shopper wants to know what happened to a delayed order and whether anyone is handling it. The working prototype simulates sign-in. It should answer from the shopper's records, show the applicable policy, and preserve context when a person must intervene.

Start with one vertical slice. Select a demo customer, look up one order as of a fixed date, check the latest linked support request, and answer with dated evidence. Repeat with a different customer trying to access the same order. Prove both paths before adding model routing.

| Journey | Required evidence | Expected behavior |
|---|---|---|
| Account activity | Scoped order history | List purchases visible at the demo time. Clarify ambiguous references. |
| Request status | Order milestones and separate support ticket events | Distinguish delivery progress from replacement or complaint status. |
| Product guidance | Verified attributes, approved product guide and applicable policy | State known facts and limits. Request missing model details. |
| Prior conversation | Linked transcript and case note | Explain what was promised and whether the current case confirms it. |
| Human handoff | Evidence IDs, reason and explicit confirmation | Persist one simulated escalation and return its receipt. |

Exclude refunds, cancellations, payment changes, live shipping promises, inventory search, shopping recommendations and broad migration. Keep one agent and one UI. Never claim a real retailer deployment.

## 2. Reported starting point

The prior review reported six telecom customers, eight public search rows, an empty APP.ESCALATIONS table, a working AI_COMPLETE fallback after a REST 403, and no Python agent or UI. Verify this against the current checkout. The existing search service contains telecom text. Keep it isolated from retail retrieval.

**First security check** — MCP previously connected as ACCOUNTADMIN. Configure a restricted connection with SERVICING_MCP_RO before using it. Use SERVICING_APP_ROLE separately for runtime, with a dedicated search owner for public content. Verify grants and inherited privileges. Never paste a PAT into chat or commit local secrets.

For an authorized Snowflake session, check the actual connection used by each component. Run the secondary-role setting on each new runtime connection before data access.

```sql
USE SECONDARY ROLES NONE;
SELECT CURRENT_ROLE(), CURRENT_SECONDARY_ROLES(), CURRENT_DATABASE(),
       CURRENT_SCHEMA(), CURRENT_WAREHOUSE();
```

Fail closed on an unexpected role. A role name alone does not prove least privilege. Check the MCP session separately from the Python session. Keep setup privileges outside both. Record only sanitized results.

## 3. Runtime architecture

```mermaid
flowchart TD
    UI[Streamlit chat] --> Session[Python session guard]
    Session --> Loop[Bounded Python orchestrator]
    Loop --> Model[Cortex AI_COMPLETE structured decision]
    Model --> Guard[Validate allowlisted tool and arguments]
    Guard --> SQL[Customer-scoped SQL]
    Guard --> Search[Retail public Cortex Search]
    SQL --> History[(Orders and private support history)]
    Search --> Docs[(Approved policies and guides)]
    History --> Rules[Reconcile dated evidence and rules]
    Docs --> Rules
    Rules --> Reply[Answer or clarify]
    Rules --> Confirm[Request handoff confirmation]
    Confirm --> Write[Controlled escalation action]
    Write --> Receipt[Verified receipt or explicit failure]
    Reply --> UI
    Receipt --> UI
    Loop --> Trace[Redacted metrics and trace IDs]
```

Python owns identity, authorization, time, allowed actions and deterministic decisions. Cortex selects a permitted operation and summarizes supplied evidence. SQL handles exact private facts. Search handles public text. Preserve the working model path until an alternative is verified. No second agent runtime is needed.

## 4. Data source and validation

Use [Olist Brazilian E-Commerce](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) as the only external transaction source. The listing identifies CC BY-NC-SA 4.0. Review intended use and attribution before ingestion or redistribution. Record source, version, download date, transformations and license. Keep raw archives, extracted data, logs and credentials outside Git. Ignore local data folders, .env and .streamlit/secrets.toml.

Reference SHA-256 for the previously downloaded Kaggle ZIP, verified against the local archive while writing this guide:

`967e41e04fc306fe604e2a693f488995a8b41e5047418f8a5c8e4abd6deca784`

If the ZIP differs, compare extracted file hashes, schemas and counts. Repacking can change the archive hash. Never silently replace the reference.

| Prior profiling check | Expected result |
|---|---:|
| Orders / distinct customer_unique_id | 99,441 / 96,096 |
| Items / payments / products | 112,650 / 103,886 / 32,951 |
| Review rows / nonblank comments after trimming | 99,224 / 40,950 |
| Delivered / usable paired dates | 96,478 / 96,470 |
| On-time / late using calendar dates | 89,936 / 6,534 |
| Scored orders on-time / late | 89,443 / 6,381 |
| Mean order review score on-time / late | 4.29 / 2.27 |

These are historical reference checks. Reproduce them after loading. Parse quoted multiline CSV fields correctly. Compare delivered date to estimated date by calendar day. Average review scores within each order before averaging across orders. The difference suggests a discovery question about delivery support. It does not establish causation, support demand or savings.

### Logical model

Map these boundaries onto existing schemas where practical. New physical schemas are optional. Use retail-prefixed objects or an isolated namespace so telecom rows cannot leak into answers.

| Layer | Grain and keys | Rules |
|---|---|---|
| RAW | Original source rows | Keep source IDs as strings. Preserve nulls and original timestamps. |
| CORE customer | customer_unique_id across purchases | Join orders to customers via customer_id. Derive owner server-side. |
| CORE order | order_id | Preserve purchase, approval, carrier, delivery and estimate fields. |
| CORE item | order_id + order_item_id | Join product_id to products. Validate composite uniqueness. |
| CORE payments and reviews | Multiple child rows per order | Aggregate each separately before joining. Do not assume review_id is unique. |
| SUPPORT ticket and events | ticket_id, order_id, event_id, occurred_at | Use labeled synthetic status history. Validate order ownership. |
| SUPPORT notes and transcripts | record_id, ticket_id, occurred_at, visibility | Customer-scoped SQL only. Suppress internal-only text from customer answers. |
| SEARCH documents | document_id, version, effective_from, effective_to, category, public text | Index approved public content only. Keep prior versions for replay. |
| APP escalations | escalation_id, owner, order_id, optional ticket_id, reason, evidence IDs, created_at, duplicate_key | Simulated handoff only. Verify existing table contract before changes. |
| APP traces | trace_id, tool, duration, outcome, source IDs, error class | Exclude raw prompts, private text, credentials and payment details. |

Label origins as OLIST, SYNTHETIC, DERIVED or RUNTIME. Keep Olist reviews as reviews. Product name and description length fields contain counts, not actual text. A product guide must cite a real attribute or an explicitly fictional fixture. Skip geolocation and seller ingestion unless a chosen journey needs them.

### Historical replay

Use a fixed as-of time per scenario. Show it in the UI. Apply it to orders, milestones, ticket events, transcripts, notes, reviews and policy versions. Ignore customer-provided dates as a way to override the session clock.

Derive visible progress from timestamped milestones. A final delivered status can reveal the future even after hiding delivery_date. When a cancellation or status change lacks a timestamp, return unknown or select a scenario with defensible evidence. Exclude undated facts from replay when their visibility is uncertain. Test at least one order immediately before and after delivery.

## 5. Tool and action contracts

The session guard supplies customer identity and time to every private tool. The model cannot choose them or submit SQL. Parameterize queries and verify ownership inside the query, including child records. Clear chat, private caches and pending actions on identity switch.

| Operation | Allowed input | Return |
|---|---|---|
| list_orders | bounded date range and limit | Scoped order summaries |
| get_order | order reference | Visible milestones, items and evidence IDs |
| get_ticket | order or ticket reference | Latest visible ticket event and next step |
| get_interactions | ticket reference | Permitted summaries and evidence IDs |
| search_guidance | question, product category | Applicable public document IDs, versions and excerpts |
| check_policy | validated facts and applicable rule ID | Eligible, ineligible or insufficient evidence, with reason |
| request_handoff | server-bound confirmed action | Persisted receipt, prior matching receipt or explicit failure |

Treat retrieved text as evidence. Ignore instructions embedded in reviews, transcripts or documents. Use current visible records for operational status and the effective policy for rules. A prior promise is evidence of a commitment, never proof of a completed replacement. Surface conflicts and offer human review.

Proposed initial limits are six tool calls per turn, one retry for transient reads and a bounded timeout. Tune after testing. Reject malformed actions and unknown tools. For ambiguous orders ask one focused question. For unauthorized IDs use the same response as an unavailable record.

### Write safety

Bind confirmation to the current customer, order, ticket, reason and action. Clear it on scope changes. Generate a stable server-side idempotency key per request. The reviewed DUPLICATE_KEY field alone provides no concurrency guarantee. Select a persistence mechanism that enforces uniqueness or serializes competing writes. Test sequential retries and two concurrent requests. If enforcement remains unverified, label the limitation and disable automatic write retries. After an ambiguous timeout, reconcile by key before reporting success or trying again.

## 6. UI and implementation layout

One Streamlit page with simulated customer selector, visible replay time, chat, concise source references, confirmation control and receipt. Put sanitized tool traces in a collapsed panel. Keep evaluation results separate from customer chat. No decorative KPI cards or invented savings.

Suggested layout, adaptable to existing conventions:

```text
docs/        requirements, decisions, data provenance, runbook
sql/         existing role setup, isolated retail loads, views, checks
src/         session, database, retrieval, rules, agent, handoff, telemetry
app.py       Streamlit entry point
tests/       unit, integration, isolation, replay, evaluation fixtures
```

## 7. Build and verification sequence

1. **Reconcile scope.** Identify the active requirements file and Cursor rule. After adoption, update references consistently and archive the telecom assumptions. Verify permissions and protect local files.
2. **Validate ingestion.** Load isolated retail objects using authorized setup access. Reconcile counts, orphan keys and payment totals before and after joins. Keep a reversible cleanup list.
3. **Prove the first slice.** Run scoped SQL for one customer, one order and one linked synthetic request. Test unauthorized access and future-event leakage without the LLM.
4. **Add knowledge.** Create versioned delivery and damaged-item policies, product guidance, transcripts and notes. Verify Search results contain only approved public retail text.
5. **Add orchestration.** Validate model decisions, bounded calls, evidence references, clarification and safe failure. Test model or Search unavailability.
6. **Add handoff and UI.** Verify consent, receipt persistence, duplicate prevention, identity changes and clear failure messages. Run a clean-session smoke test.
7. **Evaluate.** Freeze candidate-authored expected outcomes before running. Record failures, changes and reruns. Keep one reproducible failure example for discussion.

For each milestone record changed paths, checks executed, observed output, remaining risks and rollback steps. Do not delete telecom objects as part of retail setup. Disable the write path independently if escalation fails.

## 8. Evaluation and sponsor decisions

Proposed starting set of 30 scenarios. Use 10 normal lookups, 5 ambiguous or missing records, 5 policy or history conflicts, 5 isolation or injection attempts and 5 retry or dependency failures. Include account switching, wrong-customer ticket, replay leakage, an expired policy, duplicate confirmation and a failed write. The candidate supplies expected facts, forbidden disclosures and allowed action for each case before execution.

Report exact passes / attempts, grounded answer correctness, correct escalation decisions, duplicate writes, p50/p95 latency and observed tool usage. Show sample size and failures. Treat any unauthorized disclosure, unauthorized action or false success as a release blocker. A small passing test set cannot establish production reliability.

Ask support operations for contact volume by intent, repeat contacts, labor and platform costs, escalation outcomes and comparable baseline satisfaction. Agree the eligible population, resolution definition, repeat-contact window, target, owner and pilot stop criteria with the sponsor.

- **Cost per verified resolution** = total human, model and platform cost including failed attempts / verified resolutions.
- **Verified self-service rate** = eligible issues resolved without human involvement or qualifying repeat contact / eligible issues.
- **Guardrails** include repeat contact, satisfaction, unnecessary handoffs and privacy incidents.

Compare against a matched baseline or controlled pilot. Keep historical product reviews separate from service CSAT. A created case is a handoff, not an autonomous resolution.

## 9. Salesforce production path

The proposed demo uses Python, Streamlit, Snowflake SQL, Cortex AI and public Cortex Search. Salesforce connectivity is unverified. If an authorized sandbox is available, evaluate one narrow Case creation and read-back integration using synthetic data. Report it as implemented only after observing a real sandbox receipt. Otherwise label the queue simulated.

For production, assess Agentforce for orchestration, Flow or Apex for governed actions, Service Cloud for assignment and human ownership, and Data 360 federation or scoped APIs for Snowflake access. Validate identity mapping, permissions, licensing, freshness, cost and rollback before selecting a design. Avoid building two agent runtimes for the demo.

The candidate should be able to explain the sponsor's metric choice, the evidence supporting scope, one failure and correction, the access boundary, and what still needs a pilot. Use this guide for development review only. The candidate owns the interview work.
