"""Simulated escalation writes with duplicate prevention for open records."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from typing import Any

from servicing_agent.models.response import EscalationReceipt
from servicing_agent.services.snowflake import execute, fetch_all, fetch_one
from servicing_agent.tools.customer import assert_session_customer

OPEN_STATUS = "OPEN"


def normalize_reason(reason: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "_", reason.strip().lower()).strip("_")
    return cleaned or "unspecified"


def duplicate_key(customer_id: str, ticket_id: str | None, reason: str) -> str:
    ticket_part = ticket_id or "none"
    return f"{customer_id}|{ticket_part}|{normalize_reason(reason)}|{OPEN_STATUS}"


def find_open_duplicate(conn: Any, key: str) -> dict[str, Any] | None:
    return fetch_one(
        conn,
        """
        SELECT ESCALATION_ID, CUSTOMER_ID, TICKET_ID, REASON, SUMMARY,
               EVIDENCE_IDS, CREATED_AT, DUPLICATE_KEY, STATUS
        FROM APP.ESCALATIONS
        WHERE DUPLICATE_KEY = %s AND STATUS = %s
        ORDER BY CREATED_AT
        LIMIT 1
        """,
        (key, OPEN_STATUS),
    )


def list_open_escalations(conn: Any, customer_id: str) -> list[dict[str, Any]]:
    customer_id = assert_session_customer(customer_id)
    return fetch_all(
        conn,
        """
        SELECT ESCALATION_ID, TICKET_ID, REASON, SUMMARY, EVIDENCE_IDS, CREATED_AT, STATUS
        FROM APP.ESCALATIONS
        WHERE CUSTOMER_ID = %s AND STATUS = 'OPEN'
        ORDER BY CREATED_AT DESC
        """,
        (customer_id,),
    )


def create_escalation(
    conn: Any,
    customer_id: str,
    reason: str,
    summary: str,
    evidence_ids: list[str],
    ticket_id: str | None = None,
) -> dict[str, Any]:
    customer_id = assert_session_customer(customer_id)
    key = duplicate_key(customer_id, ticket_id, reason)
    existing = find_open_duplicate(conn, key)
    if existing:
        return {
            "created": False,
            "duplicate": True,
            "receipt": _receipt(existing),
        }

    escalation_id = f"ESC_{uuid.uuid4().hex[:10].upper()}"
    created_at = datetime.now(UTC).replace(tzinfo=None)
    evidence = ",".join(evidence_ids)
    execute(
        conn,
        """
        INSERT INTO APP.ESCALATIONS (
          ESCALATION_ID, CUSTOMER_ID, TICKET_ID, REASON, SUMMARY,
          EVIDENCE_IDS, CREATED_AT, DUPLICATE_KEY, STATUS, DATA_ORIGIN
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            escalation_id,
            customer_id,
            ticket_id,
            reason,
            summary,
            evidence,
            created_at,
            key,
            OPEN_STATUS,
            "RUNTIME",
        ),
    )
    written = fetch_one(
        conn,
        """
        SELECT ESCALATION_ID, CUSTOMER_ID, TICKET_ID, REASON, SUMMARY,
               EVIDENCE_IDS, CREATED_AT, DUPLICATE_KEY, STATUS
        FROM APP.ESCALATIONS
        WHERE ESCALATION_ID = %s AND CUSTOMER_ID = %s
        """,
        (escalation_id, customer_id),
    )
    if not written:
        raise RuntimeError("Escalation write could not be verified.")
    return {"created": True, "duplicate": False, "receipt": _receipt(written)}


def _receipt(row: dict[str, Any]) -> dict[str, Any]:
    created = row["created_at"]
    timestamp = created.isoformat(sep=" ") if hasattr(created, "isoformat") else str(created)
    receipt = EscalationReceipt(
        escalation_id=row["escalation_id"],
        timestamp=timestamp,
        reason=row["reason"],
        summary=row["summary"],
        next_step=(
            "A service representative will review this handoff. "
            "The original issue is not marked resolved."
        ),
    )
    return receipt.model_dump()
