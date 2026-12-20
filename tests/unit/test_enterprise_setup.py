from pathlib import Path

from enterprise_maple import DATABASE, LOAD_SOURCES, RETAIL_DATABASE, split_sql

ROOT = Path(__file__).resolve().parents[2]
SQL_DIR = ROOT / "sql" / "enterprise"


def _read(name: str) -> str:
    return (SQL_DIR / name).read_text(encoding="utf-8")


def _statements(name: str) -> str:
    return "\n".join(
        line
        for line in _read(name).splitlines()
        if line.strip() and not line.strip().startswith("--")
    )


def test_enterprise_setup_creates_isolated_database_and_schemas():
    sql = _statements("01_database_setup.sql")
    assert f"CREATE DATABASE IF NOT EXISTS {DATABASE}" in sql
    for schema in (
        "RAW",
        "CRM",
        "SUPPORT",
        "KNOWLEDGE",
        "PRODUCT",
        "SEARCH",
        "APP",
        "EVALUATION",
    ):
        assert f"CREATE SCHEMA IF NOT EXISTS {schema}" in sql
    assert RETAIL_DATABASE not in sql
    assert "DROP DATABASE" not in sql
    assert "SERVICING_POC_DB" not in sql
    assert "RAW_RETAIL" not in sql
    assert "CORE" not in sql


def test_raw_tables_cover_mapped_sources_and_skip_search_service():
    sql = _statements("02_raw_tables.sql")
    assert "STRIP_OUTER_ARRAY = TRUE" in sql
    for spec in LOAD_SOURCES:
        assert f"RAW.{spec['raw_table']}" in sql
    assert "CREATE CORTEX SEARCH SERVICE" not in sql


def test_customer_views_hide_commercial_internal_and_unreliable_fields():
    sql = _statements("04_customer_views.sql")
    profile = sql.split("CREATE OR REPLACE VIEW CRM.CUSTOMER_ACCOUNT_PROFILE", 1)[1].split(
        "CREATE OR REPLACE VIEW", 1
    )[0]
    for forbidden in ("ARR", "MRR", "TIER", "OWNER_ID", "SLA_TIER"):
        assert forbidden not in profile
    assert "VISIBILITY = 'public'" in sql
    assert "RELIABLE_HISTORICAL_EVIDENCE = TRUE" in sql
    assert "AUDIENCE = 'public'" in sql
    assert "CRM.OPPORTUNITIES" not in sql
    assert "PRODUCT.ISSUES" not in sql


def test_enterprise_grants_are_least_privilege_and_isolated():
    sql = _statements("08_app_grants.sql")
    assert "CREATE ROLE IF NOT EXISTS ENTERPRISE_SERVICING_APP_ROLE" in sql
    assert "CRM.CUSTOMER_ACCOUNT_PROFILE" in sql
    assert "SUPPORT.CUSTOMER_PUBLIC_COMMENTS" in sql
    assert "KNOWLEDGE.PUBLIC_ARTICLES" in sql
    assert "GRANT SELECT ON TABLE" not in sql
    assert "RAW." not in sql.split("Intentionally omitted:", 1)[0]
    assert "CRM.OPPORTUNITIES" not in sql.split("Intentionally omitted:", 1)[0]
    assert "ROLE SERVICING_APP_ROLE" not in sql
    assert "TO ROLE SERVICING_APP_ROLE" not in sql
    assert "SERVICING_POC_DB" not in sql
    tickets = _statements("04_customer_views.sql")
    assert "REPORTER_ID" in tickets
    comments = tickets.split("CREATE OR REPLACE VIEW SUPPORT.CUSTOMER_PUBLIC_COMMENTS", 1)[1]
    assert "T.REPORTER_ID" in comments


def test_search_and_rollback_stay_deferred_and_isolated():
    search_sql = _statements("06_search_deferred.sql")
    rollback_sql = _statements("07_rollback.sql")
    assert "CREATE CORTEX SEARCH SERVICE" not in search_sql
    assert "DROP DATABASE IF EXISTS SERVICING_POC_DB" not in rollback_sql
    assert "RAW_RETAIL" not in rollback_sql
    assert split_sql(_read("01_database_setup.sql"))
