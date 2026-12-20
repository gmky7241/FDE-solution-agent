from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SQL_DIR = ROOT / "sql"


def _read(name: str) -> str:
    return (SQL_DIR / name).read_text(encoding="utf-8")


def _statements(name: str) -> str:
    return "\n".join(
        line
        for line in _read(name).splitlines()
        if line.strip() and not line.strip().startswith("--")
    )


def test_support_setup_creates_isolated_tables_and_customer_views():
    sql = _statements("10_support_setup.sql")
    assert "CREATE SCHEMA IF NOT EXISTS SUPPORT" in sql
    assert "CREATE TABLE IF NOT EXISTS SUPPORT.TICKETS" in sql
    assert "CREATE TABLE IF NOT EXISTS SUPPORT.TICKET_EVENTS" in sql
    assert "CREATE TABLE IF NOT EXISTS SUPPORT.TRANSCRIPTS" in sql
    assert "CREATE TABLE IF NOT EXISTS SUPPORT.CASE_NOTES" in sql
    assert "CREATE OR REPLACE VIEW SUPPORT.CUSTOMER_TRANSCRIPTS" in sql
    assert "VISIBILITY = 'CUSTOMER'" in sql
    assert "CORE." not in sql
    assert "DROP SCHEMA" not in sql
    assert "STATUS VARCHAR" in sql
    tickets = sql.split("CREATE TABLE IF NOT EXISTS SUPPORT.TICKETS", 1)[1].split(");", 1)[0]
    assert "STATUS" not in tickets


def test_knowledge_setup_keeps_telecom_search_unchanged():
    sql = _statements("11_retail_knowledge_setup.sql")
    assert "SEARCH.RETAIL_POLICY_DOCUMENTS" in sql
    assert "SEARCH.RETAIL_PUBLIC_CORPUS" in sql
    assert "CHANGE_TRACKING = TRUE" in sql
    assert "CREATE OR REPLACE VIEW SEARCH.RETAIL_PUBLIC_DOCUMENTS" in sql
    assert "PUBLIC_CORPUS" in sql
    assert "DROP TABLE" not in sql
    assert "PUBLIC_POLICY_SEARCH" not in sql


def test_search_service_sql_indexes_public_retail_corpus_only():
    sql = _statements("12_retail_search_service.sql")
    assert "CREATE CORTEX SEARCH SERVICE IF NOT EXISTS RETAIL_POLICY_SEARCH" in sql
    assert "FROM SEARCH.RETAIL_PUBLIC_CORPUS" in sql
    assert "VISIBILITY = 'PUBLIC'" in sql
    assert "PRIMARY KEY (SOURCE_ID)" in sql
    assert "SUPPORT." not in sql
    assert "CASE_NOTES" not in sql
    assert "TRANSCRIPTS" not in sql
    assert "evals" not in sql.lower()
    assert "PUBLIC_POLICY_SEARCH" not in sql


def test_app_grants_use_customer_views_and_keep_raw_retail_closed():
    sql = _statements("13_support_app_grants.sql")
    assert "GRANT SELECT ON VIEW SERVICING_POC_DB.SUPPORT.CUSTOMER_TICKETS" in sql
    assert "GRANT SELECT ON VIEW SERVICING_POC_DB.SUPPORT.CUSTOMER_CASE_NOTES" in sql
    assert "GRANT SELECT ON TABLE SERVICING_POC_DB.SUPPORT.CASE_NOTES" not in sql
    assert "RAW_RETAIL" not in sql
    assert "INTERNAL_CASE_NOTES" in sql
    assert "REVOKE SELECT ON VIEW SERVICING_POC_DB.SUPPORT.INTERNAL_CASE_NOTES" in sql
    assert "GRANT SELECT ON VIEW SERVICING_POC_DB.SEARCH.RETAIL_PUBLIC_DOCUMENTS" in sql


def test_setup_scripts_refuse_runtime_roles_and_search_creation():
    setup = (ROOT / "scripts" / "setup_support_knowledge.py").read_text(encoding="utf-8")
    load = (ROOT / "scripts" / "load_support_knowledge.py").read_text(encoding="utf-8")
    assert "12_retail_search_service.sql" not in setup
    assert "--reviewed-setup" in setup
    assert "servicing_app" in setup
    assert "still pending" in load
    assert "RETAIL.ORDER_SUMMARY" in load
    assert "SEARCH.RETAIL_PUBLIC_CORPUS" in load
    assert "--replace-all" in load
    assert "--confirm-replace" in load
    assert "autocommit=False" in load
    assert "conn.rollback()" in load
