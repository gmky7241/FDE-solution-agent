# The Servicing Agent: Maple Payments Enterprise Requirements

**Reviewed enterprise target | Maple Payments selected 19 Dec 2026**

This file is the active requirements source for the enterprise servicing agent on branch `enterprise/maple-payments`. The business domain is Maple Payments customer servicing using the verified Enterprise-Bench 2.0 fixture.

Retail requirements remain in [requirements.md](requirements.md) (v2.0) as the rollback path. Do not delete the retail Streamlit application, Olist files, or `SERVICING_POC_DB` objects.

This is a domain migration of the existing implementation. Do not restart the project or introduce a second application.

## 1. Problem statement

A mid-market B2B payments company needs customer servicing over account identity, support tickets, prior conversations, product components, and published knowledge. The prototype must retrieve the right evidence, keep confidential commercial and engineering records out of customer answers, and escalate when automation cannot safely resolve the request.

**Working domain:** Maple Payments synthetic enterprise fixture from Enterprise-Bench 2.0, pinned commit `caaa5e633c8c2d9dfd346a339fe7f62a949754b8`.

The current milestone is enterprise customer identity, authorized retrieval, and knowledge preparation. Streamlit and the orchestrator stay on the retail rollback path until a later reviewed change.

## 2. Data and isolation

- Target database: `ENTERPRISE_SERVICING_DB`.
- Retail and telecom remain on `SERVICING_POC_DB`.
- Load CRM accounts and users once. Support copies of those files are duplicates.
- Preserve original source values. Do not silently correct inconsistent records.
- Keep the canary-marked fixture out of model training.
- Do not execute benchmark-provided code.

## 3. Authorization

- Enforce customer-level authorization outside the LLM.
- Account membership does not grant access to every ticket in that organization.
- Retrieval binds the trusted session identity and reporter ownership. Account membership does not grant access to every ticket in the organization.
- Customer-facing access must not include RAW tables, internal comments, confidential CRM revenue fields, opportunities, engineering issues, Drive files, or unreliable transcripts.
- Use a dedicated least-privilege enterprise application role. Do not reuse `SERVICING_APP_ROLE` for enterprise runtime, and do not grant administrative privileges to the application.

## 4. Knowledge

- Load article metadata and Markdown content.
- Only reviewed, published, customer-facing knowledge may later enter shared Cortex Search.
- Do not activate Cortex Search until the knowledge inventory is approved.
- ART-055 is internal and ineligible for public search.

## 5. Data quality

Known exceptions stay flagged:

- TKT-119 is mentioned in TRN-001 before the ticket creation time.
- TKT-128 is mentioned in TRN-003 before the ticket creation time.
- TKT-119 cites TKT-126, which belongs to another account and was created later.

Unreliable historical evidence is quarantined from customer-facing retrieval.

## 6. Out of scope for this milestone

- Streamlit or orchestrator rewrite
- Additional frameworks
- Fabricated policies, support histories, demo customers, or evaluation answers
- Cortex Search activation
- Destructive replacement of previously populated enterprise tables
- Changes to retail or telecom Snowflake objects
