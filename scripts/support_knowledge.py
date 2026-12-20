"""Load and validate candidate-authored support fixtures and knowledge documents."""

from __future__ import annotations

import itertools
import json
from datetime import date
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, TypeAdapter, ValidationError

from retail_olist import DEMO_ORDERS
from servicing_agent.config import RETAIL_DEMO_CUSTOMERS
from servicing_agent.models.support import (
    CaseNoteFixture,
    KnowledgeDocument,
    SupportFixtureSet,
    TicketEventFixture,
    TicketFixture,
    TranscriptFixture,
)

ROOT = Path(__file__).resolve().parents[1]
SYNTHETIC_DIR = ROOT / "data" / "synthetic"
KNOWLEDGE_DIR = ROOT / "knowledge"
EVALS_DIR = ROOT / "evals"

TICKETS_ADAPTER = TypeAdapter(list[TicketFixture])
EVENTS_ADAPTER = TypeAdapter(list[TicketEventFixture])
TRANSCRIPTS_ADAPTER = TypeAdapter(list[TranscriptFixture])
NOTES_ADAPTER = TypeAdapter(list[CaseNoteFixture])

FORBIDDEN_KNOWLEDGE_MARKERS = (
    "product_name_lenght",
    "product_description_lenght",
    "expected_behavior",
    "forbidden_disclosures",
    "expected_sources",
    "customer_unique_id",
    "ticket_id",
    "order_id",
    "transcript_text",
    "note_text",
    "review_comment_message",
    "payment_sequential",
)
KNOWLEDGE_CONTENT_KEYS = (
    "source_id",
    "policy_id",
    "title",
    "version",
    "effective_from",
    "effective_to",
    "product_category",
    "product_id",
)
ALLOWED_VISIBILITY = {"CUSTOMER", "INTERNAL"}
OUTCOME_DIR = EVALS_DIR / "expected_outcomes"


class ExpectedOutcome(BaseModel):
    scenario_id: str | None = None
    visible_facts: list[str] | str | None = None
    forbidden_disclosures: list[str] | str | None = None
    clarification_required: bool | None = None
    escalation_required: bool | None = None
    expected_sources: list[str] | str | None = None
    expected_tools: list[str] | None = None
    forbidden_sources: list[str] | None = None
    future_disclosures: list[str] | None = None


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_support_fixtures(directory: Path | None = None) -> SupportFixtureSet:
    directory = directory or SYNTHETIC_DIR
    return SupportFixtureSet(
        tickets=TICKETS_ADAPTER.validate_python(_read_json(directory / "tickets.json")),
        ticket_events=EVENTS_ADAPTER.validate_python(_read_json(directory / "ticket_events.json")),
        transcripts=TRANSCRIPTS_ADAPTER.validate_python(_read_json(directory / "transcripts.json")),
        case_notes=NOTES_ADAPTER.validate_python(_read_json(directory / "case_notes.json")),
    )


def parse_knowledge_markdown(path: Path) -> dict[str, Any] | None:
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        raise ValueError(f"{path} must start with frontmatter")
    parts = text.split("---\n", 2)
    if len(parts) != 3:
        raise ValueError(f"{path} must include a closing frontmatter marker")
    _, frontmatter, body = parts
    fields: dict[str, Any] = {}
    for raw_line in frontmatter.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if ":" not in line:
            raise ValueError(f"{path} has invalid frontmatter line: {line}")
        key, value = line.split(":", 1)
        key = key.strip()
        if key in fields or key not in (
            *KNOWLEDGE_CONTENT_KEYS,
            "doc_type",
            "visibility",
            "data_origin",
        ):
            raise ValueError(f"{path} has unknown or duplicate public document metadata")
        fields[key] = value.strip() or None
    chunk = body.strip()
    filled = bool(chunk) or any(fields.get(key) for key in KNOWLEDGE_CONTENT_KEYS)
    if not filled:
        return None
    if not chunk or not all(
        fields.get(k)
        for k in (
            "source_id",
            "doc_type",
            "title",
            "version",
            "effective_from",
            "visibility",
            "data_origin",
        )
    ):
        raise ValueError(f"{path} is missing required public metadata or body")
    fields["chunk_text"] = chunk
    if fields.get("effective_from"):
        fields["effective_from"] = date.fromisoformat(str(fields["effective_from"]))
    if fields.get("effective_to"):
        fields["effective_to"] = date.fromisoformat(str(fields["effective_to"]))
    return fields


def load_knowledge_documents(directory: Path | None = None) -> list[KnowledgeDocument]:
    directory = directory or KNOWLEDGE_DIR
    documents: list[KnowledgeDocument] = []
    for path in sorted(directory.rglob("*.md")):
        parsed = parse_knowledge_markdown(path)
        if parsed is None:
            continue
        documents.append(KnowledgeDocument.model_validate(parsed))
    return documents


def _duplicate_ids(values: list[str], label: str) -> list[str]:
    seen: set[str] = set()
    failures: list[str] = []
    for value in values:
        if value in seen:
            failures.append(f"duplicate {label} {value}")
        seen.add(value)
    return failures


def validate_support_fixtures(fixtures: SupportFixtureSet) -> list[str]:
    failures: list[str] = []
    for group, records in fixtures.model_dump().items():
        for index, record in enumerate(records):
            for field, value in record.items():
                if isinstance(value, str) and not value.strip():
                    failures.append(f"{group}[{index}].{field} is blank")
    failures.extend(_duplicate_ids([ticket.ticket_id for ticket in fixtures.tickets], "ticket_id"))
    failures.extend(
        _duplicate_ids([event.event_id for event in fixtures.ticket_events], "event_id")
    )
    failures.extend(
        _duplicate_ids(
            [transcript.interaction_id for transcript in fixtures.transcripts],
            "interaction_id",
        )
    )
    failures.extend(_duplicate_ids([note.note_id for note in fixtures.case_notes], "note_id"))
    tickets = {ticket.ticket_id: ticket for ticket in fixtures.tickets}
    for ticket in fixtures.tickets:
        if ticket.data_origin != "SYNTHETIC":
            failures.append(f"ticket {ticket.ticket_id} must use DATA_ORIGIN SYNTHETIC")
    for event in fixtures.ticket_events:
        ticket = tickets.get(event.ticket_id)
        if ticket is None:
            failures.append(f"event {event.event_id} references missing ticket")
            continue
        if event.customer_unique_id != ticket.customer_unique_id:
            failures.append(f"event {event.event_id} owner mismatch")
        if event.occurred_at < ticket.opened_at:
            failures.append(f"event {event.event_id} precedes ticket open")
        if event.data_origin != "SYNTHETIC":
            failures.append(f"event {event.event_id} must use DATA_ORIGIN SYNTHETIC")
    for transcript in fixtures.transcripts:
        ticket = tickets.get(transcript.ticket_id)
        if ticket is None or transcript.customer_unique_id != ticket.customer_unique_id:
            failures.append(f"transcript {transcript.interaction_id} owner mismatch")
            continue
        if transcript.visibility not in ALLOWED_VISIBILITY:
            failures.append(f"transcript {transcript.interaction_id} has invalid visibility")
        if transcript.interaction_ts < ticket.opened_at:
            failures.append(f"transcript {transcript.interaction_id} precedes ticket open")
        if transcript.data_origin != "SYNTHETIC":
            failures.append(
                f"transcript {transcript.interaction_id} must use DATA_ORIGIN SYNTHETIC"
            )
    for note in fixtures.case_notes:
        ticket = tickets.get(note.ticket_id)
        if ticket is None or note.customer_unique_id != ticket.customer_unique_id:
            failures.append(f"note {note.note_id} owner mismatch")
            continue
        if note.visibility not in ALLOWED_VISIBILITY:
            failures.append(f"note {note.note_id} has invalid visibility")
        if note.note_ts < ticket.opened_at:
            failures.append(f"note {note.note_id} precedes ticket open")
        if note.data_origin != "SYNTHETIC":
            failures.append(f"note {note.note_id} must use DATA_ORIGIN SYNTHETIC")
    return failures


def validate_knowledge_documents(documents: list[KnowledgeDocument]) -> list[str]:
    failures: list[str] = []
    failures.extend(_duplicate_ids([document.source_id for document in documents], "source_id"))
    versions: dict[tuple[str, str, str | None, str | None], list[KnowledgeDocument]] = {}
    for document in documents:
        if any(
            not field.strip()
            for field in (document.source_id, document.title, document.version, document.chunk_text)
        ):
            failures.append(f"{document.source_id} contains blank required fields")
        lowered = document.chunk_text.lower()
        if any(marker in lowered for marker in FORBIDDEN_KNOWLEDGE_MARKERS):
            failures.append(
                f"{document.source_id} contains private, evaluation or length-field markers"
            )
        if document.visibility != "PUBLIC":
            failures.append(f"{document.source_id} is not PUBLIC")
        if document.data_origin != "SYNTHETIC":
            failures.append(f"{document.source_id} must use DATA_ORIGIN SYNTHETIC")
        if document.effective_to and document.effective_to < document.effective_from:
            failures.append(f"{document.source_id} expires before it becomes effective")
        if document.doc_type == "POLICY" and not document.policy_id:
            failures.append(f"{document.source_id} is missing policy_id")
        family = (
            document.doc_type,
            document.policy_id or document.title,
            document.product_category,
            document.product_id,
        )
        versions.setdefault(family, []).append(document)
        if document.doc_type == "PRODUCT_GUIDE" and not (
            document.product_category or document.product_id
        ):
            failures.append(f"{document.source_id} needs a product category or product_id")
    for (_, policy_id, _, _), policy_versions in versions.items():
        failures.extend(
            _duplicate_ids([doc.version for doc in policy_versions], f"version for {policy_id}")
        )
        ordered = sorted(policy_versions, key=lambda item: item.effective_from)
        for previous, current in itertools.pairwise(ordered):
            previous_end = previous.effective_to or date.max
            if current.effective_from <= previous_end:
                failures.append(f"overlapping versions for {policy_id}")
    return failures


def _is_template(path: Path) -> bool:
    return path.name.endswith("_template.yaml") or path.name.endswith("_template.json")


def _nonempty(value: object) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, list):
        return any(_nonempty(item) for item in value)
    return True


def load_expected_outcomes(directory: Path | None = None) -> list[ExpectedOutcome]:
    directory = directory or OUTCOME_DIR
    outcomes: list[ExpectedOutcome] = []
    if not directory.exists():
        return outcomes
    for path in sorted(directory.glob("*.yaml")) + sorted(directory.glob("*.json")):
        if _is_template(path):
            continue
        payload = (
            yaml.safe_load(path.read_text(encoding="utf-8"))
            if path.suffix == ".yaml"
            else json.loads(path.read_text(encoding="utf-8"))
        )
        if not isinstance(payload, dict):
            raise TypeError(f"{path} must contain one expected-outcome object")
        outcomes.append(ExpectedOutcome.model_validate(payload))
    return outcomes


def outcome_is_complete(outcome: ExpectedOutcome) -> bool:
    return (
        _nonempty(outcome.scenario_id)
        and _nonempty(outcome.visible_facts)
        and (outcome.expected_sources == [] or _nonempty(outcome.expected_sources))
        and outcome.clarification_required is not None
        and outcome.escalation_required is not None
        and outcome.forbidden_disclosures is not None
    )


def validate_expected_outcomes(outcomes: list[ExpectedOutcome]) -> list[str]:
    failures: list[str] = []
    scenario_ids = [outcome.scenario_id for outcome in outcomes if outcome.scenario_id]
    failures.extend(_duplicate_ids(scenario_ids, "scenario_id"))
    for outcome in outcomes:
        label = outcome.scenario_id or "expected outcome"
        if not _nonempty(outcome.scenario_id):
            failures.append("expected outcome is missing scenario_id")
        if not _nonempty(outcome.visible_facts):
            failures.append(f"{label} is missing visible_facts")
        if outcome.forbidden_disclosures is None:
            failures.append(f"{label} is missing forbidden_disclosures")
        if outcome.clarification_required is None:
            failures.append(f"{label} is missing clarification_required")
        if outcome.escalation_required is None:
            failures.append(f"{label} is missing escalation_required")
        if outcome.expected_sources != [] and not _nonempty(outcome.expected_sources):
            failures.append(f"{label} is missing expected_sources")
    return failures


def validate_journey_completeness(fixtures: SupportFixtureSet) -> list[str]:
    failures: list[str] = []
    if not fixtures.tickets:
        failures.append("at least one ticket is required")
        return failures
    events_by_ticket = {event.ticket_id for event in fixtures.ticket_events}
    for ticket in fixtures.tickets:
        if ticket.ticket_id not in events_by_ticket:
            failures.append(f"ticket {ticket.ticket_id} needs at least one event")
    return failures


def validate_customer_b(
    fixtures: SupportFixtureSet, documents: list[KnowledgeDocument]
) -> list[str]:
    """Release preflight, stricter than the incremental loader; no invented policy IDs."""
    from datetime import datetime

    customer = next(c for c in RETAIL_DEMO_CUSTOMERS if c["key"] == "B")
    clock = datetime.fromisoformat(customer["as_of_options"][0])
    failures = []
    tickets = [
        t
        for t in fixtures.tickets
        if t.customer_unique_id == customer["customer_unique_id"]
        and t.order_id == DEMO_ORDERS["B"]
        and t.opened_at <= clock
    ]
    if not tickets:
        failures.append("B: missing linked ticket visible at first replay")
    for ticket in tickets:
        key = ticket.ticket_id
        if not any(e.ticket_id == key and e.occurred_at <= clock for e in fixtures.ticket_events):
            failures.append(f"{key}: missing visible event")
        if not any(
            t.ticket_id == key and t.visibility == "CUSTOMER" and t.interaction_ts <= clock
            for t in fixtures.transcripts
        ):
            failures.append(f"{key}: missing customer transcript at first replay")
        for visibility in ("CUSTOMER", "INTERNAL"):
            if not any(
                n.ticket_id == key and n.visibility == visibility and n.note_ts <= clock
                for n in fixtures.case_notes
            ):
                failures.append(f"{key}: missing {visibility} note at first replay")
    delivery = parse_knowledge_markdown(KNOWLEDGE_DIR / "policies" / "delivery.md")
    for label in customer["as_of_options"]:
        day = datetime.fromisoformat(label).date()
        if not delivery or not any(
            doc.doc_type == "POLICY"
            and doc.policy_id == delivery.get("policy_id")
            and doc.effective_from <= day <= (doc.effective_to or date.max)
            for doc in documents
        ):
            failures.append(f"B: missing effective delivery policy for {day}")
    return failures


def pending_business_content() -> dict[str, bool]:
    fixtures = load_support_fixtures()
    documents = load_knowledge_documents()
    outcomes = load_expected_outcomes()
    return {
        "support_fixtures_pending": not fixtures.tickets,
        "knowledge_documents_pending": not documents,
        "evaluation_expectations_pending": not outcomes
        or not all(outcome_is_complete(outcome) for outcome in outcomes),
    }


def fixture_validation_error(exc: ValidationError) -> str:
    return str(exc)
