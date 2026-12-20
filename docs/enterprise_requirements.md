# Maple Payments enterprise requirements

**Active requirements | Maple Payments**

This file is the requirements source for the Maple Payments servicing agent. The business domain is Maple Payments customer servicing using the verified Enterprise-Bench 2.0 fixture.

Maple Payments is a synthetic enterprise benchmark dataset. This project is a local proof of concept.

## 1. Problem statement

A mid-market B2B payments company needs customer servicing over account identity, support tickets, prior conversations, product components, and published knowledge. The prototype must retrieve the right evidence, keep confidential commercial and engineering records out of customer answers, and refuse or clarify when automation cannot safely resolve the request.

**Working domain:** Maple Payments synthetic enterprise fixture from Enterprise-Bench 2.0, pinned commit `caaa5e633c8c2d9dfd346a339fe7f62a949754b8`.

The current application is Maple knowledge Search, bounded orchestration, and the customer-support Streamlit experience.

## 2. Data and isolation

- Target database: `ENTERPRISE_SERVICING_DB`.
- `SERVICING_POC_DB` remains in Snowflake and is unused by this application. Do not delete it.
- Load CRM accounts and users once. Support copies of those files are duplicates.
- Preserve original source values. Do not silently correct inconsistent records.
- Keep the canary-marked fixture out of model training.
- Do not execute benchmark-provided code.

## 3. Authorization

- Enforce customer-level authorization outside the LLM.
- Account membership does not grant access to every ticket in that organization.
- Retrieval binds the trusted session identity and reporter ownership.
- Customer-facing access must not include RAW tables, internal comments, confidential CRM revenue fields, opportunities, engineering issues, Drive files, or unreliable transcripts.
- Use `ENTERPRISE_SERVICING_APP_ROLE`. Do not grant administrative privileges to the application.

## 4. Knowledge

- Load article metadata and Markdown content.
- Only reviewed, published, customer-facing knowledge may enter shared Cortex Search.
- Approved articles are `ART-001` through `ART-054`.
- `ART-055` is internal and ineligible for public search.

## 5. Data quality

Known exceptions stay flagged:

- TKT-119 is mentioned in TRN-001 before the ticket creation time.
- TKT-128 is mentioned in TRN-003 before the ticket creation time.
- TKT-119 cites TKT-126, which belongs to another account and was created later.

Unreliable historical evidence is quarantined from customer-facing retrieval. Ticket status is the dataset snapshot.

## 6. Out of scope

- Additional frameworks
- Fabricated policies, support histories, demo customers, or evaluation answers
- Unreviewed Cortex Search activation, resume, recreation, or deletion
- Destructive replacement of previously populated enterprise tables
- Deletion of existing Snowflake databases, schemas, roles, or Search services
