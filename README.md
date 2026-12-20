# Servicing agent

Local proof of concept for enterprise retail customer servicing. The approved domain is retail, using the Olist Brazilian E-Commerce dataset plus labeled synthetic support records.

The active requirements are in [docs/requirements.md](docs/requirements.md) (v2.0). The approved architecture direction is [docs/Retail_Servicing_Agent_Cursor.md](docs/Retail_Servicing_Agent_Cursor.md). Telecom requirements v1.0 are archived in [docs/requirements_telecom_v1.md](docs/requirements_telecom_v1.md).

The current running application is still the telecom baseline. Retail requirements are active. Olist is loaded into isolated `RAW_RETAIL` tables and `RETAIL` views. Retail order tools and Milestone 5 support/knowledge tools are implemented and not yet wired into orchestration. Telecom objects are kept for rollback.

The stack is Python 3.13, Snowflake SQL, Cortex AI, Cortex Search, and Streamlit. Customer authorization is enforced in Python, outside the model.

## Intended retail behavior

One Streamlit page, after the retail milestones land:

- Simulated customer selector
- Visible replay / as-of time
- Customer chat
- Compact execution trace
- Escalation receipt and open-handoff list
- Lightweight session evaluation table

Locked retail use cases:

| ID | Use case |
|---|---|
| UC01 | Customer account and purchase history |
| UC02 | Order tracking and support request status |
| UC03 | Product guidance and applicable servicing policies |
| UC04 | Previous conversations and unresolved commitments |
| UC05 | Controlled human escalation |

Orders and support tickets are separate entities. Changing the selected customer clears the chat.

## Current telecom baseline

Until a verified retail milestone replaces it, the app still answers telecom account, ticket, and product questions for `CUST_1001` through `CUST_1006`.

| ID | Current telecom demo starting point |
|---|---|
| UC01 | `CUST_1001` · “What is my plan and account status?” |
| UC02 | `CUST_1001` has two tickets; the app should clarify which one |
| UC04 | `CUST_1006` · prior full-month credit promise vs current outage policy |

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
- Snowflake account with the existing POC roles and telecom objects
- Named connection `servicing_app` in `~/.snowflake/connections.toml`
- Credentials stored outside this repository
- Verified local Olist ZIP and extracted CSVs under ignored `data/raw/` and `data/processed/`

The app session must use:

- connection name `servicing_app`
- role `SERVICING_APP_ROLE`
- warehouse `COMPUTE_WH`
- `USE SECONDARY ROLES NONE`

Streamlit opens that named Snowflake connection with `st.connection("servicing_app", type="snowflake")`. Copy `.env.example` to `.env` only if you need the Cursor Snowflake MCP settings. Do not commit `.env`, `connections.toml`, PAT files, `.streamlit/secrets.toml`, raw archives, or extracted CSVs.

Cursor MCP currently authenticates as `ACCOUNTADMIN`. Do not use MCP for further database inspection or development until a restricted `SERVICING_MCP_RO` connection is verified.

## Setup

```bash
uv sync
```

Existing telecom SQL, kept for rollback:

1. `sql/01_runtime_setup.sql`
2. `sql/02_data_foundation.sql`
3. `sql/03_public_search_service.sql`

Do not rerun the telecom data-foundation script against a live demo unless you intend to replace the synthetic telecom rows.

Retail ingestion is documented in [docs/retail_ingestion.md](docs/retail_ingestion.md). The first load was executed with `servicing_setup`. Use that reviewed setup connection for any later retail load, not `servicing_app` and not Cursor MCP.

Prepare and validate the verified local Olist files. Do not download a replacement dataset.

```bash
uv run python scripts/prepare_olist_data.py
uv run python scripts/validate_olist.py
uv run python scripts/preflight_olist_load.py
```

`prepare_olist_data.py` copies the verified ZIP into ignored `data/raw/` and extracts CSVs into ignored `data/processed/olist-brazilian-ecommerce/`. The original Downloads archive is left in place. `validate_olist.py` writes `data/processed/olist_validation_report.json`, does not call Snowflake, and exits nonzero when validation fails. `preflight_olist_load.py` is required before any later retail load: it reruns validation and fails if dataset integrity tests fail or are skipped.

## Run

```bash
uv run streamlit run streamlit_app.py
```

`streamlit_app.py` is the Streamlit entry file. If it is present in the working directory, `uv run streamlit run` is enough.

## Quality checks

```bash
uv run ruff check .
uv run ruff format .
uv run pyright
uv run pytest
```

Unit tests cover telecom guardrails and Pydantic contracts. Dataset integrity tests skip when the local Olist working copies are absent, unless `REQUIRE_OLIST_DATA=1` is set. Live retrieval and chat still need the Snowflake runtime.

## Layout

```text
src/servicing_agent/
  config.py              Runtime constants
  agent/                 Orchestration, prompts, guardrails, turn state
  tools/                 Customer, ticket, knowledge, and escalation tools
  services/              Snowflake, Cortex AI, Cortex Search
  models/                Pydantic contracts
sql/                     Telecom setup plus retail ingestion, retrieval grants, and support setup
scripts/                 Local Olist and support validation, load, reconciliation, and restore
tests/unit/              Guardrail, model, and retail SQL contract tests
tests/data/              Local Olist integrity tests
tests/integration/       Optional retail Snowflake retrieval and isolation tests
docs/                    Requirements, reviews, and architecture notes
data/raw/                Ignored verified Olist ZIP working copy
data/processed/          Ignored extracted CSVs and validation report
data/synthetic/          Candidate-authored support fixture templates
knowledge/               Candidate-authored policy and product-guide templates
evals/                   Blank scenario and expected-outcome templates
streamlit_app.py         Streamlit entry point
pyproject.toml
uv.lock
.python-version
.env.example
```

Not created yet, because candidate business content is still pending:

- retail Search service `RETAIL_POLICY_SEARCH`
- authored support scenarios, policy text, and gold-set answers

## Documentation

| File | Role |
|---|---|
| [docs/requirements.md](docs/requirements.md) | Active retail requirements v2.0 |
| [docs/Retail_Servicing_Agent_Cursor.md](docs/Retail_Servicing_Agent_Cursor.md) | Approved retail architecture direction |
| [docs/architecture.md](docs/architecture.md) | Target retail flow and current telecom baseline |
| [docs/retail_ingestion.md](docs/retail_ingestion.md) | Reviewed Milestone 3 load, reconciliation, and rollback steps |
| [docs/retail_retrieval.md](docs/retail_retrieval.md) | Milestone 4 retail retrieval tools, grants, and verification |
| [docs/retail_support_knowledge_plan.md](docs/retail_support_knowledge_plan.md) | Milestone 5 support history and public knowledge plan |
| [docs/retail_support_knowledge.md](docs/retail_support_knowledge.md) | Milestone 5 support and knowledge infrastructure runbook |
| [docs/requirements_telecom_v1.md](docs/requirements_telecom_v1.md) | Archived telecom requirements v1.0 |
| [docs/stage1_runtime_verification.md](docs/stage1_runtime_verification.md) | Snowflake role, Cortex, and Search checks |
| [docs/data_foundation_review.md](docs/data_foundation_review.md) | Synthetic telecom foundation review |
| [docs/Servicing_Agent_POC_Plan_v2.md](docs/Servicing_Agent_POC_Plan_v2.md) | Superseded telecom working plan |
| [docs/Servicing_Agent_Requirements_Draft.md](docs/Servicing_Agent_Requirements_Draft.md) | Superseded draft |

## Security notes

- The customer selector is simulated identity, not production sign-in.
- Prompt or model-supplied customer IDs are ignored. Private queries bind the session customer.
- Cortex Search indexes public product and policy text only. Search filters are not authorization.
- Internal case notes are withheld from customer-facing answers.
- Escalation is a simulated handoff. It does not mark the original issue resolved.
- Retail answers must not read telecom tables or the telecom search corpus.

## Current limitations

- The running app still uses telecom tools. Retail Snowflake tables and views are loaded.
- Cursor MCP is still `ACCOUNTADMIN` until a restricted PAT is created by the candidate.
- Duplicate escalation prevention is select-then-insert, so a concurrent race remains possible.
- The candidate gold-set evaluation file is not authored yet.
- Retail orchestration is implemented against the existing retrieval tools and is not yet wired into Streamlit.
- Retail retrieval tools remain available independently of orchestration.
- Support and knowledge infrastructure is ready for candidate-authored content. Retail Search is created only after approved public documents are loaded.
- Salesforce, Agentforce, Agent Script, Service Cloud, and Data 360 remain proposed production options.
