"""Typed enterprise retrieval contracts. Session identity stays outside tool arguments."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class EnterpriseSession(BaseModel):
    account_id: str
    user_id: str
    authorization_scope: Literal["reporter"] = "reporter"
    as_of: datetime | None = None


class UnavailableRecord(BaseModel):
    available: Literal[False] = False
    record_type: str


class SessionRejected(BaseModel):
    available: Literal[False] = False
    record_type: str = "session"
    reason: str = "unavailable"


class AccountProfile(BaseModel):
    available: Literal[True] = True
    account_id: str
    account_name: str | None
    account_type: str | None
    industry: str | None
    country: str | None
    region: str | None
    status: str | None
    snapshot_basis: str = "DATASET_SNAPSHOT"


class TicketSummary(BaseModel):
    ticket_id: str
    account_id: str
    reporter_id: str
    subject: str | None
    priority: str | None
    status: str | None
    ticket_type: str | None
    channel: str | None
    created_at: datetime | None
    resolved_at: datetime | None
    status_basis: str = "DATASET_SNAPSHOT"


class TicketPage(BaseModel):
    available: Literal[True] = True
    tickets: list[TicketSummary]
    page: int
    page_size: int
    total_count: int
    has_more: bool
    status_basis: str = "DATASET_SNAPSHOT"


class TicketDetails(TicketSummary):
    available: Literal[True] = True
    description: str | None
    source_conversation_id: str | None
    quality_flags: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class PublicComment(BaseModel):
    comment_id: str
    conversation_id: str
    ticket_id: str
    author_id: str | None
    body: str | None
    created_at: datetime | None
    limitations: list[str] = Field(default_factory=list)


class TicketConversation(BaseModel):
    available: Literal[True] = True
    ticket_id: str
    comments: list[PublicComment]
    page: int
    page_size: int
    total_count: int
    has_more: bool


class LatestTicketUpdate(BaseModel):
    available: Literal[True] = True
    ticket_id: str
    update_kind: str
    occurred_at: datetime | None
    summary: str | None
    status_basis: str = "DATASET_SNAPSHOT"
    limitations: list[str] = Field(default_factory=list)


class KnowledgeArticleSummary(BaseModel):
    article_id: str
    title: str
    audience: str
    status: str


class KnowledgeArticlePage(BaseModel):
    available: Literal[True] = True
    articles: list[KnowledgeArticleSummary]
    page: int
    page_size: int
    total_count: int
    has_more: bool


class KnowledgeArticle(BaseModel):
    available: Literal[True] = True
    article_id: str
    title: str
    content_text: str
    audience: str
    status: str
    modified_at: datetime | None
