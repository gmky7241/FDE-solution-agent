# Servicing agent

Local proof of concept for enterprise customer servicing.

On branch `enterprise/maple-payments`, the selected target domain is Maple Payments. Active enterprise requirements are in [docs/enterprise_requirements.md](docs/enterprise_requirements.md). Retail requirements remain in [docs/requirements.md](docs/requirements.md) (v2.0) as the rollback path.

The current running application is Maple Payments Customer Support. It uses `run_enterprise_turn`, six verified demo sessions, and reporter-scoped ticket access. The retail Streamlit chat remains at `retail_streamlit_app.py`. Telecom objects, tools, the retail implementation, and `SERVICING_POC_DB` remain in place for rollback. Maple Cortex Search was activated for verification and is currently suspended.

The approved retail architecture direction is [docs/Retail_Servicing_Agent_Cursor.md](docs/Retail_Servicing_Agent_Cursor.md). Telecom requirements v1.0 are archived in [docs/requirements_telecom_v1.md](docs/requirements_telecom_v1.md).

The stack is Python 3.13, Snowflake SQL, Cortex AI, Cortex Search, and Streamlit. Customer authorization is enforced in Python, outside the model.

## Intended retail behavior

One Streamlit page:

- Simulated customer selector
- Visible replay / as-of time
- Customer chat
- Compact execution trace
- Gated escalation offer, confirmation, verified receipt and reference lookup
- Session diagnostics; the offline evaluation report is separate

Locked retail use cases:

| ID | Use case |
|---|---|
| UC01 | Customer account and purchase history |
| UC02 | Order tracking and support request status |
| UC03 | Product guidance and applicable servicing policies |
| UC04 | Previous conversations and unresolved commitments |
| UC05 | Controlled human escalation |

Orders and support tickets are separate entities. Changing the selected customer clears the chat.

## Current Maple demo

The Streamlit page uses simulated Maple sessions, reporter-scoped tickets, and `run_enterprise_turn`. Demo Controls stay collapsed. Ticket status is the dataset snapshot.

| Session | Organization |
|---|---|
| ACC-002 / USER-004 | GlobalCommerce Solutions |
| ACC-001 / USER-003 | TechFlow Payments Inc |
| ACC-001 / USER-061 | TechFlow Payments Inc |
| ACC-008 / USER-056 | MercadoPay |
| ACC-129139 / USER-206959 | Bishop Ceramics LLC |
| ACC-013 / USER-059 | Vantara |

## Retail rollback demo

Run `uv run streamlit run retail_streamlit_app.py` for the preserved retail chat. It uses the retail session customer, replay clock, and `run_retail_turn`.

| Customer | Default replay time |
|---|---|
| A | 2018-08-21 00:00:00 |
| B | 2018-04-01 12:00:00, with 2018-04-18 00:00:00 also available |
| C | 2018-03-04 00:00:00 |
| D | 2017-06-02 00:00:00 |
| E | 2017-12-17 00:00:00 |
| F | 2018-01-01 00:00:00 |

The operational path uses live Snowflake and Cortex AI. Missing support history or policy text is reported, not synthesized. Handoff persistence is off by default. The release gate is the approved Customer B journey, not the operational smoke test. The six presets are UI conveniences, not a runtime authorization list. See [publishing shared knowledge](docs/retail_support_knowledge.md#publishing-shared-knowledge-independently) for the public-only ingestion path.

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

`streamlit_app.py` is the Maple Streamlit entry file. Retail rollback uses `retail_streamlit_app.py`.

## Quality checks

```bash
uv run ruff check .
uv run ruff format --check .
uv run pyright
uv run pytest
```

`REQUIRE_OLIST_DATA=1 uv run pytest -q -rs` requires the verified local data. Live checks below use the restricted application role and existing services, and may consume credits:

```bash
REQUIRE_RETAIL_APP=1 REQUIRE_SUPPORT_APP=1 uv run pytest -q -rs tests/integration/test_retail_retrieval.py tests/integration/test_support_retrieval.py
REQUIRE_RETAIL_AGENT=1 uv run pytest -q tests/integration/test_retail_agent_live.py
REQUIRE_ENTERPRISE_APP=1 uv run pytest -q -rs tests/integration/test_enterprise_retrieval.py
REQUIRE_ENTERPRISE_APP=1 REQUIRE_ENTERPRISE_SEARCH=1 uv run pytest -q -rs tests/integration/test_enterprise_retrieval.py
uv run python scripts/verify_enterprise_agent.py
uv run python scripts/verify_enterprise_rag.py
```

### Non-preset generalization checks

The developer-only integration fixture uses `servicing_app` to select three non-preset customers from `RETAIL.ORDER_SUMMARY` (two multi-order and one single-order, without support history). Replay timestamps come from their purchases. The sample is bounded, read-only, not a chat tool, and not exposed through Streamlit. It is a coverage check, not a representative accuracy estimate.

```bash
REQUIRE_RETAIL_GENERALIZATION=1 REQUIRE_RETAIL_AGENT=1 uv run pytest -q -rs tests/integration/test_retail_generalization.py
```

Omit `REQUIRE_RETAIL_AGENT` to skip inference. The positive shared-policy test uses the same effective, unscoped document for two customers. It skips when none exists; add `REQUIRE_PUBLIC_SEARCH=1` after activation to make missing content a failure. Existing live services may consume credits.

### Customer B release check

1. Complete the [candidate fields](docs/retail_support_knowledge.md#first-journey-minimum-files-and-required-fields). `uv run python scripts/validate_support_knowledge.py --require-b` must pass. Empty templates do not qualify.
2. Separately review publication, Search service costs/permissions (`sql/12_retail_search_service.sql`) and the isolated hybrid table and grants (`sql/14_retail_escalations.sql`). Do not apply migrations during application startup. Check account support and both enforced keys before enabling writes.
3. After approved publication and indexing, run `REQUIRE_SUPPORT_APP=1 REQUIRE_B_JOURNEY=1 uv run pytest -q -rs tests/integration/test_support_retrieval.py tests/integration/test_customer_b_journey.py`. The final persistence step skips without explicit consent.
4. **Writes a simulated runtime record:** only after migration and explicit write approval, run `RETAIL_HANDOFF_ENABLED=1 CONFIRM_B_HANDOFF=1 REQUIRE_B_JOURNEY=1 uv run pytest -q -rs tests/integration/test_customer_b_journey.py`. Two simultaneous confirmations must return the same committed receipt, readable by B and unavailable to A. Run initially with no matching open record to exercise insertion; subsequent runs test reuse. Separately run `RETAIL_HANDOFF_ENABLED=1 uv run streamlit run streamlit_app.py` for the approved UI test. Check decline, retry, reference lookup, customer switch, replay switch, restart and independent review of the answer.
5. Do not freeze on skips. Record the verified revision with `git rev-parse HEAD` only after checking the committed worktree and repeating the gates.

### Evaluation

By default the driver permits only preset customer/clock pairs. For additional authorized cases, pass `--approved-sessions /absolute/path/to/sessions.json` to the evaluation script. Supply a separately reviewed JSON array of objects containing `customer_unique_id` (32 lowercase hex characters) and `as_of_timestamp` (timezone-free ISO timestamp). Keep this file outside Git and separate from scenarios. It is developer input, not login or proof of account ownership. An evaluation case cannot grant itself access.

Copy the two templates under `evals/` to non-template YAML or JSON files, one paired `scenario_id` per case. Use a non-sensitive `category` code, configured `customer_unique_id` / `as_of_timestamp`, `customer_question`, optional `follow_ups`, and explicit `reviewed` boolean. Context fields are authoring notes only. Expected outcomes require final `visible_facts` (literal phrases), `expected_tools` (exact executed retrieval names), `expected_sources` (exact IDs or `[]`), `clarification_required`, `escalation_required` and `forbidden_disclosures`. Set `forbidden_sources` and `future_disclosures` for negative checks across all turns. Never place expected answers in runtime tables.

`uv run python scripts/evaluate_retail.py` validates pairs offline. Add `--live` to run reviewed cases against the restricted runtime without writes. Open `data/processed/evaluation.html` or use `evaluation.json` in the same ignored directory. Metrics include per-check denominators, category counts, failures and per-turn median/nearest-rank P95. Empty negative checks are not scored. Citation checks measure source membership, not entailment. Literal phrase checks require independent semantic review. Confirmation, duplicate handling and database access are tested separately; no business KPI or production accuracy follows from this report.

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
streamlit_app.py         Maple Streamlit entry point
retail_streamlit_app.py  Retail rollback Streamlit entry point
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
| [docs/enterprise_requirements.md](docs/enterprise_requirements.md) | Active Maple Payments enterprise requirements on this branch |
| [docs/enterprise_ingestion.md](docs/enterprise_ingestion.md) | Isolated Maple Snowflake ingestion, reconciliation, and rollback |
| [docs/enterprise_retrieval.md](docs/enterprise_retrieval.md) | Enterprise session identity, reporter-scoped tools, and verification |
| [docs/enterprise_knowledge_inventory.md](docs/enterprise_knowledge_inventory.md) | Public Maple knowledge inventory and deferred Search preparation |
| [docs/enterprise_knowledge_allowlist.md](docs/enterprise_knowledge_allowlist.md) | Reviewed Maple article allowlist and exclusions |
| [docs/enterprise_search_activation.md](docs/enterprise_search_activation.md) | Maple Cortex Search activation, cost monitoring, suspension, and resume |
| [docs/enterprise_demo_candidates.md](docs/enterprise_demo_candidates.md) | Verified demonstration account and user candidates |
| [docs/enterprise_maple_profile.md](docs/enterprise_maple_profile.md) | Verified local Maple Payments data profile |
| [docs/requirements.md](docs/requirements.md) | Retail requirements v2.0, preserved as rollback |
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

- Cursor MCP is still `ACCOUNTADMIN` until a restricted PAT is created by the candidate.
- Retail duplicate prevention depends on an enforced hybrid-table unique key. Local concurrency tests mock the store; live migration, grants and races require independent verification.
- The candidate gold-set evaluation file is not authored yet.
- Support history and approved policy text are still pending candidate-authored content.
- No real queue, close workflow, refund, payment mutation or cancellation is implemented. Receipts are scoped to the replay that created them. A duplicate at another replay is not returned or recreated.
- Retail Search is created only after approved public documents are loaded.
- Maple Cortex Search is suspended after verification. Resume it before a Search demonstration.
- Direct Maple knowledge lookup uses the reviewed allowlist. Search uses the same allowlist.
- Salesforce, Agentforce, Agent Script, Service Cloud, and Data 360 remain proposed production options.
