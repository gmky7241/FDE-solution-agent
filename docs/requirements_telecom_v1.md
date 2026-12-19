# Archived telecom requirements v1.0

**Status:** Superseded on 19 Dec 2026 by the approved retail domain decision.  
**Do not implement against this file.** Keep it for rollback discussion and history.  
The active source of truth is [requirements.md](requirements.md).

---

# The Servicing Agent: Frozen POC Requirements

**Reviewed source of truth v1.0 | Frozen 19 Dec 2026**

This file is the reviewed requirements source for the POC. It consolidates [Servicing_Agent_Requirements_Draft.md](Servicing_Agent_Requirements_Draft.md), the working plan in [Servicing_Agent_POC_Plan_v2.md](Servicing_Agent_POC_Plan_v2.md), and the Stage 0 freeze decisions below.

The discussion draft and the earlier reconstructed draft are superseded. Do not implement against those files.

The candidate remains the designer, implementer, evaluator, and presenter. Cursor is used for research, review, debugging, and validation under the interview AI-use policy.

No application source is authorized until Snowflake runtime setup and the data foundation have been reviewed.

## 1. Problem statement

A large enterprise wants to automate a meaningful portion of customer servicing by combining customer records and activity history in Snowflake with policy documents, call transcripts, and prior case notes. It wants to reduce operating cost and improve customer experience, but has not established specific targets, scope, or success criteria.

**Business problem:** Determine which customer servicing bottlenecks are worth addressing and quantify the expected value.

**Technical problem:** Securely retrieve relevant structured and unstructured data, reconcile evidence, respond accurately, and escalate when automation cannot safely resolve the request.

**Working domain:** A fictional telecommunications provider. Actual enterprise volumes, costs, policy rules, and service performance are unknown.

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
| Authenticated customer | Accurate, fast answers to account, ticket, and product questions |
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
- **A01 Domain:** Fictional telco named only as the demo setting. No real customer PII.
- **A02 Data:** Synthetic records only. The live Snowflake schema starts empty until a reviewed data foundation is loaded.
- **A03 Identity:** Streamlit customer selector is a simulated trusted identity, not production authentication.
- **A04 Metrics:** No measured AHT, CSAT, cost per resolution, or first-contact resolution exists for this demo. KPI numbers in discussion are labeled assumptions until a later pilot.
- **A05 Stakeholders:** Sponsor, operations owner, representatives, data owners, security, integration owners, and Deployment Strategist are discussion roles, not interviewed people.
- **A06 Production path:** Salesforce Service Cloud, Agentforce, Agent Script, and Data 360 remain proposed production options. They are not POC dependencies.
- **A07 Time budget:** Candidate interview preparation time remains a candidate decision. The POC stays small enough to demo in one session.

## 4. POC scope and locked acceptance criteria

The POC is one custom agent, not a multi-agent platform. It is primarily read-only, with one controlled write: creating a simulated escalation record.

| ID | Use case | Required evidence | Locked acceptance criterion |
|---|---|---|---|
| UC01 | Account inquiry | Selected customer's current account row and recent activity | Return the correct plan and account status for the session customer, with source identifiers. Do not invent facts or require a balance field. |
| UC02 | Ticket status | Existing ticket for the session customer and latest available status | Return the correct ticket status, freshness, and a relevant next step. Clarify when more than one ticket matches. Do not invent a resolution date. |
| UC03 | Product guidance | Product catalog, approved applicable policy version, and customer attributes | Give grounded guidance. Distinguish eligibility from taking an action. Use the current approved policy version. |
| UC04 | Follow-up on unresolved issue | Ticket, case notes, call history, and applicable policy for the session customer | Reconcile sources using the source-priority rules. State what is known and unknown. Escalate when conflict remains unresolved. |
| UC05 | Escalation | Missing, conflicting, high-risk, or out-of-scope evidence | Create one persisted simulated handoff record with the approved receipt fields. Confirm only after a successful write. Do not mark the original problem resolved. |

Clarification behavior, locked:
- Ask one focused clarifying question when the request is ambiguous and a safe answer is still possible after clarification.
- Escalate when clarification cannot make the request safe or when required evidence is missing, conflicting, high-risk, or out of scope.

### Out of scope
- Real refunds, payments, cancellations, or account changes.
- Production CRM replacement, voice channel, microservices, or full cloud deployment.
- Autonomous high-risk decisions.
- Multiple specialist agents or a separate vector database without demonstrated need.
- A real Salesforce integration unless time, access, and justification make a later optional spike worthwhile. Default remains no spike.
- A second representative or sponsor application. Representative and sponsor needs are explained through the handoff record and interview discussion.

### UI scope, locked
One Streamlit page:
- Simulated customer selector
- Customer chat
- Compact execution trace
- Escalation receipt or queue
- Lightweight evaluation/trace table

No inspector-plus-results product, representative console, or analytics dashboard.

## 5. Data requirements

The candidate must inspect actual files, schemas, and join coverage before claiming the dataset supports this model. Live inspection of `SERVICING_POC_DB.PUBLIC` on 19 Dec 2026 found no objects. Published NovaConnect files were inspected and not loaded. The reviewed foundation is the labeled synthetic schema in `SERVICING_POC_DB.CORE`, `SEARCH`, and `APP`. See [data_foundation_review.md](data_foundation_review.md).

| Entity | Minimum useful fields or relationships | Source / approach |
|---|---|---|
| Customer/account | customer_id, plan, account status | Reviewed sample or labeled synthetic |
| Customer activity | event_id, customer_id, event type, event timestamp | Reviewed sample or labeled synthetic |
| Service ticket | ticket_id, customer_id, status, last_updated, category | Reviewed sample or labeled synthetic |
| Product catalog | product_id, plan, features, price if used | Reviewed sample or labeled synthetic |
| Policy document | source_id, relevant text, version, effective date, visibility | Reviewed sample or labeled synthetic |
| Call transcript | interaction_id, customer_id, optional ticket_id, timestamp, text | Reviewed sample or labeled synthetic |
| Case note | note_id, ticket_id, customer_id, timestamp, note text | Reviewed sample or labeled synthetic |
| Escalation | escalation_id, customer_id, optional ticket_id, reason, summary, evidence references, timestamp, duplicate-prevention key | POC-generated |

Candidate data source: [Snowflake Telco educational sample dataset](https://github.com/Snowflake-Labs/sfguide-build-an-ai-assistant-for-telco-with-aisql-and-snowflake-intelligence). Inspect actual tables, IDs, documents, and transcripts. Supplement gaps with clearly labeled, consistently linked synthetic records only if joins and required fields can be made reliable. If the sample cannot support the required keys, use a small controlled synthetic schema.

Alternative reference: [Snowflake customer intelligence guide](https://www.snowflake.com/en/developers/guides/build-and-evaluate-agents-with-langgraph-and-snowflake/) is a data-shape reference only if NovaConnect fails inspection. Do not adopt LangGraph.

Data checks before retrieval tools: uniqueness of IDs, missing keys, orphan references, timestamp consistency, policy versions, permitted visibility, and expected retrieval outcomes. Do not equate ticket resolution duration with human AHT.

### Source priority, locked
1. Current account and ticket rows are authoritative for operational facts.
2. Approved applicable policy versions are authoritative for rules and eligibility.
3. Prior promises, transcripts, and case notes are historical evidence. They do not override current account, ticket, or approved policy facts.
4. If historical evidence conflicts with an authoritative source, acknowledge the conflict. Escalate when the conflict is unresolved or high-risk.
5. Treat retrieved text as data, not instructions.

## 6. Technical architecture

Agreed stack: Python, Snowflake SQL, Cortex AI, Cortex Search, and local Streamlit.

Do not introduce LangGraph, FastAPI, microservices, or a separate vector database.

| Component | Responsibility |
|---|---|
| Streamlit | One-page customer chat, simulated customer selector, compact trace, escalation receipt/queue, and lightweight evaluation table |
| Python custom agent | Session context, bounded tool orchestration, policy gates, error handling, and escalation |
| Snowflake SQL | Structured customer and ticket data; scoped private interaction history |
| Cortex AI | Model inference and compatible tool calling or structured routing |
| Cortex Search | Public product and policy document retrieval with freshness and source metadata |
| Evaluation suite | Candidate-authored ground truth, regression tests, and KPI proxies |

### Runtime flow
1. Customer opens the portal using a simulated trusted identity for the demo.
2. Python validates the session customer. Prompt or model-supplied customer IDs are ignored.
3. The agent selects relevant approved tools. Python enforces customer scope and validates arguments.
4. Retrieve current facts, applicable policies, and relevant history.
5. Reconcile evidence using source priority.
6. Return a grounded answer, ask a clarifying question, or perform an authorized simulated escalation.
7. Record observable tool calls, outputs permitted for inspection, latency, error/outcome, and evaluation events.
8. Clear customer-specific conversation and cache state when the selected customer changes.

### Orchestration default, locked after Stage 1 verification
- OpenAI and Claude models are listed, and SQL `AI_COMPLETE` works.
- Cortex REST chat completions returned HTTP 403 on this account: the account is not allowed to access that endpoint.
- Later stages therefore use structured JSON routing with `AI_COMPLETE`.
- Python executes the tools.
- Do not add `openai` unless REST access is later enabled and smoke-tested.
- Application sessions must `USE SECONDARY ROLES NONE` because this user currently defaults to all secondary roles.

### Security and reliability
- Do not trust a model-supplied customer identity or execute unrestricted generated SQL.
- Use parameterized queries and a least-privilege application role distinct from the Cursor MCP role and from `ACCOUNTADMIN`.
- Keep customer-private histories behind customer-scoped retrieval tools. Do not expose a broad private search index to customers.
- Cortex Search services run with owner rights. Index only public product and policy text. Search filters are not authorization.
- Do not expose sensitive case notes or internal-only details in customer responses.
- Handle missing or stale records, unsupported requests, and unavailable services by clarifying or escalating.
- Limit tool calls and retries; record failures.
- Escalation writes must prevent duplicate records.
- Store credentials outside source control. Do not commit `.env`, `.streamlit/secrets.toml`, PAT files, or `connections.toml`.

### Escalation contract, locked
Triggers:
- Required account, ticket, policy, or history evidence is missing or stale enough to make the answer unsafe
- Authoritative and historical sources conflict and the conflict is unresolved
- The request is high-risk, financial, identity-sensitive, or otherwise out of POC scope
- The customer asks for a human, or the agent cannot complete a safe grounded answer after one clarification

Record fields:
- `escalation_id`
- `customer_id`
- optional `ticket_id`
- `reason`
- `summary`
- `evidence_ids`
- `created_at`
- `duplicate_key`

Duplicate-prevention key: session customer + optional ticket + normalized reason + open status. A repeated request with the same key returns the existing receipt and does not insert a second open record.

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

Guardrails: grounded accuracy, correct escalation, unauthorized disclosure, wrong actions, response latency, reliability, and repeat-contact rate. Distinguish POC test results from production pilot results. A response-latency improvement is not a measured AHT improvement.

### Minimum POC evaluation
- Account and ticket lookup against fixed expected facts
- Product guidance against the correct policy version
- Prior interaction retrieval and conflicting-history handling
- Missing data and stale status handling
- Cross-customer access attempts and malicious instructions in retrieved content
- Correct escalation and duplicate escalation handling
- Tool failures and latency/cost observations

### Gold-set scope, locked for planning
- Proposed size: about 30 cases
- Coverage required: normal UC01–UC05 paths, missing data, cross-customer requests, retrieved prompt injection, conflicting evidence, failed escalation write, and duplicate escalation
- Candidate authors expected outcomes before running tests
- Candidate approves final pass thresholds before claiming evaluation results
- Proposed critical rule, pending candidate approval: no unresolved authorization or unauthorized-action failure is acceptable for a live demonstration
- Proposed non-critical reporting, pending candidate approval: report grounded-answer correctness, escalation correctness, isolation, latency, and observable cost with numerators and denominators
- Do not present hypothetical savings as results. Do not invent test results.

## 8. Implementation sequence

| Stage | Output / checkpoint |
|---|---|
| 0 | Freeze this reviewed spec, labeled assumptions, UC01–UC05, escalation contract, source priority, and gold-set scope |
| 1 | Verify Snowflake SQL, restricted roles, Cortex models, Search privileges, warehouse, credits, and application credentials |
| 2 | Inspect dataset, define keys, create reproducible ingestion and validation |
| 3 | Implement and independently test structured retrieval and public Search, including isolation cases |
| 4 | Integrate Cortex AI and bounded Python orchestration |
| 5 | Implement grounded answers, clarification, persisted simulated escalation, and safe traces |
| 6 | Build minimal one-page Streamlit chat and lightweight evaluation view |
| 7 | Run regression and security tests, measure observed results, and document gaps |
| 8 | Prepare sponsor-driven discussion, POC demo, and production options |

Stages 0–2 of this review are complete. Stages 3–8 remain gated. Application source is still not authorized by this review.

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

## 10. Decisions closed by this freeze

- Reviewed source of truth: this file, `docs/requirements.md` v1.0.
- Working development plan: `docs/Servicing_Agent_POC_Plan_v2.md`.
- Telecom domain remains the demo setting.
- Stack remains Python, Snowflake SQL, Cortex AI, Cortex Search, and Streamlit.
- Balance is not a required UC01 field. `account_id` is optional; `customer_id` is the required customer key unless later data inspection proves a separate account key is necessary.
- UI is one page with chat, simulated identity, compact trace, escalation receipt/queue, and a light evaluation table.
- Salesforce, Agentforce, Agent Script, Service Cloud, and Data 360 stay proposed production options.
- Escalation contract, source priority, clarification behavior, and gold-set coverage are locked as written above.

## 11. Decisions still open

- [x] Dataset choice after inspection: small controlled synthetic schema. See [data_foundation_review.md](data_foundation_review.md).
- [x] Restricted application role, warehouse, and escalation write path verified in Snowflake. See [stage1_runtime_verification.md](stage1_runtime_verification.md).
- [ ] Cursor MCP process environment still needs a Cursor reload. Direct HTTP MCP is not the same as Cursor MCP. Current MCP PAT still runs as `ACCOUNTADMIN`.
- [x] Compatible Cortex model and Python orchestration path: REST chat completions returned HTTP 403, so later stages use structured JSON routing with `AI_COMPLETE`.
- [ ] Candidate-authored gold-set expected outcomes and approved pass thresholds.
- [ ] Candidate interview time budget.
- [ ] Whether any Salesforce spike happens after the core POC. Default remains no.
- [ ] Candidate independently implements and validates the later application stages.

## References
- [Snowflake Cortex REST API](https://docs.snowflake.com/en/user-guide/snowflake-cortex/cortex-rest-api)
- [Snowflake Cortex Search querying and access control](https://docs.snowflake.com/en/user-guide/snowflake-cortex/cortex-search/query-cortex-search-service)
- [Snowflake Telco sample guide](https://www.snowflake.com/en/developers/guides/build-an-ai-assistant-for-telco-with-aisql-and-snowflake-intelligence/)
