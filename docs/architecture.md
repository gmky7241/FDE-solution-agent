# Architecture

This note describes the current telecom POC. It does not replace [requirements.md](requirements.md).

## Runtime flow

1. Streamlit loads a simulated session customer.
2. Python validates that customer against the demo allowlist in `config.py`.
3. Cortex `AI_COMPLETE` returns a structured tool route.
4. Python executes only allowlisted, customer-scoped tools.
5. Deterministic rules check isolation, conflict, high-risk requests, and human handoff.
6. The app returns a grounded answer, one clarification, a refusal, or a persisted simulated escalation.

## Package split

| Path | Responsibility |
|---|---|
| `streamlit_app.py` | One-page chat UI, selector, trace, receipt, session counts |
| `src/servicing_agent/config.py` | Connection name, role, warehouse, model, customer and tool allowlists |
| `src/servicing_agent/agent/orchestrator.py` | Bounded tool loop and turn outcome |
| `src/servicing_agent/agent/prompts.py` | Routing and answer prompts |
| `src/servicing_agent/agent/guardrails.py` | Deterministic isolation, conflict, and visibility rules |
| `src/servicing_agent/agent/state.py` | Trace helpers and Pydantic turn results |
| `src/servicing_agent/tools/` | Customer, ticket, knowledge, and escalation tools |
| `src/servicing_agent/services/` | Snowflake session checks, `AI_COMPLETE`, Cortex Search |
| `src/servicing_agent/models/` | Account, ticket, route, answer, and receipt contracts |
| `sql/` | Roles, synthetic telecom foundation, public Search service |

`streamlit_app.py` stays at the repository root so Streamlit can rerun the page script directly.

## Authorization

Private SQL always binds the session customer. Cortex Search is limited to the public corpus. Retrieved text is treated as data. Internal notes stay out of customer answers. The model cannot choose a different customer than the session selector.

## Data

The working foundation is the labeled synthetic telecom schema in `SERVICING_POC_DB.CORE`, `SEARCH`, and `APP`. See [data_foundation_review.md](data_foundation_review.md).

## Out of this increment

Salesforce, Agentforce, retail order tools, Olist ingestion, a CLI entry point, and a separate evaluation harness remain separate decisions. Target folders such as `scripts/`, `evals/`, and `ui/` are added only when that functionality exists.
