-- Enterprise rollback path.
-- REVIEW ONLY. Candidate-executed after a later approved load.
-- This drops only ENTERPRISE_SERVICING_DB objects.
-- Do not drop SERVICING_POC_DB, retail schemas, or telecom objects.

USE WAREHOUSE COMPUTE_WH;

-- Full enterprise unload, candidate-executed only:
-- DROP DATABASE IF EXISTS ENTERPRISE_SERVICING_DB;
-- DROP ROLE IF EXISTS ENTERPRISE_SERVICING_APP_ROLE;

SELECT 'ENTERPRISE_SERVICING_DB rollback is isolated from SERVICING_POC_DB' AS ROLLBACK_NOTE;
