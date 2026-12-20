from pathlib import Path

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


def test_identity_views_are_narrow_and_reporter_aware():
    sql = _statements("09_identity_views.sql")
    assert "CRM.CUSTOMER_USER_MEMBERSHIP" in sql
    assert "ROLE = 'customer'" in sql
    assert "SUPPORT.CUSTOMER_QUALITY_FLAGS" in sql
    assert "DETAIL" not in sql.split("CREATE OR REPLACE VIEW SUPPORT.CUSTOMER_QUALITY_FLAGS", 1)[1]
    assert "T.REPORTER_ID" in sql
    assert "VISIBILITY = 'public'" in sql
    assert "CRM.OPPORTUNITIES" not in sql
    assert "SERVICING_POC_DB" not in sql


def test_identity_grants_stay_least_privilege():
    sql = _statements("10_identity_grants.sql")
    assert "CRM.CUSTOMER_USER_MEMBERSHIP" in sql
    assert "SUPPORT.CUSTOMER_QUALITY_FLAGS" in sql
    assert "GRANT SELECT ON TABLE" not in sql
    assert "GRANT SELECT ON VIEW ENTERPRISE_SERVICING_DB.CRM.USERS" not in sql
    assert "TO ROLE ENTERPRISE_SERVICING_APP_ROLE" in sql
    assert "TO ROLE SERVICING_APP_ROLE" not in sql
    assert "CALL_TRANSCRIPTS" not in sql
    assert "SERVICING_POC_DB" not in sql


def test_search_setup_stays_inactive_until_inventory_approval():
    sql = _read("11_search_setup.sql")
    statements = _statements("11_search_setup.sql")
    assert "DO NOT EXECUTE" in sql
    assert "CREATE CORTEX SEARCH SERVICE" not in statements
    assert "ART-055" in sql
    assert "REVIEWED_FOR_SEARCH" in sql


def test_search_activation_indexes_only_approved_public_articles():
    sql = _statements("13_search_activation.sql")
    assert "CREATE CORTEX SEARCH SERVICE IF NOT EXISTS ENTERPRISE_KNOWLEDGE_SEARCH" in sql
    assert "ARTICLE_ID <> 'ART-055'" in sql
    assert "AUDIENCE = 'public'" in sql
    assert "TO ROLE ENTERPRISE_SERVICING_APP_ROLE" in sql
    assert "TO ROLE SERVICING_APP_ROLE" not in sql
    assert "SERVICING_POC_DB" not in sql
    assert "AUTO_SUSPEND = 1800" in sql
