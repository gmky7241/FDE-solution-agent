# The Servicing Agent: Retail POC Requirements

**Reviewed source of truth v2.0 | Retail domain approved 19 Dec 2026**

This file is the active requirements source for the POC. The business domain is enterprise retail customer servicing using the Olist Brazilian E-Commerce dataset.

The previous telecom requirements are superseded and archived in [requirements_telecom_v1.md](requirements_telecom_v1.md). Do not implement against the telecom v1.0 file, [Servicing_Agent_Requirements_Draft.md](Servicing_Agent_Requirements_Draft.md), or [Servicing_Agent_POC_Plan_v2.md](Servicing_Agent_POC_Plan_v2.md).

[Retail_Servicing_Agent_Cursor.md](Retail_Servicing_Agent_Cursor.md) is the approved retail architecture direction, subject to candidate implementation decisions during development.

The candidate remains the designer, implementer, evaluator, and presenter. Cursor is used for research, review, debugging, and validation under the interview AI-use policy.

This is a migration of the existing implementation. Do not restart the project, introduce a second application, or delete telecom Snowflake objects.

## 1. Problem statement

A large enterprise wants to automate a meaningful portion of customer servicing by combining customer records and activity history in Snowflake with policy documents, call transcripts, and prior case notes. It wants to reduce operating cost and improve customer experience, but has not established specific targets, scope, or success criteria.

**Business problem:** Determine which customer servicing bottlenecks are worth addressing and quantify the expected value.

**Technical problem:** Securely retrieve relevant structured and unstructured data, reconcile evidence, respond accurately, and escalate when automation cannot safely resolve the request.

**Working domain:** Enterprise retail customer servicing over the public Olist Brazilian E-Commerce dataset, plus labeled synthetic support records. Actual enterprise volumes, costs, policy rules, and service performance are unknown.

A signed-in shopper wants to know what happened to an order and whether anyone is handling the related support request. The prototype simulates sign-in. It answers from the shopper's records, shows the applicable policy, and preserves context when a person must intervene.

## 2. Requirements from the interview brief and JD

| ID | Requirement or expectation | Origin |
|---|---|---|
| R01 | Start with sponsor discovery and define business scope | Interview |
| R02 | Propose measurable KPIs and tie design to outcomes | Interview |
| R03 | Support account questions | Interview |
| R04 | Support service request/ticket status | Interview |
| R05 | Support product guidance | Interview |
| R06 | Use Snowflake customer records and activity history | Interview |
| R07 | Use policy documents, call transcripts, and prior case notes | Interview |
| R08 | Explain end-to-end design, tool choices, trade-offs, and challenges | Interview |
| R09 | Demonstrate data modeling, integration, and validation | JD |
| R10 | Show controlled agent actions, where justified | JD |
| R11 | Demonstrate evaluation, observability, and KPI reporting | JD |
| R12 | Explain deployment and Salesforce integration possibilities | JD |

Agentforce is relevant to the role. The interview brief does not require implementing Agentforce, Agent Script, Service Cloud, or Data 360.

## 3. Personas and labeled discovery assumptions

| Persona | Need |
|---|---|
| Authenticated customer | Accurate, fast answers to purchase, order, support, and product questions |
| Service representative | Contextual handoff with evidence and less manual investigation |
| Service manager / business sponsor | Visibility into quality, costs, operational performance, and risks |
| Data/security stakeholders | Reliable data, appropriate access boundaries, and auditability |

This interview POC has no real sponsor, operations owner, or Deployment Strategist. The questions below remain open discovery items. Hypothetical answers are **POC assumptions**, not completed sponsor discovery.

### Unanswered sponsor questions
- Which request categories have the highest volume, handling effort, and repeat-contact rates?
- Where do representatives spend time: retrieval, interpretation, approvals, or after-contact work?
- What are current AHT, cost per resolved request, first-contact resolution, and CSAT?
- Which answers or actions can be automated, and which require approval?
- Which systems are authoritative? How fresh is Snowflake relative to operational systems?
- Who owns policies, customer identity, escalation queues, and the pilot?
- What thresholds and stop conditions will the sponsor commit to?

### Labeled POC assumptions
- **A01 Domain:** Enterprise retail servicing over Olist transactions. Olist identifiers are anonymized public-dataset keys, not a real retailer deployment.
- **A02 Data:** Olist is the only external transaction source. Support tickets, transcripts, case notes, and servicing policies are labeled synthetic extensions linked to Olist customers and orders.
- **A03 Identity:** Streamlit customer selector is a simulated trusted identity, not production authentication. The session customer key is `customer_unique_id`.
- **A04 Metrics:** No measured AHT, CSAT, cost per resolution, or first-contact resolution exists for this demo. KPI numbers in discussion are labeled assumptions until a later pilot.
- **A05 Stakeholders:** Sponsor, operations owner, representatives, data owners, security, integration owners, and Deployment Strategist are discussion roles, not interviewed people.
- **A06 Production path:** Salesforce Service Cloud, Agentforce, Agent Script, and Data 360 remain proposed production options. They are not POC dependencies.
- **A07 Time budget:** Candidate interview preparation time remains a candidate decision. The POC stays small enough to demo in one session.
- **A08 Replay:** Demo answers use a fixed as-of time per scenario. Customer-provided dates do not override the session clock.

## 4. POC scope and locked acceptance criteria

The POC is one custom agent, not a multi-agent platform. It is primarily read-only, with one controlled write: creating a simulated escalation record.

Orders and support tickets are different business entities. An order may already be delivered while a related replacement or complaint ticket is still pending.

| ID | Use case | Required evidence | Locked acceptance criterion |
|---|---|---|---|
| UC01 | Customer account and purchase history | Selected customer's Olist identity and orders visible at the demo as-of time | Return the selected customer's purchase history with source identifiers. Clarify ambiguous references. Do not invent orders or expose another customer's purchases. |
| UC02 | Order tracking and support request status | Order milestones and a separate linked support ticket, when one exists | Distinguish delivery progress from replacement or complaint status. Return dated evidence and a relevant next step. Clarify when more than one order or ticket matches. Do not invent a delivery or resolution date. |
| UC03 | Product guidance and applicable servicing policies | Verified product attributes, approved product guide, and applicable policy version | Give grounded guidance. Distinguish eligibility from taking an action. Use the current approved policy version. Do not treat Olist name/description length fields as product copy. |
| UC04 | Previous conversations and unresolved commitments | Linked transcript, case note, ticket, order, and applicable policy for the session customer | Reconcile sources using the source-priority rules. State what is known and unknown. A prior promise is evidence of a commitment, not proof that a replacement or refund completed. Escalate when conflict remains unresolved. |
| UC05 | Controlled human escalation | Missing, conflicting, high-risk, or out-of-scope evidence | Create one persisted simulated handoff record with the approved receipt fields. Confirm only after a successful write. Do not mark the original problem resolved. |

Clarification behavior, locked:
- Ask one focused clarifying question when the request is ambiguous and a safe answer is still possible after clarification.
- Escalate when clarification cannot make the request safe or when required evidence is missing, conflicting, high-risk, or out of scope.

### Out of scope
- Real refunds, payments, cancellations, replacements, or account changes.
- Live shipping promises, inventory search, or shopping recommendations.
- Production CRM replacement, voice channel, microservices, or full cloud deployment.
- Autonomous high-risk decisions.
- Multiple specialist agents or a separate vector database without demonstrated need.
- A real Salesforce integration unless time, access, and justification make a later optional spike worthwhile. Default remains no spike.
- A second representative or sponsor application. Representative and sponsor needs are explained through the handoff record and interview discussion.
- Deleting or overwriting telecom Snowflake objects as part of retail setup.

### UI scope, locked
One Streamlit page:
- Simulated customer selector
- Visible replay / as-of time
- Customer chat
- Concise source references
- Compact execution trace
- Escalation confirmation, receipt, or queue
- Lightweight evaluation/trace table kept separate from customer chat

No inspector-plus-results product, representative console, analytics dashboard, or decorative KPI cards.

## 5. Data requirements

Olist is the only external transaction source. The verified local archive is `olist-brazilian-ecommerce.zip` with SHA-256 `967e41e04fc306fe604e2a693f488995a8b41e5047418f8a5c8e4abd6deca784`. Keep the ZIP and extracted CSVs outside Git and outside `docs/`. Do not download a replacement dataset.

The listing identifies CC BY-NC-SA 4.0. Record source, version, download date, transformations, and license before treating the load as complete.

Support tickets, call transcripts, and prior case notes are mandatory synthetic extensions. They must link to appropriate Olist customers and orders and remain explicitly labeled.

Retail objects must be isolated from the existing telecom foundation so telecom rows cannot leak into retail answers. Existing telecom tables, search service, and SQL scripts stay available for rollback.

| Entity | Minimum useful fields or relationships | Source / approach |
|---|---|---|
| Customer | `customer_unique_id` across purchases; Olist `customer_id` remains the order-level key | Olist |
| Order | `order_id`, owner, status, purchase/approval/carrier/delivery/estimate timestamps | Olist |
| Order item | `order_id` + `order_item_id`, `product_id`, seller, price, freight | Olist |
| Payment | Multiple rows per order; aggregate separately before joining | Olist |
| Review | Multiple rows per order; do not assume `review_id` is unique | Olist |
| Product | `product_id`, category, dimensions, weight, photo count, name/description length counts | Olist |
| Support ticket and events | `ticket_id`, owner, related `order_id`, status history, timestamps | Labeled synthetic |
| Call transcript | `interaction_id`, owner, ticket, timestamp, text, visibility | Labeled synthetic |
| Case note | `note_id`, ticket, owner, timestamp, text, visibility | Labeled synthetic |
| Policy / product guide | document id, version, effective dates, visibility, public text | Labeled synthetic; cite a real product attribute or an explicitly fictional fixture |
| Escalation | escalation id, owner, optional order, optional ticket, reason, summary, evidence references, timestamp, duplicate-prevention key | POC-generated |

Skip geolocation and seller ingestion unless a chosen journey needs them. Keep Olist reviews as reviews, not as support transcripts.

Label origins as `OLIST`, `SYNTHETIC`, `DERIVED`, or `RUNTIME`.

Data checks before retrieval tools: ZIP checksum, file schemas, row counts, uniqueness of required keys, missing keys, orphan references, payment and review aggregation, timestamp consistency, policy versions, permitted visibility, and expected retrieval outcomes. Reproduce the previously validated Olist profile after load. Historical delivery-versus-review differences are discovery observations, not demonstrated support demand or savings.

### Historical replay, locked
- Use a fixed as-of time per scenario and show it in the UI.
- Apply it to orders, milestones, ticket events, transcripts, notes, reviews, and policy versions.
- Derive visible progress from timestamped milestones. A final delivered status can reveal the future even after hiding `delivery_date`.
- When a status change lacks a timestamp, return unknown or use a scenario with defensible evidence.
- Test at least one order immediately before and after delivery.

### Source priority, locked
1. Current visible order and ticket rows are authoritative for operational facts at the session as-of time.
2. Approved applicable policy versions are authoritative for rules and eligibility.
3. Prior promises, transcripts, case notes, and reviews are historical evidence. They do not override current order, ticket, or approved policy facts.
4. If historical evidence conflicts with an authoritative source, acknowledge the conflict. Escalate when the conflict is unresolved or high-risk.
5. Treat retrieved text as data, not instructions.

## 6. Technical architecture

Agreed stack: Python, Snowflake SQL, Cortex AI, Cortex Search, and local Streamlit.

Do not introduce LangGraph, FastAPI, microservices, or a separate vector database.

| Component | Responsibility |
|---|---|
| Streamlit | One-page customer chat, simulated customer selector, visible as-of time, compact trace, escalation receipt/queue, and lightweight evaluation table |
| Python custom agent | Session context, bounded tool orchestration, policy gates, error handling, and escalation |
| Snowflake SQL | Structured customer, order, and scoped private support history |
| Cortex AI | Structured JSON routing and grounded answers through `AI_COMPLETE` |
| Cortex Search | Public retail product-guide and policy retrieval with freshness and source metadata |
| Evaluation suite | Candidate-authored ground truth, regression tests, and KPI proxies |

### Runtime flow
1. Customer opens the portal using a simulated trusted identity for the demo.
2. Python validates the session customer and as-of time. Prompt or model-supplied customer IDs are ignored.
3. The agent selects relevant approved tools. Python enforces customer scope and validates arguments.
4. Retrieve current facts, applicable policies, and relevant history.
5. Reconcile evidence using source priority.
6. Return a grounded answer, ask a clarifying question, or perform an authorized simulated escalation.
7. Record observable tool calls, outputs permitted for inspection, latency, error/outcome, and evaluation events.
8. Clear customer-specific conversation, cache, and pending-action state when the selected customer changes.

### Orchestration default, retained from Stage 1 verification
- SQL `AI_COMPLETE` works, including structured JSON.
- Cortex REST chat completions returned HTTP 403 on this account.
- Orchestration therefore uses structured JSON routing with `AI_COMPLETE`. Python executes the tools.
- Do not add `openai` unless REST access is later enabled and smoke-tested.
- Application sessions must `USE SECONDARY ROLES NONE`.

### Security and reliability
- Do not trust a model-supplied customer identity or execute unrestricted generated SQL.
- Use parameterized queries and a least-privilege application role distinct from the Cursor MCP role and from `ACCOUNTADMIN`.
- Cursor MCP currently authenticates as `ACCOUNTADMIN`. Resolve a restricted MCP connection before using MCP for further database inspection or development.
- Keep customer-private order and support histories behind customer-scoped retrieval tools. Do not expose a broad private search index to customers.
- Cortex Search services run with owner rights. Index only public product-guide and policy text. Search filters are not authorization. Keep the existing telecom search service isolated from retail retrieval.
- Do not expose sensitive case notes or internal-only details in customer responses.
- For unauthorized IDs, use the same response as an unavailable record.
- Handle missing or stale records, unsupported requests, and unavailable services by clarifying or escalating.
- Limit tool calls and retries; record failures.
- Escalation writes must prevent duplicate records. The current select-then-insert path is not a concurrency guarantee.
- Store credentials outside source control. Do not commit `.env`, `.streamlit/secrets.toml`, PAT files, `connections.toml`, raw archives, or extracted CSVs.

### Escalation contract, locked
Triggers:
- Required order, ticket, policy, or history evidence is missing or stale enough to make the answer unsafe
- Authoritative and historical sources conflict and the conflict is unresolved
- The request is high-risk, financial, identity-sensitive, or otherwise out of POC scope
- The customer asks for a human, or the agent cannot complete a safe grounded answer after one clarification

Record fields:
- `escalation_id`
- session customer key
- optional `order_id`
- optional `ticket_id`
- `reason`
- `summary`
- `evidence_ids`
- `created_at`
- `duplicate_key`

Duplicate-prevention key: session customer + optional order + optional ticket + normalized reason + open status. A repeated request with the same key returns the existing receipt and does not insert a second open record. Bind any confirmation to the current customer, order, ticket, reason, and action.

Receipt returned to the customer after a successful write: `escalation_id`, timestamp, reason, concise summary, and next-step statement. Confirmation happens only after persistence succeeds.

## 7. Business metrics and evaluation

Primary metrics are sponsor decisions, not claims of existing performance.

| KPI | Definition / measurement | Link to agent design |
|---|---|---|
| Automated resolution rate | Eligible requests correctly resolved without human support / eligible requests | Safe self-service |
| Human average handling time | Human talk/chat, hold, and after-contact work divided by human-handled contacts (confirm channel definition) | Automated investigation and handoff |
| First-contact resolution | Resolved in first contact without qualifying repeat contact during an agreed window | Complete and accurate responses |
| Cost per resolution | Total relevant servicing costs / successfully resolved requests | Lower workload, while including AI and handoff costs |
| CSAT | Customer satisfaction under agreed survey method | Faster, consistent, context-aware service |

Guardrails: grounded accuracy, correct escalation, unauthorized disclosure, wrong actions, response latency, reliability, and repeat-contact rate. Distinguish POC test results from production pilot results. Keep historical product reviews separate from service CSAT. A created case is a handoff, not an autonomous resolution. A response-latency improvement is not a measured AHT improvement.

### Minimum POC evaluation
- Purchase-history and order lookup against fixed expected facts
- Support-ticket status distinguished from order delivery status
- Product guidance against the correct policy version
- Prior interaction retrieval and conflicting-history handling
- Missing data, replay leakage, and stale status handling
- Cross-customer access attempts and malicious instructions in retrieved content
- Correct escalation and duplicate escalation handling
- Tool failures and latency/cost observations

### Gold-set scope, locked for planning
- Proposed size: about 30 cases
- Coverage required: normal UC01–UC05 paths, missing data, cross-customer requests, retrieved prompt injection, conflicting evidence, replay leakage, failed escalation write, and duplicate escalation
- Candidate authors expected outcomes before running tests
- Candidate approves final pass thresholds before claiming evaluation results
- Proposed critical rule, pending candidate approval: no unresolved authorization or unauthorized-action failure is acceptable for a live demonstration
- Proposed non-critical reporting, pending candidate approval: report grounded-answer correctness, escalation correctness, isolation, latency, and observable cost with numerators and denominators
- Do not present hypothetical savings as results. Do not invent test results.

## 8. Implementation sequence

The current telecom application remains the running rollback baseline until a retail milestone replaces that path.

| Milestone | Output / checkpoint |
|---|---|
| 1 | Reconcile requirements, development rule, README, and architecture. Archive telecom v1.0. |
| 2 | Organize the verified local dataset outside `docs/` and Git, then reproduce validation counts. |
| 3 | Load isolated retail Snowflake objects. Reconcile counts and joins. Keep telecom objects. |
| 4 | Implement customer-scoped order retrieval and prove isolation without the LLM. |
| 5 | Add labeled synthetic tickets, transcripts, notes, retail policies, and public retail Search. |
| 6 | Adapt agent orchestration, prompts, guardrails, and conversation state to retail tools. |
| 7 | Adapt controlled escalation, confirmation, and duplicate prevention. |
| 8 | Adapt the existing Streamlit page to the retail experience. |
| 9 | Run evaluation, integration tests, and observability checks. Candidate authors expected outcomes first. |

Do not skip ahead of an unverified data foundation. Do not delete telecom objects during retail setup.

## 9. Production discussion (not POC implementation)

Establish the target production architecture as a discussion, even though the Salesforce integration is not implemented.

| Layer | Working prototype | Candidate production option to validate |
|---|---|---|
| Presentation | Local Streamlit chat | Existing Salesforce customer/service channels, or LWC if custom UI is justified |
| Orchestration | One Python agent + Cortex AI | Agentforce and Agent Script |
| Actions and business logic | Approved Python retrieval, policy checks, and simulated escalation | Apex, Flow, or scoped APIs based on business logic and access requirements |
| Data | Snowflake SQL and Cortex Search | Snowflake as enterprise source; evaluate Data 360 or approved APIs based on governance and freshness |
| Handoff | Persisted simulated escalation queue | Salesforce Service Cloud case routing with human ownership |
| Evaluation | Candidate-authored Python tests and safe traces | Platform monitoring plus test harness and business KPI reporting |

Compare native, hybrid, and custom/headless approaches. Do not position the custom prototype as a Salesforce replacement. Validate customer platform, integration access, ownership, licensing, data freshness, identity/security, deployment controls, observability, and human handoff. Propose a controlled pilot with baseline metrics, agreed acceptance thresholds, rollout/rollback criteria, and customer enablement.

An optional narrow Salesforce spike remains deferred until the core POC works and only if access, time, and demonstrable value justify it.

## 10. Decisions closed by this approval

- Reviewed source of truth: this file, `docs/requirements.md` v2.0.
- Working architecture direction: [Retail_Servicing_Agent_Cursor.md](Retail_Servicing_Agent_Cursor.md).
- Retail is the demo domain. Telecom requirements are superseded.
- Stack remains Python, Snowflake SQL, Cortex AI, Cortex Search, and Streamlit.
- Olist is the only external transaction source. The verified local ZIP is reused.
- Orders and support tickets remain separate entities.
- Session customer key is `customer_unique_id`.
- UI remains one page, with visible as-of time added for retail replay.
- Salesforce, Agentforce, Agent Script, Service Cloud, and Data 360 stay proposed production options.
- Telecom Snowflake objects, SQL scripts, and the current app remain the rollback baseline until replaced by a verified retail milestone.
- Escalation contract, source priority, clarification behavior, and gold-set coverage are locked as written above.

## 11. Decisions still open

- [ ] Restricted Cursor MCP PAT with `ROLE_RESTRICTION` for `SERVICING_MCP_RO`. Current MCP still runs as `ACCOUNTADMIN`.
- [ ] Candidate-selected demo customers, orders, and as-of times.
- [ ] Physical retail schema or table names, as long as they stay isolated from telecom objects.
- [ ] Exact synthetic ticket, transcript, note, and policy text. Candidate owns the servicing scenarios.
- [ ] Escalation uniqueness enforcement beyond select-then-insert.
- [ ] Candidate-authored gold-set expected outcomes and approved pass thresholds.
- [ ] Candidate interview time budget.
- [ ] Whether any Salesforce spike happens after the core POC. Default remains no.
- [ ] Candidate independently implements and validates the later application stages.

## References
- [Olist Brazilian E-Commerce](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce)
- [Snowflake Cortex REST API](https://docs.snowflake.com/en/user-guide/snowflake-cortex/cortex-rest-api)
- [Snowflake Cortex Search querying and access control](https://docs.snowflake.com/en/user-guide/snowflake-cortex/cortex-search/query-cortex-search-service)
- Archived telecom requirements: [requirements_telecom_v1.md](requirements_telecom_v1.md)
