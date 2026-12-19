# Servicing agent

Local proof of concept for a fictional telecom servicing agent. The app answers account, ticket, and product questions for one simulated customer, asks a clarifying question when needed, refuses cross-customer requests, and writes a simulated escalation when the request cannot be resolved safely.

The frozen requirements are in [docs/requirements.md](docs/requirements.md) (v1.0). The working plan is [docs/Servicing_Agent_POC_Plan_v2.md](docs/Servicing_Agent_POC_Plan_v2.md). Retail and Olist notes in `docs/` are proposed follow-on work and are not loaded by this app.

The stack is Python 3.13, Snowflake SQL, Cortex AI, Cortex Search, and Streamlit. Customer authorization is enforced in Python, outside the model.

## What the app does

One Streamlit page:

- Simulated customer selector
- Customer chat
- Compact execution trace
- Escalation receipt and open-handoff list
- Lightweight session evaluation table

Locked use cases:

| ID | Use case | Demo starting point |
|---|---|---|
| UC01 | Account inquiry | `CUST_1001` · “What is my plan and account status?” |
| UC02 | Ticket status | `CUST_1001` has two tickets; the app should clarify which one |
| UC03 | Product guidance | Ask about upgrade eligibility or roaming on the selected plan |
| UC04 | Unresolved follow-up | `CUST_1006` · prior full-month credit promise vs current outage policy |
| UC05 | Escalation | Missing, conflicting, high-risk, or human-handoff requests write one simulated receipt |

Changing the selected customer clears the chat.

## Architecture

```text
Streamlit page
    -> servicing_agent.agent   (route, tools, guardrails, turn result)
        -> servicing_agent.tools     (customer-scoped SQL and escalation write)
        -> servicing_agent.services  (Snowflake session, AI_COMPLETE, Cortex Search)
        -> servicing_agent.models    (Pydantic contracts)
```

Python owns identity, tool allowlisting, source priority, and the escalation write. Cortex `AI_COMPLETE` proposes a structured route and a grounded answer. Cortex Search indexes public product and policy text only.

Details: [docs/architecture.md](docs/architecture.md).

## Prerequisites

- Python 3.13
- [uv](https://docs.astral.sh/uv/)
- Snowflake account with the reviewed POC objects already created
- Named connection `servicing_app` in `~/.snowflake/connections.toml`
- Credentials stored outside this repository

The app session must use:

- connection name `servicing_app`
- role `SERVICING_APP_ROLE`
- warehouse `COMPUTE_WH`
- `USE SECONDARY ROLES NONE`

Streamlit opens that named Snowflake connection with `st.connection("servicing_app", type="snowflake")`. Copy `.env.example` to `.env` only if you need the Cursor Snowflake MCP settings. Do not commit `.env`, `connections.toml`, PAT files, or `.streamlit/secrets.toml`.

## Setup

```bash
uv sync
```

Apply SQL only with the reviewed setup role, in this order:

1. `sql/01_runtime_setup.sql`
2. `sql/02_data_foundation.sql`
3. `sql/03_public_search_service.sql`

The current filenames stay as reviewed. Do not rerun the data-foundation script against a live demo unless you intend to replace the synthetic telecom rows.

## Run

```bash
uv run streamlit run streamlit_app.py
```

`streamlit_app.py` is the Streamlit entry file. If it is present in the working directory, `uv run streamlit run` is enough.

Demo customers are `CUST_1001` through `CUST_1006`. Isolation pair: `CUST_1001` and `CUST_1002`. Conflict case: `CUST_1006` / `TKT_6001`.

## Quality checks

```bash
uv run ruff check .
uv run ruff format .
uv run pyright
uv run pytest
```

Unit tests cover guardrails and Pydantic contracts. Live retrieval and chat still need the Snowflake runtime.

## Layout

The target structure was `src/servicing_agent/` with agent, tools, services, models, tests, SQL, and docs. Files exist only where this telecom increment has working functionality.

```text
src/servicing_agent/
  config.py              Runtime constants
  agent/                 Orchestration, prompts, guardrails, turn state
  tools/                 Customer, ticket, knowledge, and escalation tools
  services/              Snowflake, Cortex AI, Cortex Search
  models/                Pydantic contracts
sql/                     Reviewed Snowflake setup, data, and Search scripts
tests/unit/              Guardrail and model tests
docs/                    Requirements, reviews, and architecture notes
streamlit_app.py         Streamlit entry point
pyproject.toml
uv.lock
.python-version
.env.example
```

Not created yet, because they have no working functionality in this increment:

- `src/servicing_agent/main.py`
- `src/servicing_agent/ui/chat.py` (page body stays in `streamlit_app.py`)
- retail `orders.py` / `order.py`
- `scripts/`, `evals/`, `data/`, observability modules
- empty `tests/integration/` and `tests/security/` folders

## Documentation

| File | Role |
|---|---|
| [docs/requirements.md](docs/requirements.md) | Frozen telecom requirements v1.0 |
| [docs/architecture.md](docs/architecture.md) | Current runtime and component split |
| [docs/Servicing_Agent_POC_Plan_v2.md](docs/Servicing_Agent_POC_Plan_v2.md) | Working development plan |
| [docs/stage1_runtime_verification.md](docs/stage1_runtime_verification.md) | Snowflake role, Cortex, and Search checks |
| [docs/data_foundation_review.md](docs/data_foundation_review.md) | Synthetic telecom foundation review |
| [docs/Servicing_Agent_Requirements_Draft.md](docs/Servicing_Agent_Requirements_Draft.md) | Superseded draft |
| [docs/Retail_Servicing_Agent_Cursor.md](docs/Retail_Servicing_Agent_Cursor.md) | Proposed retail follow-on, not adopted |

## Security notes

- The customer selector is simulated identity, not production sign-in.
- Prompt or model-supplied customer IDs are ignored. Private queries bind the session customer.
- Cortex Search indexes public product and policy text only. Search filters are not authorization.
- Internal case notes are withheld from customer-facing answers.
- Escalation is a simulated handoff. It does not mark the original issue resolved.

## Current limitations

- Cursor MCP is still a separate setup path from the app role.
- Duplicate escalation prevention is select-then-insert, so a concurrent race remains possible.
- The candidate gold-set evaluation file is not authored yet.
- Retail ingestion, order tools, and Olist scripts are not part of this working app.
- Salesforce, Agentforce, Agent Script, Service Cloud, and Data 360 remain proposed production options.
