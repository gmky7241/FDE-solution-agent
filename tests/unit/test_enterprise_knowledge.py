from servicing_agent.knowledge.enterprise_allowlist import (
    APPROVED_ARTICLE_IDS,
    is_approved_article,
)
from servicing_agent.models.enterprise import EnterpriseSession, UnavailableRecord
from servicing_agent.tools import knowledge_enterprise


def test_allowlist_excludes_internal_article():
    assert "ART-055" not in APPROVED_ARTICLE_IDS
    assert len(APPROVED_ARTICLE_IDS) == 54
    assert is_approved_article("ART-001")
    assert not is_approved_article("ART-055")


def test_direct_lookup_rejects_unapproved_article(monkeypatch):
    monkeypatch.setattr(knowledge_enterprise, "session_is_authorized", lambda *args, **kwargs: True)
    session = EnterpriseSession(account_id="ACC-TEST", user_id="USER-TEST")
    result = knowledge_enterprise.get_knowledge_article(object(), session, "ART-055")
    assert result == UnavailableRecord(record_type="knowledge_article")


def test_search_adapter_reports_technical_failure_separately(monkeypatch):
    monkeypatch.setattr(knowledge_enterprise, "session_is_authorized", lambda *args, **kwargs: True)

    def boom(*args, **kwargs):
        raise RuntimeError("warehouse timeout")

    monkeypatch.setattr(knowledge_enterprise, "fetch_value", boom)
    session = EnterpriseSession(account_id="ACC-TEST", user_id="USER-TEST")
    result = knowledge_enterprise.search_product_guidance(object(), session, "invoice recipient")
    assert result == UnavailableRecord(record_type="knowledge_search_error")


def test_search_adapter_reports_suspended_service_as_inactive(monkeypatch):
    monkeypatch.setattr(knowledge_enterprise, "session_is_authorized", lambda *args, **kwargs: True)

    def boom(*args, **kwargs):
        raise RuntimeError("Search service ENTERPRISE_KNOWLEDGE_SEARCH is suspended")

    monkeypatch.setattr(knowledge_enterprise, "fetch_value", boom)
    session = EnterpriseSession(account_id="ACC-TEST", user_id="USER-TEST")
    result = knowledge_enterprise.search_product_guidance(object(), session, "invoice recipient")
    assert result == UnavailableRecord(record_type="knowledge_search")
