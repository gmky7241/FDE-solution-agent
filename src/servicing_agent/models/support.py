"""Typed contracts for synthetic support history and public knowledge."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

Visibility = Literal["CUSTOMER", "INTERNAL"]
DataOrigin = Literal["SYNTHETIC"]
DocumentType = Literal["POLICY", "PRODUCT_GUIDE", "FAQ", "PROCEDURE"]


class SupportTicket(BaseModel):
    available: Literal[True] = True
    ticket_id: str
    customer_unique_id: str
    order_id: str
    category: str
    subject: str
    opened_at: datetime
    visible_status: str | None
    visible_status_at: datetime | None
    data_origin: str = "SYNTHETIC"


class TicketEvent(BaseModel):
    event_id: str
    ticket_id: str
    customer_unique_id: str
    occurred_at: datetime
    status: str
    event_type: str
    customer_summary: str
    data_origin: str = "SYNTHETIC"


class SupportInteraction(BaseModel):
    record_id: str
    record_type: Literal["transcript", "case_note"]
    ticket_id: str
    customer_unique_id: str
    occurred_at: datetime
    text: str
    visibility: Literal["CUSTOMER"]
    data_origin: str = "SYNTHETIC"


class KnowledgeDocument(BaseModel):
    source_id: str
    doc_type: DocumentType
    policy_id: str | None = None
    title: str
    version: str
    effective_from: date
    effective_to: date | None = None
    visibility: Literal["PUBLIC"]
    product_category: str | None = None
    product_id: str | None = None
    chunk_text: str
    data_origin: str = "SYNTHETIC"


class KnowledgeCitation(BaseModel):
    source_id: str
    doc_type: DocumentType
    policy_id: str | None = None
    title: str
    version: str
    effective_from: date
    effective_to: date | None = None
    product_category: str | None = None
    product_id: str | None = None
    data_origin: str


class TicketFixture(BaseModel):
    ticket_id: str
    customer_unique_id: str
    order_id: str
    category: str
    subject: str
    opened_at: datetime
    data_origin: DataOrigin = "SYNTHETIC"


class TicketEventFixture(BaseModel):
    event_id: str
    ticket_id: str
    customer_unique_id: str
    occurred_at: datetime
    status: str
    event_type: str
    customer_summary: str
    data_origin: DataOrigin = "SYNTHETIC"


class TranscriptFixture(BaseModel):
    interaction_id: str
    ticket_id: str
    customer_unique_id: str
    interaction_ts: datetime
    transcript_text: str
    visibility: Visibility
    data_origin: DataOrigin = "SYNTHETIC"


class CaseNoteFixture(BaseModel):
    note_id: str
    ticket_id: str
    customer_unique_id: str
    note_ts: datetime
    note_text: str
    visibility: Visibility
    data_origin: DataOrigin = "SYNTHETIC"


class SupportFixtureSet(BaseModel):
    tickets: list[TicketFixture] = Field(default_factory=list)
    ticket_events: list[TicketEventFixture] = Field(default_factory=list)
    transcripts: list[TranscriptFixture] = Field(default_factory=list)
    case_notes: list[CaseNoteFixture] = Field(default_factory=list)
