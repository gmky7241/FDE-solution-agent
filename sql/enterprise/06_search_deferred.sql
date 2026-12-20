-- Cortex Search is deferred until public knowledge is reviewed.
-- REVIEW ONLY. Do not create a Search service in the profiling phase.
-- Index only reviewed, published, customer-facing knowledge.
-- Do not index tickets, comments, transcripts, Drive files, CRM commercial
-- records, opportunities, or engineering issues.

USE DATABASE ENTERPRISE_SERVICING_DB;

-- Intentionally empty of CREATE CORTEX SEARCH SERVICE statements.
SELECT
  COUNT(*) AS REVIEWED_PUBLIC_CANDIDATES
FROM SEARCH.PUBLIC_KNOWLEDGE_CANDIDATES
WHERE REVIEWED_FOR_SEARCH = TRUE
  AND AUDIENCE = 'public'
  AND STATUS = 'published';
