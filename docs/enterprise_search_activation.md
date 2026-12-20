# Maple Cortex Search activation

Status: resumed for final POC verification, then suspended. The service remains billable while serving is resumed.

## Corpus

- Service: `ENTERPRISE_SERVICING_DB.SEARCH.ENTERPRISE_KNOWLEDGE_SEARCH`
- Source table: `SEARCH.PUBLIC_KNOWLEDGE_CORPUS`
- Published articles: `ART-001` through `ART-054`
- Indexed rows: 56 chunks covering 54 articles
- Split articles: `ART-005` and `ART-051`
- Excluded: `ART-055`, tickets, comments, transcripts, CRM, Drive files, and private customer data
- Provenance: `SOURCE_ID` keeps the original Markdown filename, with `#n` when an article is split
- Cleaning: mermaid image blobs and the benchmark canary comment are stripped before indexing

Activation used `scripts/activate_enterprise_search.py --reviewed-setup --approve-search`. The application role received `USAGE` on the `SEARCH` schema and on the Search service. It did not receive `SELECT` on the corpus table.

## Cost monitoring

Cortex Search charges for serving compute and embedding. After this verification window, `SNOWFLAKE.ACCOUNT_USAGE.CORTEX_SEARCH_DAILY_USAGE_HISTORY` reported `0.000423090` credits and `14103` tokens for `ENTERPRISE_KNOWLEDGE_SEARCH` on 2026-12-19. `CORTEX_SEARCH_SERVING_USAGE_HISTORY` had no rows yet; that view can lag.

Monitor with:

```sql
SELECT SERVICE_NAME, USAGE_DATE, CREDITS, TOKENS
FROM SNOWFLAKE.ACCOUNT_USAGE.CORTEX_SEARCH_DAILY_USAGE_HISTORY
WHERE SERVICE_NAME = 'ENTERPRISE_KNOWLEDGE_SEARCH'
ORDER BY USAGE_DATE DESC;

SELECT SERVICE_NAME, START_TIME, END_TIME, CREDITS
FROM SNOWFLAKE.ACCOUNT_USAGE.CORTEX_SEARCH_SERVING_USAGE_HISTORY
WHERE SERVICE_NAME = 'ENTERPRISE_KNOWLEDGE_SEARCH'
ORDER BY START_TIME DESC;
```

`AUTO_SUSPEND = 1800` is set. Manual suspension is still required after a demo if serving should stop immediately.

## Suspension and resume

Verified after final POC testing:

```sql
USE DATABASE ENTERPRISE_SERVICING_DB;
USE SCHEMA SEARCH;
ALTER CORTEX SEARCH SERVICE ENTERPRISE_KNOWLEDGE_SEARCH SUSPEND;
DESCRIBE CORTEX SEARCH SERVICE ENTERPRISE_KNOWLEDGE_SEARCH;
```

`INDEXING_STATE` and `SERVING_STATE` were both `SUSPENDED`. A later describe still showed both layers `SUSPENDED` and `SOURCE_DATA_NUM_ROWS = 56`.

Resume for a later demonstration:

```sql
USE DATABASE ENTERPRISE_SERVICING_DB;
USE SCHEMA SEARCH;
ALTER CORTEX SEARCH SERVICE ENTERPRISE_KNOWLEDGE_SEARCH RESUME;
DESCRIBE CORTEX SEARCH SERVICE ENTERPRISE_KNOWLEDGE_SEARCH;
```

Ready when both indexing and serving are `ACTIVE` and the source row count is 56. `ALTER ... RESUME` without `INDEXING` or `SERVING` resumes both layers. `OPERATE` is required.

While the service is suspended, `search_product_guidance` returns unavailable. Direct lookup by approved article ID still works.

The final verification resume used the existing service only. It did not create a new service or warehouse. The new RAG verification run recorded `ok=True` for 30 cases.

## Removal

```sql
DROP CORTEX SEARCH SERVICE IF EXISTS ENTERPRISE_KNOWLEDGE_SEARCH;
```

Do not drop Search objects in `SERVICING_POC_DB`.
