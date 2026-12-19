"""Ticket contract used by retrieval tools."""

from datetime import datetime

from pydantic import BaseModel


class Ticket(BaseModel):
    ticket_id: str
    status: str
    category: str
    subject: str
    opened_at: datetime
    last_updated: datetime
    data_origin: str
