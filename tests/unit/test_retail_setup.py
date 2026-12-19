from pathlib import Path

from retail_olist import DEMO_CUSTOMERS, LOAD_TABLES, split_sql

ROOT = Path(__file__).resolve().parents[2]
SQL_DIR = ROOT / "sql"


def _read(name: str) -> str:
    return (SQL_DIR / name).read_text(encoding="utf-8")


def test_retail_setup_creates_isolated_objects_only():
    sql = _read("04_retail_setup.sql")
    assert "CREATE SCHEMA IF NOT EXISTS RAW_RETAIL" in sql
    assert "CREATE SCHEMA IF NOT EXISTS RETAIL" in sql
    assert "OLIST_CSV" in sql
    assert "OLIST_LOAD_STAGE" in sql
    assert "GEOLOCATION" not in sql
    assert "DROP SCHEMA" not in sql
    assert "CORE." not in sql
    assert "SEARCH." not in sql
    assert "APP." not in sql
    for spec in LOAD_TABLES:
        table = spec["published"]
        assert f"CREATE TABLE IF NOT EXISTS RAW_RETAIL.{table}" in sql
        assert f"RAW_RETAIL.{table}_STG" in sql
        assert f"RAW_RETAIL.{table}_PREV" in sql


def test_retail_views_aggregate_payments_and_reviews_separately():
    sql = _read("05_retail_views.sql")
    assert "CREATE OR REPLACE VIEW RETAIL.PAYMENT_SUMMARY" in sql
    assert "CREATE OR REPLACE VIEW RETAIL.ORDER_REVIEWS" in sql
    assert "CREATE OR REPLACE VIEW RETAIL.ORDER_SUMMARY" in sql
    assert "CREATE OR REPLACE VIEW RETAIL.CUSTOMER_PROFILE" in sql
    assert "ORDER_DELIVERED_CUSTOMER_DATE" in sql
    assert "SOURCE_ORDER_STATUS" in sql
    assert "CUSTOMER_CITY" in sql
    assert "MAX(C.CUSTOMER_CITY)" not in sql
    assert "MAX(C.CUSTOMER_STATE)" not in sql
    assert "CHAR(9)" in sql
    profile_sql = sql.split("CREATE OR REPLACE VIEW RETAIL.CUSTOMER_PROFILE", 1)[1]
    assert "CUSTOMER_CITY" not in profile_sql
    assert "ORDER_COUNT" not in profile_sql
    assert "JOIN RAW_RETAIL.ORDER_PAYMENTS P ON P.ORDER_ID = I.ORDER_ID" not in sql
    statements = split_sql(sql)
    assert len(statements) >= 5


def test_reconciliation_sql_covers_profile_and_demo_customers():
    sql = _read("06_retail_reconciliation.sql")
    for unique_id in DEMO_CUSTOMERS.values():
        assert unique_id in sql
    assert "EXCESS_DUPLICATE_REVIEW_ROWS" in sql
    assert "SUM(REVIEW_ID_COUNT) - COUNT(*)" in sql
    assert "DISTINCT_REPEATED_REVIEW_IDS" in sql
    validator = (ROOT / "scripts" / "validate_retail_tables.py").read_text(encoding="utf-8")
    assert "SUM(REVIEW_ID_COUNT) - COUNT(*)" in validator
    assert "CORE" in sql


def test_rollback_sql_does_not_drop_telecom_objects():
    sql = _read("07_retail_rollback.sql")
    restore = _read("08_retail_restore.sql")
    assert "DROP VIEW IF EXISTS RETAIL.CUSTOMER_PROFILE" in sql
    assert "DROP SCHEMA IF EXISTS CORE" not in sql
    assert "PUBLIC_POLICY_SEARCH" not in sql
    assert "SWAP WITH RAW_RETAIL.CUSTOMERS_PREV" in restore
    assert "CORE." not in restore


def test_load_script_truncates_staging_tables_only():
    source = (ROOT / "scripts" / "load_olist_retail.py").read_text(encoding="utf-8")
    assert "TRUNCATE TABLE {RAW_SCHEMA}.{table}_STG" in source
    assert 'TRUNCATE TABLE {RAW_SCHEMA}.{table}"' not in source
    assert "servicing_app" in source
    assert "--reviewed-setup" in source
    assert "--publish-replace" in source
    assert "--skip-preflight" not in source
    assert 'validate_retail_tables(cur, "_STG")' in source
    assert "recover_swaps" in source
