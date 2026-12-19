-- Candidate-executed retail rollback.
-- Review before running. This removes only retail views created for Milestone 3.
-- Restore previous published tables with sql/08_retail_restore.sql when *_PREV copies exist.
-- Do not drop SERVICING_POC_DB, CORE, SEARCH, APP, or telecom Search services.

USE WAREHOUSE COMPUTE_WH;
USE DATABASE SERVICING_POC_DB;

DROP VIEW IF EXISTS RETAIL.CUSTOMER_PROFILE;
DROP VIEW IF EXISTS RETAIL.ORDER_SUMMARY;
DROP VIEW IF EXISTS RETAIL.ORDER_ITEM_DETAILS;
DROP VIEW IF EXISTS RETAIL.PAYMENT_SUMMARY;
DROP VIEW IF EXISTS RETAIL.ORDER_REVIEWS;
DROP VIEW IF EXISTS RETAIL.REVIEW_SUMMARY;

-- Leave RAW_RETAIL published tables in place unless a full retail unload is required.
-- Full retail unload, candidate-executed only:
-- DROP SCHEMA IF EXISTS RETAIL;
-- DROP SCHEMA IF EXISTS RAW_RETAIL;
