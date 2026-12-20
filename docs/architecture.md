# Maple Payments architecture

The application has one runtime path: Streamlit calls the bounded Maple orchestrator, which retrieves authorized Snowflake records and approved public knowledge.

This document describes the implemented proof of concept. It is not a production design and does not claim measured business impact.

## Runtime architecture

```mermaid
flowchart TD
    UI[streamlit_app.py]
    Demo[ENTERPRISE_DEMO_SESSIONS simulated identity]
    Runtime[prepare_enterprise_session]
    Role[ENTERPRISE_SERVICING_APP_ROLE]
    Orch[run_enterprise_turn]
    Guard[Python authorization allowlist citations]
    Route[Deterministic route or AI_COMPLETE]
    SQL[enterprise.py reporter-scoped SQL]
    Know[knowledge_enterprise.py]
    Views[Customer-safe Snowflake views]
    Search[ENTERPRISE_KNOWLEDGE_SEARCH]
    Rel[Article relevance AI_COMPLETE]
    Answer[Deterministic answer or grounded AI_COMPLETE]
    Cite[validate_source_ids]
    Diag[summarize_turn diagnostics]

    UI --> Demo
    Demo --> Runtime
    Runtime --> Role
    UI --> Orch
    Orch --> Guard
    Guard --> Route
    Route --> SQL
    Route --> Know
    SQL --> Views
    Know --> Views
    Know --> Search
    Orch --> Rel
    Rel --> Answer
    Answer --> Cite
    Orch --> Diag
    Diag --> UI
    Cite --> UI
```

Python owns session identity, reporter authorization, tool allowlisting, article eligibility, citation checks, and deterministic rendering for straightforward factual requests. Cortex `AI_COMPLETE` proposes a structured route when needed and writes grounded answers when interpretation or synthesis is required. Cortex Search indexes approved public articles only. Search filters are not authorization.

## Request lifecycle

1. Streamlit binds a simulated `account_id` and `user_id` from `ENTERPRISE_DEMO_SESSIONS`. The model cannot choose or override those fields.
2. `open_enterprise_connection()` opens named connection `servicing_app`, then switches to `ENTERPRISE_SERVICING_APP_ROLE`, `COMPUTE_WH`, and `ENTERPRISE_SERVICING_DB` with secondary roles disabled.
3. `run_enterprise_turn()` rejects prompt-injection patterns, then chooses a deterministic route when the request is unambiguous, including an explicit article ID. Otherwise Cortex `AI_COMPLETE` returns a structured route.
4. Allowlisted tools retrieve only records owned by the selected reporter, plus approved public articles.
5. Retrieved articles are checked for relevance before they can support product guidance.
6. Straightforward account, ticket, conversation, unavailable-article, and insufficient-guidance answers are rendered in Python. Combined or interpretive answers use Cortex `AI_COMPLETE` with sanitized evidence.
7. Citation IDs are restricted to retrieved evidence. Customer-facing answers omit internal identifiers, stack traces, SQL, and quality-flag codes.
8. Developer diagnostics record intent, latency, tool outcomes, and hashed evidence references. Those rows are session observations, not evaluation scores.

## Snowflake structure

| Object | Purpose |
|---|---|
| `ENTERPRISE_SERVICING_DB` | Application database |
| `RAW` | Original Maple source JSON and load staging |
| `CRM.CUSTOMER_ACCOUNT_PROFILE` | Customer-safe account fields |
| `CRM.CUSTOMER_USER_MEMBERSHIP` | Active customer membership |
| `SUPPORT.CUSTOMER_TICKETS` | Reporter tickets |
| `SUPPORT.CUSTOMER_PUBLIC_COMMENTS` | Public ticket comments |
| `KNOWLEDGE.PUBLIC_ARTICLES` | Published public articles |
| `KNOWLEDGE.APPROVED_ARTICLES` | Allowlisted `ART-001` through `ART-054` |
| `SEARCH.PUBLIC_KNOWLEDGE_CORPUS` | Search source chunks |
| `SEARCH.ENTERPRISE_KNOWLEDGE_SEARCH` | Approved article search service |
| `ENTERPRISE_SERVICING_APP_ROLE` | Least-privilege runtime role |
| `COMPUTE_WH` | Application warehouse |

`SERVICING_POC_DB` remains in Snowflake and is unused by this application.

Customer-safe account fields are account name, type, industry, country, region, and status. Ticket access requires active customer membership and `REPORTER_ID` equal to the session user. Account membership does not grant access to every ticket in the organization.

## Data relationships

- A customer user belongs to one account through `CRM.CUSTOMER_USER_MEMBERSHIP`.
- A ticket belongs to one account and one reporter.
- Public comments belong to a ticket conversation and are labeled Customer or Support from the reporter identity.
- Knowledge articles are independent of tickets. The application does not infer ticket-to-article relationships from shared keywords.
- Ticket status is the loaded dataset snapshot. Historical status events are not available.

## Authorization

Authorization runs outside the LLM:

- Tools receive a trusted `EnterpriseSession`. They do not accept account, user, or scope arguments.
- Membership must be an active customer on the selected account.
- Ticket, conversation, and latest-update tools also require reporter ownership.
- Unauthorized and nonexistent tickets return the same unavailable result.
- Restricted and nonexistent article IDs return the same unavailable result: `I could not find that article.`
- Internal comments, confidential CRM fields, transcripts, engineering records, and `ART-055` stay out of customer answers.

## Routing and tools

Deterministic routing covers unambiguous ticket IDs, open or solved listings, conversation requests, account questions, product phrases, explicit article IDs without a ticket ID, and live human or escalation requests.

Historical questions about what a representative previously said, a previous conversation, or a previous escalation are conversation requests. They are not live handoffs.

Live requests to speak with a person or escalate currently return that this prototype cannot submit a live handoff. Persistent escalation is not implemented.

Allowlisted tools:

- `get_account_profile`
- `list_my_tickets`
- `get_ticket_details`
- `get_ticket_conversation`
- `get_latest_ticket_update`
- `list_available_product_guidance`
- `get_knowledge_article`
- `search_product_guidance`

## Retrieval, grounding, and citations

SQL retrieval uses parameterized queries against customer-safe views. Cortex Search uses `SNOWFLAKE.CORTEX.SEARCH_PREVIEW` against `ENTERPRISE_SERVICING_DB.SEARCH.ENTERPRISE_KNOWLEDGE_SEARCH`, then reloads each hit through the allowlisted article lookup.

If a customer names an article ID, the orchestrator looks up that ID and does not fall through to general search.

Product answers distinguish:

- unavailable article
- insufficient supporting knowledge
- product guidance currently unavailable
- technical retrieval failure

Grounded answers may use only supplied evidence. Citation IDs must come from retrieved account, ticket, comment, or approved article identifiers.

## Error handling and session isolation

Customer-facing errors stay generic:

- request failure: `I couldn’t check your records. Please try again.`
- unauthorized or missing ticket: `I could not find that ticket for the selected session.`
- unavailable article: `I could not find that article.`
- inconsistent ticket details: some recorded details are inconsistent; the snapshot is reported as stored

Raw exceptions, SQL, database identifiers, and quality-flag codes stay in diagnostics or logs.

Changing the simulated session clears conversation history, diagnostics, and ticket context. Follow-up ticket references are valid only inside the current session scope.

## Observability

Each turn records routing, SQL, search, relevance, and answer latency, plus model-call count and tool outcomes. Streamlit shows those rows only inside collapsed Developer diagnostics.

## Verification results

These results are from the final POC verification on branch `fix/maple-demo-readiness`, baseline commit `c0fdeb06b75823cf77b76b09428dd385cd5e8fee`.

- Offline gates at baseline: `39 passed, 2 skipped`.
- Offline gates after the freeze changes: `47 passed, 2 skipped`.
- Live Cortex Search corpus: 54 approved articles, 56 indexed chunks, `ART-055` excluded, no private-pattern hits.
- New RAG verification run: `ok=True`, 30/30 cases.
- Live agent verification: `ok=True`, 18/18 cases.
- Live integration tests with Search resumed: 2 passed.
- After verification, Search indexing and serving were both `SUSPENDED`.
- A later restricted-article recheck returned `I could not find that article.` for both `ART-055` and `ART-999`, with no model calls.

These are operational checks. They are not a scored enterprise-accuracy, CSAT, containment, or ROI measurement.

## Known limitations

- Simulated customer authentication.
- Synthetic Enterprise-Bench dataset.
- Snapshot ticket status.
- Limited authorized transcript coverage. Transcripts are not granted to the application role.
- No persistent human escalation.
- No measured production business impact.
- Cortex Search must be resumed before a live product-search demonstration.
- Some source ticket subjects contain doubled quotation marks from the fixture.
