-- Candidate-executed retail rollback.
-- Review before running. This removes only retail objects created for Milestone 3.
-- Do not drop SERVICING_POC_DB, CORE, SEARCH, APP, or telecom Search services.

USE WAREHOUSE COMPUTE_WH;
USE DATABASE SERVICING_POC_DB;

DROP VIEW IF EXISTS RETAIL.CUSTOMER_PROFILE;
DROP VIEW IF EXISTS RETAIL.ORDER_SUMMARY;
DROP VIEW IF EXISTS RETAIL.ORDER_ITEM_DETAILS;
DROP VIEW IF EXISTS RETAIL.PAYMENT_SUMMARY;
DROP VIEW IF EXISTS RETAIL.REVIEW_SUMMARY;

-- Leave RAW_RETAIL published tables in place unless a full retail unload is required.
-- Full retail unload, candidate-executed only:
-- DROP SCHEMA IF EXISTS RETAIL;
-- DROP SCHEMA IF EXISTS RAW_RETAIL;
