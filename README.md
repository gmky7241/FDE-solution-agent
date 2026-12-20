# Maple Payments servicing agent

Local proof of concept for Maple Payments customer servicing. The application answers account, ticket, conversation, and public product-guidance questions from a verified Enterprise-Bench snapshot loaded into Snowflake.

Maple Payments is a synthetic enterprise benchmark dataset. This repository is not a production deployment and does not claim measured customer impact, business savings, or evaluation accuracy.

## Business problem

A mid-market B2B payments company needs customer servicing over account identity, support tickets, prior conversations, and published product knowledge. The prototype must retrieve the right evidence, keep confidential commercial and engineering records out of customer answers, and refuse requests that automation cannot safely resolve.

## Supported capabilities

- Simulated customer session selection
- Account profile lookup
- Open and solved ticket listing with pagination
- Ticket status and conversation history
- Multi-turn follow-up within the selected session
- Approved public knowledge lookup
- Combined ticket and product-guidance answers
- Developer diagnostics for routing, retrieval, and latency

Ticket status is the dataset snapshot. A live human handoff is not available in this prototype. Escalation persistence and a scored evaluation runner are not implemented.

## Architecture

```mermaid
flowchart LR
    UI[Streamlit] --> Agent[Bounded Python orchestrator]
    Agent --> Tools[Authorized retrieval tools]
    Tools --> SQL[ENTERPRISE_SERVICING_DB]
    Tools --> Search[Cortex Search]
    Agent --> Cortex[Cortex AI_COMPLETE]
```

Python owns identity, reporter authorization, tool allowlisting, article eligibility, and citation checks. Details: [docs/architecture.md](docs/architecture.md).

## Technology stack

| Component | Role |
|---|---|
| Python 3.13 and uv | Runtime and reproducible installs |
| Snowflake SQL | Authorized account, ticket, and knowledge retrieval |
| Cortex `AI_COMPLETE` | Structured routing and grounded answers |
| Cortex Search | Approved public article search |
| Streamlit | Customer-support chat UI |

The stack stays on these components. Additional agent frameworks are not used.

## Data source

The fixture is Enterprise-Bench 2.0 Maple Payments, pinned commit `caaa5e633c8c2d9dfd346a339fe7f62a949754b8`. The repository license at that commit is Apache License 2.0. The extract includes a canary GUID and must not be used for model training. Benchmark-provided code is not executed.

Keep the verified local archive and extract outside Git:

- `data/raw/enterprise-bench/data.zip`
- `data/processed/enterprise-bench/`

Do not download a replacement dataset.

## Dataset limitations

- Ticket status is a snapshot, not a reconstructed history.
- Some transcript and ticket timestamps are inconsistent.
- Some ticket text cites tickets from other accounts.
- Internal comments, commercial CRM fields, opportunities, engineering records, and unreliable transcripts stay out of customer answers.
- Duplicate CRM and support account/user files are loaded once.

See [docs/enterprise_maple_profile.md](docs/enterprise_maple_profile.md).

## Snowflake overview

| Object | Purpose |
|---|---|
| `ENTERPRISE_SERVICING_DB` | Application database |
| `CRM.CUSTOMER_ACCOUNT_PROFILE` | Customer-safe account fields |
| `CRM.CUSTOMER_USER_MEMBERSHIP` | Active customer membership |
| `SUPPORT.CUSTOMER_TICKETS` | Reporter-scoped tickets |
| `SUPPORT.CUSTOMER_PUBLIC_COMMENTS` | Public ticket comments |
| `KNOWLEDGE.PUBLIC_ARTICLES` | Allowlisted public articles |
| `SEARCH.ENTERPRISE_KNOWLEDGE_SEARCH` | Approved article search service |
| `ENTERPRISE_SERVICING_APP_ROLE` | Least-privilege runtime role |
| `COMPUTE_WH` | Application warehouse |

`SERVICING_POC_DB` remains in Snowflake and is unused by this application.

## Identity and authorization

The Streamlit selector is simulated identity, not production sign-in. The application binds `account_id` and `user_id` outside the model. Membership is checked against active customer users. Ticket access also requires the session user to be the reporter. Account membership does not grant access to every ticket in the organization.

Unauthorized and missing tickets return the same unavailable result. Internal comments, confidential CRM fields, and unapproved articles are excluded before the model sees evidence.

## Local requirements

- Python 3.13
- [uv](https://docs.astral.sh/uv/)
- Snowflake account with `ENTERPRISE_SERVICING_DB` already loaded
- Named connection `servicing_app` in `~/.snowflake/connections.toml`
- Credentials stored outside this repository

## Installation

```bash
uv sync
```

## Snowflake configuration

Do not commit `.env`, `connections.toml`, PAT files, or `.streamlit/secrets.toml`. Copy `.env.example` only if local tooling needs non-secret placeholders.

The app session uses:

- connection name `servicing_app`
- role `ENTERPRISE_SERVICING_APP_ROLE`
- warehouse `COMPUTE_WH`
- database `ENTERPRISE_SERVICING_DB`
- `USE SECONDARY ROLES NONE`

Streamlit opens the named connection with `st.connection("servicing_app", type="snowflake")`, then switches to the enterprise runtime role.

Cursor MCP currently authenticates as `ACCOUNTADMIN`. Do not use MCP for database inspection or development until a restricted read-only connection is verified.

## Data preparation

Reuse the verified local archive. Do not download a replacement.

```bash
uv run python scripts/prepare_enterprise_bench.py --no-download
uv run python scripts/validate_enterprise_bench.py
uv run python scripts/stage_enterprise_maple.py
```

Load and reconciliation use the reviewed setup connection. See [docs/enterprise_ingestion.md](docs/enterprise_ingestion.md). The loader refuses to replace previously populated published tables.

## Start Streamlit

```bash
uv run streamlit run streamlit_app.py
```

Demo sessions:

| Session | Organization |
|---|---|
| ACC-002 / USER-004 | GlobalCommerce Solutions |
| ACC-001 / USER-003 | TechFlow Payments Inc |
| ACC-001 / USER-061 | TechFlow Payments Inc |
| ACC-008 / USER-056 | MercadoPay |
| ACC-129139 / USER-206959 | Bishop Ceramics LLC |
| ACC-013 / USER-059 | Vantara |

## Cortex Search

Approved articles are `ART-001` through `ART-054`. `ART-055` is internal and excluded. The verified corpus is 56 chunks across 54 articles.

The Search service was resumed for final POC verification and is currently suspended. Direct lookup by approved article ID still works. While Search is suspended, product search returns unavailable.

Resume, suspend, and cost monitoring are documented in [docs/enterprise_search_activation.md](docs/enterprise_search_activation.md) and [docs/demo_runbook.md](docs/demo_runbook.md). Do not recreate or delete the service during ordinary application use.

## Testing

Offline checks:

```bash
uv sync --frozen
uv run ruff check .
uv run ruff format --check .
uv run pyright
uv run pytest -q
```

Live retrieval tests are opt-in and use the restricted application role:

```bash
REQUIRE_ENTERPRISE_APP=1 uv run pytest -q -rs tests/integration/test_enterprise_retrieval.py
```

Search tests remain opt-in with `REQUIRE_ENTERPRISE_SEARCH=1` and should run only while the service is resumed. Dataset integrity tests skip in CI when the local archive is absent. Set `REQUIRE_ENTERPRISE_DATA=1` to fail instead of skip.

## Known limitations

- Simulated identity is not production authentication.
- Ticket status cannot be replayed historically.
- Transcript retrieval is not granted to the application role.
- Cortex Search is currently suspended.
- A live human handoff cannot be submitted. Escalation persistence is not implemented.
- No scored Maple evaluation gold set is published.
- Cursor MCP remains `ACCOUNTADMIN` until a restricted connection is verified.

## Remaining planned functionality

- Reviewed Search resume before a live product-search demonstration
- Optional transcript review before any customer-facing transcript access
- Escalation and evaluation features, if later authorized
- Salesforce, Agentforce, Agent Script, Service Cloud, and Data 360 remain proposed production options

## Documentation

| File | Role |
|---|---|
| [docs/enterprise_requirements.md](docs/enterprise_requirements.md) | Active requirements |
| [docs/architecture.md](docs/architecture.md) | Runtime architecture |
| [docs/demo_runbook.md](docs/demo_runbook.md) | Demonstration startup, Search resume, and recovery |
| [docs/enterprise_maple_profile.md](docs/enterprise_maple_profile.md) | Dataset profile and data dictionary |
| [docs/enterprise_retrieval.md](docs/enterprise_retrieval.md) | Identity, authorization, and retrieval |
| [docs/enterprise_ingestion.md](docs/enterprise_ingestion.md) | Snowflake ingestion and reconciliation |
| [docs/enterprise_knowledge_inventory.md](docs/enterprise_knowledge_inventory.md) | Public knowledge inventory |
| [docs/enterprise_knowledge_allowlist.md](docs/enterprise_knowledge_allowlist.md) | Reviewed article allowlist |
| [docs/enterprise_search_activation.md](docs/enterprise_search_activation.md) | Search activation, suspension, and resume |
| [docs/enterprise_demo_candidates.md](docs/enterprise_demo_candidates.md) | Verified demonstration sessions |
