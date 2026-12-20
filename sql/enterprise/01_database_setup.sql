-- Enterprise Maple Payments isolated database setup.
-- REVIEW ONLY. Do not execute in the local profiling phase.
-- Do not run as SERVICING_APP_ROLE or SERVICING_MCP_RO.
-- This script must not drop or replace SERVICING_POC_DB, retail, or telecom objects.

USE ROLE ACCOUNTADMIN;
USE WAREHOUSE COMPUTE_WH;

CREATE DATABASE IF NOT EXISTS ENTERPRISE_SERVICING_DB
  COMMENT = 'Isolated Enterprise-Bench Maple Payments servicing database';

USE DATABASE ENTERPRISE_SERVICING_DB;

CREATE SCHEMA IF NOT EXISTS RAW
  COMMENT = 'Original Maple source JSON and load staging tables';
CREATE SCHEMA IF NOT EXISTS CRM
  COMMENT = 'Account identity and restricted commercial CRM records';
CREATE SCHEMA IF NOT EXISTS SUPPORT
  COMMENT = 'Support tickets, conversations, comments, and transcripts';
CREATE SCHEMA IF NOT EXISTS KNOWLEDGE
  COMMENT = 'Maple knowledge articles with publication and audience flags';
CREATE SCHEMA IF NOT EXISTS PRODUCT
  COMMENT = 'Engineering parts, issues, and PM users; not customer-facing';
CREATE SCHEMA IF NOT EXISTS SEARCH
  COMMENT = 'Reviewed public knowledge candidates for later Cortex Search';
CREATE SCHEMA IF NOT EXISTS APP
  COMMENT = 'Reserved for later simulated runtime writes';
CREATE SCHEMA IF NOT EXISTS EVALUATION
  COMMENT = 'Reserved for later reviewed evaluation artifacts';
