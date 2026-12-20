"""Load and validate candidate-authored support fixtures and knowledge documents."""

from __future__ import annotations

import itertools
import json
from datetime import date
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter, ValidationError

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


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_support_fixtures(directory: Path = SYNTHETIC_DIR) -> SupportFixtureSet:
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
        fields[key.strip()] = value.strip() or None
    chunk = body.strip()
    filled = bool(chunk) or any(fields.get(key) for key in KNOWLEDGE_CONTENT_KEYS)
    if not filled:
        return None
    if not fields.get("source_id") or not chunk:
        raise ValueError(f"{path} is incomplete; source_id and body are required")
    fields["chunk_text"] = chunk
    if fields.get("effective_from"):
        fields["effective_from"] = date.fromisoformat(str(fields["effective_from"]))
    if fields.get("effective_to"):
        fields["effective_to"] = date.fromisoformat(str(fields["effective_to"]))
    return fields


def load_knowledge_documents(directory: Path = KNOWLEDGE_DIR) -> list[KnowledgeDocument]:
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
    versions: dict[str, list[KnowledgeDocument]] = {}
    for document in documents:
        lowered = document.chunk_text.lower()
        if any(marker in lowered for marker in FORBIDDEN_KNOWLEDGE_MARKERS):
            failures.append(
                f"{document.source_id} contains forbidden evaluation or length-field text"
            )
        if document.visibility != "PUBLIC":
            failures.append(f"{document.source_id} is not PUBLIC")
        if document.data_origin != "SYNTHETIC":
            failures.append(f"{document.source_id} must use DATA_ORIGIN SYNTHETIC")
        if document.effective_to and document.effective_to < document.effective_from:
            failures.append(f"{document.source_id} expires before it becomes effective")
        if document.doc_type == "POLICY":
            if not document.policy_id:
                failures.append(f"{document.source_id} is missing policy_id")
            versions.setdefault(document.policy_id or document.source_id, []).append(document)
        if document.doc_type == "PRODUCT_GUIDE" and not (
            document.product_category or document.product_id
        ):
            failures.append(f"{document.source_id} needs a product category or product_id")
    for policy_id, policy_versions in versions.items():
        ordered = sorted(policy_versions, key=lambda item: item.effective_from)
        for previous, current in itertools.pairwise(ordered):
            previous_end = previous.effective_to or date.max
            if current.effective_from <= previous_end:
                failures.append(f"overlapping versions for {policy_id}")
    return failures


def pending_business_content() -> dict[str, bool]:
    fixtures = load_support_fixtures()
    documents = load_knowledge_documents()
    return {
        "support_fixtures_pending": not fixtures.tickets,
        "knowledge_documents_pending": not documents,
        "evaluation_expectations_pending": not any(
            path
            for path in list(EVALS_DIR.rglob("*.yaml")) + list(EVALS_DIR.rglob("*.json"))
            if not path.name.endswith("_template.yaml")
        ),
    }


def fixture_validation_error(exc: ValidationError) -> str:
    return str(exc)
