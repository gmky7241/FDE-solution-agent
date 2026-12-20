# Maple knowledge allowlist review

Status: article bodies were reviewed from the verified local extract. Allowlisted articles `ART-001` through `ART-054` are marked `REVIEWED_FOR_SEARCH`. `ART-055` remains unreviewed and unpublished.

## Review rules

- Audience and publication status were checked against `maple_kb/articles.json`.
- Article bodies were read for internal audience, enterprise pricing, and private customer data.
- Published status alone did not approve an article.
- Direct lookup and Cortex Search use the same allowlist.
- Original source documents stay in the ignored extract. Provenance remains the pinned Enterprise-Bench archive.
- Benchmark canary text stays in the source files and must not be used for model training.

## Allowlist

Approved for customer-facing retrieval after body review: `ART-001` through `ART-054`.

Excluded:

- `ART-055` Plan Versioning — Enterprise Pricing Plan Migrations. Audience is internal. Body covers enterprise pricing migrations, custom terms, and internal sales use.

## Body findings that did not exclude an article

These published public articles contain product-documentation language, not internal-only records:

- `ART-016` mentions internal finance systems as an export destination.
- `ART-024` and `ART-045` describe merchant MRR reporting features.
- `ART-028`, `ART-029`, and `ART-036` describe API key handling for merchants.
- `ART-039` includes merchant PCI responsibilities.
- `ART-043` mentions internal revenue reporting as a tax-reporting use.
- `ART-050` mentions operational dashboards for merchant awareness.

`ART-004` does not contain ARR. An earlier inventory keyword hit was a false match on “Arrive”.

## Search activation

Activation commands are in `sql/enterprise/13_search_activation.sql`. The service was created for scoped verification and then suspended. See [enterprise_search_activation.md](enterprise_search_activation.md).
