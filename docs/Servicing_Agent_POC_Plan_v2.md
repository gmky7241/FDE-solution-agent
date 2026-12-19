---
name: Servicing Agent POC v2
overview: "Confirm sponsor assumptions, scope and the Salesforce production direction, then follow a gated POC sequence: Snowflake verification, dataset inspection, retrieval tools, one Python agent, minimal Streamlit, and measured evaluation. No application code until the requirements file is reviewed and connectivity is confirmed."
todos:
  - id: freeze-requirements
    content: Freeze the selected requirements draft, point the development rule at it, and record POC assumptions, escalation contract, source priority, and gold-set scope.
    status: pending
  - id: verify-snowflake
    content: Configure the existing Snowflake account locally and verify SQL, restricted role, Cortex models, Search privileges, warehouse, and credits. Do not paste secrets into chat.
    status: pending
  - id: inspect-dataset
    content: Inspect live sample tables, documents, and joins, then choose NovaConnect plus labeled supplements or a small synthetic schema.
    status: pending
  - id: retrieval-tools
    content: Implement and independently test customer-scoped SQL retrieval and public policy Search, including isolation cases.
    status: pending
  - id: agent-loop
    content: Add one bounded Python agent loop using the verified Cortex path, with Python-enforced tools, clarification, and simulated escalation.
    status: pending
  - id: streamlit-eval
    content: Build minimal Streamlit chat with simulated identity and compact traces, then run the gold set and document measured results.
    status: pending
  - id: production-and-delivery
    content: Validate the proposed Salesforce integration architecture, delivery milestones, pilot gates, adoption, and scope boundaries; distinguish demonstrated and proposed capabilities.
    status: pending
isProject: false
---

# Servicing Agent POC Plan v2

**Status:** Superseded for domain and sequencing by [requirements.md](requirements.md) v2.0. Kept as the telecom-era working plan.

Working planning aid for candidate review. The candidate owns requirements, implementation, evaluation and presentation; use development assistants for documentation, review, debugging and validation under the interview AI-use policy.

## Verdict on the draft

[docs/Servicing_Agent_Requirements_Draft.md](docs/Servicing_Agent_Requirements_Draft.md) is a better working spec than [docs/requirements.md](docs/requirements.md). It matches the interview brief, keeps the POC to one custom agent, drops unsupported fields such as balance, and already states the Cortex Search owner-rights risk.

It is still a discussion draft. Do not treat it as finalized until the freeze step below.

What already looks good:
- One read-only agent plus one simulated escalation write
- Customer-scoped SQL for private history
- Public policy Search, with owner-rights called out
- Evaluation before claiming business impact
- Salesforce integration distinguished from the working POC; the production direction needs to be established early.

What still needs to be tightened before code:
- Two requirement files exist, and [.cursor/rules/development.mdc](.cursor/rules/development.mdc) still points at `docs/requirements.md`
- Keep discovery questions and document hypothetical answers separately as labeled POC assumptions; do not simulate completed sponsor discovery.
- Orchestration is still “tool calling or structured routing”
- Escalation triggers, idempotency, and record fields are not yet a contract
- Evaluation has test types, but no gold-set size or pass rules

## Recommended approach

Keep the draft’s stack: Python, Snowflake SQL, Cortex AI, Cortex Search, local Streamlit. Do not add LangGraph, FastAPI, microservices, or a separate vector database. Keep Salesforce-native implementation outside the initial build; explicitly establish the target production architecture before implementation.

```mermaid
flowchart TD
  customer[CustomerChat] --> session[PythonSessionGuard]
  session --> router[CortexIntentOrToolChoice]
  router --> pyTools[ApprovedPythonTools]
  pyTools --> sql[CustomerScopedSQL]
  pyTools --> search[PublicPolicySearch]
  sql --> reconcile[EvidenceReconciliation]
  search --> reconcile
  reconcile --> answer[GroundedAnswerOrClarify]
  reconcile --> escalate[SimulatedEscalation]
```

Architecture defaults:
- Streamlit holds a simulated customer selector in session state. Python ignores any customer ID from the prompt or model. Clear customer-specific conversation and cache state when switching customers; this is not production authentication.
- Private account, activity, tickets, transcripts, and case notes are retrieved only through parameterized, customer-scoped SQL.
- Cortex Search indexes public product and policy text only. Search filters are not authorization.
- Python owns tool allowlists, argument validation, bounded retries and steps, isolation checks, and one controlled escalation write. Keep the Cursor MCP read-only role distinct from the application runtime role; restrict writes to the approved escalation record or action interface.
- After model verification: use Cortex REST tool calling only if an OpenAI or Claude model is available; otherwise use structured JSON routing with `AI_COMPLETE`. Either way, Python executes the tools.
- One Streamlit page: selector, chat, compact trace. Evaluation can be a small table or separate lightweight view, not a dashboard product.
- KPI discussion uses labeled assumptions. Measured POC results stay separate.

Better than copying either Snowflake quickstart:
- NovaConnect is telco-relevant; verify the earlier concern about weak joins, generated tickets, and lack of versioned policies against actual data before accepting those claims.
- The LangGraph customer-intelligence guide has cleaner `customer_id` joins, but it is not telco and it pushes multi-agent LangGraph. Use it only as a data-shape reference if NovaConnect fails inspection.
- Preferred path: inspect the live account after connectivity, then choose NovaConnect plus labeled supplements, or a small controlled synthetic schema.

## Stage 0: Freeze requirements

After you approve this plan, update the working spec only. No app source yet.

- Make [docs/Servicing_Agent_Requirements_Draft.md](docs/Servicing_Agent_Requirements_Draft.md) the reviewed source, or copy the approved content into [docs/requirements.md](docs/requirements.md) and point the development rule at that file.
- Record POC assumptions for the unanswered sponsor questions: fictional telco, synthetic data, no measured AHT/CSAT.
- Lock acceptance criteria for UC01-UC05, including clarification and escalation behavior.
- Define the escalation record: `escalation_id`, `customer_id`, optional `ticket_id`, reason, summary, evidence IDs, timestamp, and a duplicate-prevention key.
- Define source priority: use authoritative current account and ticket rows for operational facts, and approved applicable policy versions for rules. Treat prior promises and case notes as historical evidence; acknowledge conflicting commitments and escalate when appropriate.
- Set a proposed gold set target, about 30 cases. Candidate authors expected outcomes before running tests and approves acceptance thresholds; cover missing data, cross-customer requests, retrieved prompt injection, conflicting evidence and failed/duplicate escalation.
- Add `.streamlit/secrets.toml` to [.gitignore](.gitignore).

## Stage 0 additions — business discovery and scope ownership

The business need is to reduce cost and improve customer experience, not simply deploy an agent. Prioritize requests by volume, handling effort, automation risk and data readiness.

- Identify the business sponsor, support operations owner, representatives, data owners, security, integration owners and Deployment Strategist. Confirm scope, decision authority and dependencies with them.
- Agree a primary business outcome, such as cost per successfully resolved request, plus self-service resolution and human AHT. Define first-contact resolution, repeat-contact windows, CSAT and safety guardrails.
- Document baseline measurement, proposed targets and pilot measurement methods. The fictional telecom data cannot establish actual customer performance.
- Set SOW-style boundaries: account questions, ticket status, product guidance, historical context and controlled escalation. Real financial/account changes, broad data migrations, unrelated CRM work and identity replatforming remain out of scope.
- Address scope changes through the sponsor and delivery team. If milestone risk or a missed capability appears, surface the issue early, explain options and agree a recovery plan rather than overpromising.

## Stage 1: Verify the existing Snowflake account

Cursor MCP connectivity has been reported as established. Verify the actual application runtime separately through approved credentials and permissions. Do not paste a PAT into chat.

Verify, and record actual results:
- Database connectivity and SQL execution
- Restricted development role
- Cortex AI model availability
- Whether REST tool calling is available for an OpenAI or Claude model
- Cortex Search create and query privileges
- Warehouse and credits

If Cortex AI or Search is unavailable, diagnose the blocker and obtain approval before changing the scope. Do not invent capabilities or results.

## Stage 2: Inspect data, then choose the schema

Inspect actual tables, IDs, documents, and join coverage before claiming support.

Decide only after inspection:
- Reuse NovaConnect objects that join cleanly
- Supplement gaps with labeled synthetic records
- Or replace the sample with a small synthetic schema that already has the required keys

Required entities remain those in section 5 of the draft: customer/account, activity, ticket, product, versioned policy, transcript, case note, escalation.

## Stages 3-7: Build only after the gates above

- Stage 3: Implement and independently test SQL retrieval and public policy Search, including cross-customer attempts.
- Stage 4: Add one bounded Python loop around the verified Cortex path.
- Stage 5: Add grounded answers, clarification, escalation, and safe traces. Demonstrate an actual persisted simulated escalation, confirmation only after a successful write, a receipt with approved context, and duplicate prevention.
- Stage 6: Add minimal Streamlit chat, escalation receipt or queue, and lightweight evaluation/trace view; no full representative console or analytics product.
- Stage 7: Run the gold set, record measured accuracy, isolation, escalation, latency, and cost. Report numerators/denominators and failures. Do not present response latency as human AHT or synthetic test automation as production containment.

The first POC validates the data and servicing pattern. The production approach below should shape the design from Stage 0, even if the Salesforce integration is not implemented.

## Remaining defaults if you approve this plan

- Telecom remains the demo domain.
- The first demo is customer chat, simulated identity, compact trace, and a small evaluation set.
- Representative and sponsor needs are explained in the handoff record and interview discussion, without a second app.
- A small Salesforce integration spike is optional only if time, platform access, and demonstrable value justify it after the core POC works; clearly label it as implemented or proposed.
- You remain the designer and implementer; Cursor is used for review, docs checks, debugging, and validation.


## Target Salesforce production architecture

Do not position the custom prototype as a replacement for Salesforce. Compare native, hybrid and custom/headless approaches and explain why the chosen POC proves the relevant technical and business assumptions.

| Layer | Working prototype | Candidate production option to validate |
|---|---|---|
| Presentation | Local Streamlit chat | Existing Salesforce customer/service channels or LWC if custom UI is justified |
| Orchestration | One Python agent + Cortex AI | Agentforce and Agent Script |
| Actions and business logic | Approved Python retrieval, policy checks and simulated escalation | Apex, Flow or scoped APIs based on business logic and access requirements |
| Data | Snowflake SQL and Cortex Search | Snowflake as enterprise source; evaluate Data 360 or approved APIs/integration options based on governance and freshness |
| Handoff | Persisted simulated escalation queue | Salesforce Service Cloud case routing with human ownership |
| Evaluation | Candidate-authored Python tests and safe traces | Platform monitoring plus test harness and business KPI reporting |

The candidate must verify actual platform capabilities and integration prerequisites before claiming support. Decide at kickoff whether the preferred production approach is Salesforce-native or hybrid, based on existing customer systems, cost, data access, maintainability, service ownership and customer adoption.

An optional narrow Salesforce integration experiment may be justified only with access and time. Do not build two full agent runtimes. Clearly label proposed versus working features.

## Evaluation and business-value gates

| Metric | POC evidence | Production pilot measurement |
|---|---|---|
| Grounded answer correctness | Compare with independently prepared expected facts and policies | Audited representative sample |
| Automated resolution | Correct eligible cases resolved without human action; report eligible and overall denominators separately | Verified resolutions and qualifying repeat-contact checks |
| Human AHT | Demonstrate reduced manual investigative steps, or conduct a labeled timed comparison | Comparable channel and request mix; include after-contact and handoff work |
| Cost per resolution | Measure observable AI/tool usage and estimate with labeled assumptions | Human, AI, integration and failed-attempt costs per successful resolution |
| Escalation | Correct routing, persisted record, duplicate handling and action failure | Successful assignment and outcome |
| Safety | Cross-customer, incorrect action, policy failure and injection tests | Monitor and stop rollout on agreed critical failures |

Set pass thresholds in Stage 0 with justification. No unresolved critical authorization or unauthorized-action failure should be treated as acceptable for a live demonstration or pilot. The POC is not proof of business savings at enterprise scale.

## Proposed enterprise engagement plan

Illustrative 12-week delivery model; confirm actual duration, resources and milestones with stakeholders. This is separate from the short POC build.

| Period | Delivery focus | Exit criteria |
|---|---|---|
| Weeks 1–2 | Discovery, baseline, prioritized use cases, scope/SOW, data and access readiness | Sponsor-approved scope, outcomes and dependency owners |
| Weeks 3–4 | Data contracts, integration options, prototype and architecture decisions | Verified sources and approved technical direction |
| Weeks 5–7 | Implement selected Salesforce or hybrid capability, actions and controls | Functional and security gates |
| Weeks 8–9 | Evaluation, controlled pilot, representative enablement and feedback | Quality/safety gates and pilot measurement |
| Weeks 10–11 | Phased rollout, monitoring, remediation and operational ownership | Agreed rollout and rollback criteria |
| Week 12 | Handoff, customer enablement, KPI readout and follow-on backlog | Customer ownership and documented limitations |

## Presentation readiness

The candidate prepares the presentation independently. Be ready to explain:
- The difference between an LLM and an agent (tools, state and controlled execution), and prompt versus context engineering (instructions versus relevant, authorized evidence).
- Problem discovery, business value, priorities, constraints and why each technical decision was made.
- End-to-end data, retrieval and action flow; live observed results, failures and learnings.
- Salesforce production options, security, ownership, pilot measurement and deployment trade-offs.
- What was demonstrated versus proposed and what is explicitly out of scope.

Use the assigned 25–35 minute presentation window and reserve time for the business and deployment discussion rather than filling it with a demo.
