import json
from datetime import datetime
from pathlib import Path

from servicing_agent.models.retail import RetailSession, UnavailableRecord
from servicing_agent.models.support import (
    CaseNoteFixture,
    KnowledgeDocument,
    SupportFixtureSet,
    TicketEventFixture,
    TicketFixture,
)
from servicing_agent.tools.knowledge_retail import (
    customer_citation,
    get_applicable_policy,
    policy_effective_on,
    search_retail_guidance,
)
from servicing_agent.tools.support import (
    get_interactions,
    get_ticket,
    get_ticket_events,
    list_tickets,
)
from support_knowledge import (
    load_expected_outcomes,
    load_knowledge_documents,
    load_support_fixtures,
    parse_knowledge_markdown,
    pending_business_content,
    validate_customer_b,
    validate_expected_outcomes,
    validate_journey_completeness,
    validate_knowledge_documents,
    validate_support_fixtures,
)

CUSTOMER = "7c9413ff10fed052fb495b0ad0cec637"
SESSION = RetailSession(customer_unique_id=CUSTOMER, as_of=datetime(2018, 4, 1, 12, 0, 0))


def test_blank_business_content_stays_pending(tmp_path: Path, monkeypatch):
    for name in ("tickets", "ticket_events", "transcripts", "case_notes"):
        (tmp_path / f"{name}.json").write_text("[]")
    (tmp_path / "policies").mkdir()
    (tmp_path / "policies/delivery.md").write_text("---\ndoc_type: POLICY\n---\n")
    monkeypatch.setattr("support_knowledge.SYNTHETIC_DIR", tmp_path)
    monkeypatch.setattr("support_knowledge.KNOWLEDGE_DIR", tmp_path)
    monkeypatch.setattr("support_knowledge.OUTCOME_DIR", tmp_path / "outcomes")
    fixtures = load_support_fixtures()
    documents = load_knowledge_documents()
    pending = pending_business_content()
    assert fixtures.tickets == []
    assert documents == []
    assert len(validate_customer_b(fixtures, documents)) == 3
    assert pending["support_fixtures_pending"] is True
    assert pending["knowledge_documents_pending"] is True
    assert pending["evaluation_expectations_pending"] is True


def test_blank_knowledge_templates_are_not_loaded(tmp_path):
    path = tmp_path / "delivery.md"
    path.write_text("---\nsource_id:\ndoc_type: POLICY\n---\n")
    delivery = parse_knowledge_markdown(path)
    assert delivery is None


def test_support_validator_rejects_owner_mismatch():
    fixtures = SupportFixtureSet(
        tickets=[
            TicketFixture(
                ticket_id="T1",
                customer_unique_id="cust-a",
                order_id="order-a",
                category="delivery",
                subject="pending candidate subject",
                opened_at=datetime(2018, 4, 1, 9, 0, 0),
            )
        ],
        ticket_events=[
            TicketEventFixture(
                event_id="E1",
                ticket_id="T1",
                customer_unique_id="cust-b",
                occurred_at=datetime(2018, 4, 1, 9, 5, 0),
                status="OPEN",
                event_type="opened",
                customer_summary="pending candidate event",
            )
        ],
        case_notes=[
            CaseNoteFixture(
                note_id="N1",
                ticket_id="T1",
                customer_unique_id="cust-a",
                note_ts=datetime(2018, 4, 1, 9, 6, 0),
                note_text="pending candidate note",
                visibility="INTERNAL",
            )
        ],
    )
    failures = validate_support_fixtures(fixtures)
    assert "event E1 owner mismatch" in failures


def test_knowledge_validator_rejects_overlapping_policy_versions():
    documents = [
        KnowledgeDocument(
            source_id="SRC1",
            doc_type="POLICY",
            policy_id="POL_DELIVERY",
            title="Delivery",
            version="v1",
            effective_from=datetime(2017, 1, 1).date(),
            effective_to=datetime(2018, 6, 1).date(),
            visibility="PUBLIC",
            chunk_text="Candidate-authored delivery rule.",
        ),
        KnowledgeDocument(
            source_id="SRC2",
            doc_type="POLICY",
            policy_id="POL_DELIVERY",
            title="Delivery",
            version="v2",
            effective_from=datetime(2018, 1, 1).date(),
            visibility="PUBLIC",
            chunk_text="Candidate-authored later delivery rule.",
        ),
    ]
    assert "overlapping versions for POL_DELIVERY" in validate_knowledge_documents(documents)


def test_policy_effective_window_uses_as_of_date():
    document = {
        "effective_from": "2018-01-01",
        "effective_to": "2018-03-31",
    }
    assert policy_effective_on(document, datetime(2018, 3, 15, 12, 0, 0)) is True
    assert policy_effective_on(document, datetime(2018, 4, 1, 12, 0, 0)) is False


def test_support_tools_bind_session_customer_and_hide_missing_tickets(monkeypatch):
    calls: list[tuple[str, tuple]] = []

    def fake_fetch_all(_conn, sql, params=None):
        calls.append((sql, params or ()))
        return []

    def fake_fetch_one(_conn, sql, params=None):
        calls.append((sql, params or ()))

    monkeypatch.setattr("servicing_agent.tools.support.fetch_all", fake_fetch_all)
    monkeypatch.setattr("servicing_agent.tools.support.fetch_one", fake_fetch_one)
    assert list_tickets(object(), SESSION) == []
    assert get_ticket(object(), SESSION, "missing-ticket") == UnavailableRecord(
        record_type="ticket"
    )
    assert get_ticket_events(object(), SESSION, "missing-ticket") == UnavailableRecord(
        record_type="ticket"
    )
    assert get_interactions(object(), SESSION, "missing-ticket") == UnavailableRecord(
        record_type="ticket"
    )
    sql, params = calls[0]
    assert "SUPPORT.CUSTOMER_TICKETS" in sql
    assert "CUSTOMER_UNIQUE_ID = %s" in sql
    assert "OPENED_AT <= %s" in sql
    assert CUSTOMER in params
    foreign_calls = [call for call in calls if "T.TICKET_ID = %s" in call[0]]
    assert foreign_calls
    assert all(CUSTOMER in call[1] for call in foreign_calls)
    assert all("missing-ticket" in call[1] for call in foreign_calls)
    joined = "\n".join(call[0] for call in calls)
    assert "SUPPORT.CASE_NOTES" not in joined
    assert "SUPPORT.TRANSCRIPTS" not in joined
    assert "evals/" not in joined


def test_owned_interactions_query_customer_views_only(monkeypatch):
    calls: list[str] = []

    def fake_fetch_one(_conn, sql, params=None):
        calls.append(sql)
        return {
            "ticket_id": "T1",
            "customer_unique_id": CUSTOMER,
            "order_id": "order-a",
            "category": "delivery",
            "subject": "pending",
            "opened_at": datetime(2018, 3, 1, 9, 0, 0),
            "visible_status": "OPEN",
            "visible_status_at": datetime(2018, 3, 1, 9, 0, 0),
            "data_origin": "SYNTHETIC",
        }

    def fake_fetch_all(_conn, sql, params=None):
        calls.append(sql)
        return []

    monkeypatch.setattr("servicing_agent.tools.support.fetch_one", fake_fetch_one)
    monkeypatch.setattr("servicing_agent.tools.support.fetch_all", fake_fetch_all)
    assert get_interactions(object(), SESSION, "T1") == []
    joined = "\n".join(calls)
    assert "SUPPORT.CUSTOMER_TRANSCRIPTS" in joined
    assert "SUPPORT.CUSTOMER_CASE_NOTES" in joined
    assert "VISIBILITY = 'CUSTOMER'" in joined
    assert "INTERNAL" not in joined


def test_applicable_policy_uses_public_view_and_as_of(monkeypatch):
    rows = [
        {
            "source_id": "SRC2",
            "doc_type": "POLICY",
            "policy_id": "POL_DELIVERY",
            "title": "Delivery",
            "version": "v2",
            "effective_from": "2018-04-01",
            "effective_to": None,
            "visibility": "PUBLIC",
            "product_category": None,
            "product_id": None,
            "chunk_text": "Later candidate rule.",
            "data_origin": "SYNTHETIC",
        },
        {
            "source_id": "SRC1",
            "doc_type": "POLICY",
            "policy_id": "POL_DELIVERY",
            "title": "Delivery",
            "version": "v1",
            "effective_from": "2017-01-01",
            "effective_to": "2018-03-31",
            "visibility": "PUBLIC",
            "product_category": None,
            "product_id": None,
            "chunk_text": "Earlier candidate rule.",
            "data_origin": "SYNTHETIC",
        },
    ]

    def fake_fetch_all(_conn, sql, params=None):
        assert "SEARCH.RETAIL_PUBLIC_DOCUMENTS" in sql
        assert params == ("POL_DELIVERY",)
        return rows

    monkeypatch.setattr("servicing_agent.tools.knowledge_retail.fetch_all", fake_fetch_all)
    current = get_applicable_policy(object(), SESSION, "POL_DELIVERY")
    assert isinstance(current, KnowledgeDocument)
    assert current.source_id == "SRC2"
    expired_session = RetailSession(
        customer_unique_id=CUSTOMER, as_of=datetime(2018, 3, 15, 12, 0, 0)
    )
    earlier = get_applicable_policy(object(), expired_session, "POL_DELIVERY")
    assert isinstance(earlier, KnowledgeDocument)
    assert earlier.source_id == "SRC1"


def test_search_skips_private_and_expired_documents(monkeypatch):
    payload = [
        {
            "SOURCE_ID": "PRIV1",
            "DOC_TYPE": "POLICY",
            "POLICY_ID": "POL_INTERNAL",
            "TITLE": "Internal",
            "VERSION": "v1",
            "EFFECTIVE_FROM": "2017-01-01",
            "EFFECTIVE_TO": None,
            "VISIBILITY": "INTERNAL",
            "PRODUCT_CATEGORY": None,
            "PRODUCT_ID": None,
            "CHUNK_TEXT": "Hidden",
            "DATA_ORIGIN": "SYNTHETIC",
        },
        {
            "SOURCE_ID": "OLD1",
            "DOC_TYPE": "POLICY",
            "POLICY_ID": "POL_DELIVERY",
            "TITLE": "Delivery",
            "VERSION": "v1",
            "EFFECTIVE_FROM": "2017-01-01",
            "EFFECTIVE_TO": "2018-03-01",
            "VISIBILITY": "PUBLIC",
            "PRODUCT_CATEGORY": None,
            "PRODUCT_ID": None,
            "CHUNK_TEXT": "Expired candidate rule.",
            "DATA_ORIGIN": "SYNTHETIC",
        },
        {
            "SOURCE_ID": "PUB1",
            "DOC_TYPE": "POLICY",
            "POLICY_ID": "POL_DELIVERY",
            "TITLE": "Delivery",
            "VERSION": "v2",
            "EFFECTIVE_FROM": "2018-03-02",
            "EFFECTIVE_TO": None,
            "VISIBILITY": "PUBLIC",
            "PRODUCT_CATEGORY": None,
            "PRODUCT_ID": None,
            "CHUNK_TEXT": "Current candidate rule.",
            "DATA_ORIGIN": "SYNTHETIC",
        },
    ]

    def fake_fetch_value(_conn, sql, params=None):
        assert "SEARCH_PREVIEW" in sql
        assert params is not None
        assert "RETAIL_POLICY_SEARCH" in str(params[0])
        return payload

    monkeypatch.setattr("servicing_agent.tools.knowledge_retail.fetch_value", fake_fetch_value)
    monkeypatch.setattr(
        "servicing_agent.tools.knowledge_retail.fetch_all",
        lambda *_: [{k.lower(): v for k, v in payload[2].items()}],
    )
    results = search_retail_guidance(object(), SESSION, "delivery")
    assert [document.source_id for document in results] == ["PUB1"]
    citation = customer_citation(results[0])
    assert citation.source_id == "PUB1"
    assert citation.version == "v2"
    assert citation.data_origin == "SYNTHETIC"
    assert citation.title == "Delivery"
    assert not hasattr(citation, "chunk_text")
    monkeypatch.setattr("servicing_agent.tools.knowledge_retail.fetch_all", lambda *_: [])
    assert search_retail_guidance(object(), SESSION, "delivery") == []


def test_search_excludes_future_policies_and_mismatched_categories(monkeypatch):
    payload = [
        {
            "SOURCE_ID": "FUTURE1",
            "DOC_TYPE": "POLICY",
            "POLICY_ID": "POL_DELIVERY",
            "TITLE": "Delivery",
            "VERSION": "v3",
            "EFFECTIVE_FROM": "2018-05-01",
            "EFFECTIVE_TO": None,
            "VISIBILITY": "PUBLIC",
            "PRODUCT_CATEGORY": "furniture_decor",
            "PRODUCT_ID": None,
            "CHUNK_TEXT": "Future candidate rule.",
            "DATA_ORIGIN": "SYNTHETIC",
        },
        {
            "SOURCE_ID": "CAT1",
            "DOC_TYPE": "PRODUCT_GUIDE",
            "POLICY_ID": None,
            "TITLE": "Garden tools",
            "VERSION": "v1",
            "EFFECTIVE_FROM": "2017-01-01",
            "EFFECTIVE_TO": None,
            "VISIBILITY": "PUBLIC",
            "PRODUCT_CATEGORY": "garden_tools",
            "PRODUCT_ID": None,
            "CHUNK_TEXT": "Candidate garden-tools guide.",
            "DATA_ORIGIN": "SYNTHETIC",
        },
        {
            "SOURCE_ID": "CAT2",
            "DOC_TYPE": "PRODUCT_GUIDE",
            "POLICY_ID": None,
            "TITLE": "Furniture",
            "VERSION": "v1",
            "EFFECTIVE_FROM": "2017-01-01",
            "EFFECTIVE_TO": None,
            "VISIBILITY": "PUBLIC",
            "PRODUCT_CATEGORY": "furniture_decor",
            "PRODUCT_ID": None,
            "CHUNK_TEXT": "Candidate furniture guide.",
            "DATA_ORIGIN": "SYNTHETIC",
        },
        {
            "SOURCE_ID": "ORIGIN1",
            "DOC_TYPE": "POLICY",
            "POLICY_ID": "POL_DELIVERY",
            "TITLE": "Delivery",
            "VERSION": "v2",
            "EFFECTIVE_FROM": "2018-03-02",
            "EFFECTIVE_TO": None,
            "VISIBILITY": "PUBLIC",
            "PRODUCT_CATEGORY": "furniture_decor",
            "PRODUCT_ID": None,
            "CHUNK_TEXT": "Unlabeled origin.",
            "DATA_ORIGIN": "OLIST",
        },
    ]

    def fake_fetch_value(_conn, sql, params=None):
        assert params is not None
        request = json.loads(str(params[1]))
        assert {"@eq": {"PRODUCT_CATEGORY": "furniture_decor"}} in request["filter"]["@and"]
        assert request["limit"] > 4
        return payload

    monkeypatch.setattr("servicing_agent.tools.knowledge_retail.fetch_value", fake_fetch_value)
    monkeypatch.setattr(
        "servicing_agent.tools.knowledge_retail.fetch_all",
        lambda *_: [{k.lower(): v for k, v in payload[2].items()}],
    )
    results = search_retail_guidance(
        object(), SESSION, "delivery", product_category="furniture_decor"
    )
    assert [document.source_id for document in results] == ["CAT2"]
    citation = customer_citation(results[0])
    assert citation.product_category == "furniture_decor"
    assert citation.effective_from.isoformat() == "2017-01-01"


def test_one_customer_journey_does_not_require_all_demo_customers():
    fixtures = SupportFixtureSet(
        tickets=[
            TicketFixture(
                ticket_id="T1",
                customer_unique_id="cust-a",
                order_id="order-a",
                category="delivery",
                subject="pending candidate subject",
                opened_at=datetime(2018, 4, 1, 9, 0, 0),
            )
        ],
        ticket_events=[
            TicketEventFixture(
                event_id="E1",
                ticket_id="T1",
                customer_unique_id="cust-a",
                occurred_at=datetime(2018, 4, 1, 9, 5, 0),
                status="OPEN",
                event_type="opened",
                customer_summary="pending candidate event",
            )
        ],
    )
    assert validate_support_fixtures(fixtures) == []
    assert validate_journey_completeness(fixtures) == []
    incomplete = SupportFixtureSet(tickets=fixtures.tickets)
    assert "ticket T1 needs at least one event" in validate_journey_completeness(incomplete)


def test_scenario_files_do_not_complete_evaluation_expectations(tmp_path, monkeypatch):
    outcome_dir = tmp_path / "expected_outcomes"
    scenario_dir = tmp_path / "scenarios"
    outcome_dir.mkdir()
    scenario_dir.mkdir()
    (outcome_dir / "outcome_template.yaml").write_text(
        "scenario_id:\nvisible_facts:\nforbidden_disclosures:\n"
        "clarification_required:\nescalation_required:\nexpected_sources:\n",
        encoding="utf-8",
    )
    (scenario_dir / "journey_one.yaml").write_text(
        "scenario_id: journey-one\ncustomer_question: pending\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("support_knowledge.OUTCOME_DIR", outcome_dir)
    monkeypatch.setattr("support_knowledge.EVALS_DIR", tmp_path)
    assert load_expected_outcomes() == []
    pending = pending_business_content()
    assert pending["evaluation_expectations_pending"] is True


def test_expected_outcome_requires_completed_fields(tmp_path, monkeypatch):
    outcome_dir = tmp_path / "expected_outcomes"
    outcome_dir.mkdir()
    (outcome_dir / "journey_one.yaml").write_text(
        "scenario_id: journey-one\n"
        "visible_facts:\n"
        "  - pending candidate fact\n"
        "forbidden_disclosures:\n"
        "  - pending candidate disclosure\n"
        "clarification_required: false\n"
        "escalation_required: true\n"
        "expected_sources:\n"
        "  - pending candidate source\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("support_knowledge.OUTCOME_DIR", outcome_dir)
    outcomes = load_expected_outcomes(outcome_dir)
    assert validate_expected_outcomes(outcomes) == []
    (outcome_dir / "incomplete.yaml").write_text(
        "scenario_id: incomplete\nvisible_facts:\nforbidden_disclosures:\n"
        "clarification_required: false\nescalation_required: false\nexpected_sources:\n",
        encoding="utf-8",
    )
    incomplete = load_expected_outcomes(outcome_dir)
    failures = validate_expected_outcomes(incomplete)
    assert "incomplete is missing visible_facts" in failures
    assert "incomplete is missing expected_sources" in failures
