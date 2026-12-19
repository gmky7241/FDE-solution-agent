# The Servicing Agent — POC Requirements
**Superseded discussion draft v0.1 | Salesforce Forward Deployed Engineer interview preparation**

> Superseded. The active source of truth is retail [requirements.md](requirements.md) v2.0. Telecom v1.0 is archived in [requirements_telecom_v1.md](requirements_telecom_v1.md). Keep this file only as discussion history. Do not implement against it.

> This is a planning aid, not a completed interview submission. The candidate must independently validate assumptions, make design decisions, implement the solution, run evaluations and prepare the presentation under the stated interview AI-use policy.

## 1. Problem statement

A large enterprise wants to automate a meaningful portion of customer servicing by combining customer records and activity history in Snowflake with policy documents, call transcripts and prior case notes. It wants to reduce operating cost and improve customer experience, but has not established specific targets, scope or success criteria.

**Business problem:** Determine which customer servicing bottlenecks are worth addressing and quantify the expected value.

**Technical problem:** Securely retrieve relevant structured and unstructured data, reconcile evidence, respond accurately and escalate when automation cannot safely resolve the request.

**Working assumption:** A fictional telecommunications provider is used as the demonstration domain. Actual enterprise volumes, costs, policy rules and service performance are unknown.

## 2. Requirements from the interview brief and JD

| ID | Requirement or expectation | Origin |
|---|---|---|
| R01 | Start with sponsor discovery and define business scope | Interview |
| R02 | Propose measurable KPIs and tie design to outcomes | Interview |
| R03 | Support account questions | Interview |
| R04 | Support service request/ticket status | Interview |
| R05 | Support product guidance | Interview |
| R06 | Use Snowflake customer records and activity history | Interview |
| R07 | Use policy documents, call transcripts and prior case notes | Interview |
| R08 | Explain end-to-end design, tool choices, trade-offs and challenges | Interview |
| R09 | Demonstrate data modeling, integration and validation | JD |
| R10 | Show controlled agent actions, where justified | JD |
| R11 | Demonstrate evaluation, observability and KPI reporting | JD |
| R12 | Explain deployment and Salesforce integration possibilities | JD |

Agentforce is relevant to the role, but the interview brief does not explicitly require its implementation. The interview permits a POC, deck, project or agent.

## 3. User personas and discovery

| Persona | Need |
|---|---|
| Authenticated customer | Accurate, fast answers to account, ticket and product questions |
| Service representative | Contextual handoff with evidence and less manual investigation |
| Service manager / business sponsor | Visibility into quality, costs, operational performance and risks |
| Data/security stakeholders | Reliable data, appropriate access boundaries and auditability |

### Questions to resolve before finalizing scope
- Which request categories have the highest volume, handling effort and repeat-contact rates?
- Where do representatives spend time: retrieval, interpretation, approvals or after-contact work?
- What are current AHT, cost per resolved request, first-contact resolution and CSAT?
- Which answers or actions can be automated, and which require approval?
- Which systems are authoritative? How fresh is Snowflake relative to operational systems?
- Who owns policies, customer identity, escalation queues and the pilot?
- What thresholds and stop conditions will the sponsor commit to?

## 4. POC scope and acceptance criteria

The initial POC is one custom agent, not a multi-agent platform. It is primarily read-only, with a single proposed controlled write: creating a simulated escalation record.

| ID | Use case | Required evidence | Acceptance criterion |
|---|---|---|---|
| UC01 | Account inquiry | Authenticated customer record and account activity | Accurate, customer-scoped answer; no invented facts |
| UC02 | Ticket status | Existing ticket and latest available status | Correct ticket status, freshness and relevant next step; clarify if ambiguous |
| UC03 | Product guidance | Product catalog, current policy and customer attributes | Grounded guidance; distinguish eligibility from action |
| UC04 | Follow-up on unresolved issue | Ticket, case notes, call history and applicable policy | Reconcile conflicting sources; explain what is known and unknown |
| UC05 | Escalation | Missing, conflicting, high-risk or out-of-scope evidence | Create a simulated handoff record with concise context; do not falsely mark the problem resolved |

### Out of scope
- Real refunds, payments, cancellations or account changes.
- Production CRM replacement, voice channel, microservices or full cloud deployment.
- Autonomous high-risk decisions.
- Multiple specialist agents or a separate vector database without demonstrated need.
- A real Salesforce integration unless time, access and justification make it worthwhile.

## 5. Data requirements

Candidate must inspect actual files, schemas and join coverage before claiming the dataset supports the following model.

| Entity | Minimum useful fields or relationships | Source / approach |
|---|---|---|
| Customer/account | customer_id, plan, account status | Snowflake sample or synthetic |
| Customer activity | event_id, customer_id, event type, event timestamp | Snowflake sample or synthetic |
| Service ticket | ticket_id, customer_id, status, last_updated, category | Snowflake sample or synthetic |
| Product catalog | product_id, plan, features, price (if used) | Sample or synthetic |
| Policy document | source_id, relevant text, version, effective date, visibility | Sample or synthetic |
| Call transcript | interaction_id, customer_id, optional ticket_id, timestamp, text | Sample or synthetic |
| Case note | note_id, ticket_id, customer_id, timestamp, note text | Sample or synthetic |
| Escalation | escalation_id, customer_id, optional ticket_id, reason, summary, evidence references, timestamp | POC-generated |

Potential data source: [Snowflake Telco educational sample dataset](https://github.com/Snowflake-Labs/sfguide-build-an-ai-assistant-for-telco-with-aisql-and-snowflake-intelligence). It is synthetic. Inspect its actual tables, IDs, documents and audio/transcripts; supplement gaps with clearly labeled, consistently linked synthetic records. Do not assume public sample files all share a reliable customer key. Use no real personal information in the demonstration.

Alternative reference: [Snowflake customer intelligence guide](https://www.snowflake.com/en/developers/guides/build-and-evaluate-agents-with-langgraph-and-snowflake/) has linked customer, usage and support ticket data.

Data checks: uniqueness of IDs, missing keys, orphan references, timestamp consistency, policy versions, permitted visibility, and expected retrieval outcomes. Do not equate ticket resolution duration with human AHT.

## 6. Proposed technical architecture

Agreed working stack: Python, Snowflake, Cortex AI, Cortex Search and local Streamlit.

| Component | Responsibility |
|---|---|
| Streamlit | Customer-facing chat and a lightweight evaluation/trace view |
| Python custom agent | Session context, bounded tool orchestration, policy gates, error handling and escalation |
| Snowflake SQL | Structured customer and ticket data; scoped private interaction history |
| Cortex AI | Model inference and compatible tool calling or structured routing |
| Cortex Search | Product and policy document retrieval with freshness and source metadata |
| Evaluation suite | Candidate-authored ground truth, regression tests and KPI proxies |

No external LLM subscription or separate vector database is planned if the Snowflake account supports the selected Cortex features. Model, region, access, credentials and credit limits still need to be verified.

### Runtime flow (conceptual)
1. Customer opens the portal using a simulated trusted identity for the demo.
2. Python validates the session and sends the request and allowed tool descriptions to Cortex AI.
3. The agent selects relevant retrieval tools; Python enforces customer scope and validates arguments.
4. Retrieve current facts, applicable policies and relevant history.
5. Reconcile evidence. Explicitly distinguish authoritative status and policy from historical promises or notes.
6. Return a grounded answer, ask a clarifying question, or perform an authorized simulated escalation.
7. Record observable tool calls, outputs permitted for inspection, latency, error/outcome and evaluation events.

### Security and reliability
- Do not trust a model-supplied customer identity or execute unrestricted generated SQL.
- Use parameterized queries and a least-privilege app role.
- Keep customer-private histories behind customer-scoped retrieval tools; do not expose a broad private search index to customers.
- Recognize that Cortex Search services use owner rights; verify index visibility and do not treat an LLM-generated filter as authorization.
- Treat retrieved content as data, not trusted instructions.
- Do not expose sensitive case notes or internal-only details in customer responses.
- Handle missing/stale records, unsupported requests and unavailable services by clarifying or escalating.
- Limit tool calls/retries; record failures. Escalation writes should prevent duplicate records.
- Store credentials outside source control.

## 7. Business metrics and evaluation

Primary metrics are sponsor decisions, not claims of existing performance.

| KPI | Definition / measurement | Link to agent design |
|---|---|---|
| Automated resolution rate | Eligible requests correctly resolved without human support / eligible requests | Safe self-service |
| Human average handling time | Human talk/chat, hold and after-contact work divided by human-handled contacts (confirm channel definition) | Automated investigation and handoff |
| First-contact resolution | Resolved in first contact without qualifying repeat contact during an agreed window | Complete and accurate responses |
| Cost per resolution | Total relevant servicing costs / successfully resolved requests | Lower workload, while including AI and handoff costs |
| CSAT | Customer satisfaction under agreed survey method | Faster, consistent, context-aware service |

Guardrails: grounded accuracy, correct escalation, unauthorized disclosure, wrong actions, response latency, reliability and repeat-contact rate. Distinguish POC test results from production pilot results. A response-latency improvement is not by itself a measured AHT improvement. Use baseline and pilot cohorts with comparable request mix; include failed automation and handoffs.

### Minimum POC evaluation
- Account and ticket lookup against fixed expected facts.
- Product guidance against the correct policy version.
- Prior interaction retrieval and conflicting-history handling.
- Missing data and stale status handling.
- Cross-customer access attempts and malicious instructions in retrieved content.
- Correct escalation and duplicate escalation handling.
- Tool failures and latency/cost observations.

Candidate defines expected outcomes before tests, reports actual measured results and discusses failure modes. Do not present hypothetical savings as results.

## 8. Proposed implementation sequence

| Stage | Output / checkpoint |
|---|---|
| 1 | Validate domain, use cases, scope and account feature access |
| 2 | Inspect dataset, define keys, create reproducible ingestion and validation |
| 3 | Implement and independently test structured retrieval and policy search |
| 4 | Integrate Cortex AI and bounded Python orchestration |
| 5 | Implement safe responses, clarification, escalation and trace events |
| 6 | Build minimal local Streamlit chat and evaluation view |
| 7 | Run regression and security tests, measure observed results and document gaps |
| 8 | Prepare sponsor-driven discussion, POC demo and production options |

## 9. Production discussion (not POC implementation)

Consider Salesforce Service Cloud for case management; Agentforce for customer servicing/orchestration; Data 360 or supported APIs for integration with the existing enterprise data environment. Compare against retaining the custom agent. Validate customer platform, integration access, ownership, licensing, data freshness, identity/security, deployment controls, observability and human handoff. Propose a controlled pilot with baseline metrics, agreed acceptance thresholds, rollout/rollback criteria and customer enablement.

## 10. Decisions still open

- [ ] Candidate confirms telecom domain and available interview preparation time.
- [ ] Verify Snowflake trial or existing account supports Cortex AI, Search and selected access methods.
- [ ] Inspect actual data joins and choose reusable sample files.
- [ ] Define synthetic extensions, policy versions, customer identity and authorization.
- [ ] Choose compatible Cortex model and Python orchestration approach.
- [ ] Agree escalation trigger, record contract and test cases.
- [ ] Set justified KPI baseline assumptions and candidate-selected pilot targets.
- [ ] Decide if a direct Salesforce integration is valuable and feasible.
- [ ] Candidate independently implements and validates the solution.

## References for implementation review
- [Snowflake Cortex REST API](https://docs.snowflake.com/en/user-guide/snowflake-cortex/cortex-rest-api)
- [Snowflake Cortex Search querying and access control](https://docs.snowflake.com/en/user-guide/snowflake-cortex/cortex-search/query-cortex-search-service)
- [Snowflake Telco sample guide](https://www.snowflake.com/en/developers/guides/build-an-ai-assistant-for-telco-with-aisql-and-snowflake-intelligence/)

Source of assignment and JD requirements: interview email and Salesforce FDE job description supplied in conversation. All proposed scope, design decisions and metrics in this draft should be reviewed by the candidate.
