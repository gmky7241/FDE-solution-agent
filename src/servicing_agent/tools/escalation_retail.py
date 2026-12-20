"""Confirmed retail handoffs. Never registered as an LLM tool."""

import json
import logging
import os
import uuid
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from servicing_agent.models.response import EscalationReceipt
from servicing_agent.models.retail import RetailSession, UnavailableRecord
from servicing_agent.services.snowflake import connect, execute, fetch_one
from servicing_agent.tools.escalation import normalize_reason
from servicing_agent.tools.retail import get_customer_profile, get_order_details
from servicing_agent.tools.support import get_ticket
from servicing_agent.ui.orders import last_recorded_milestone, short_order_ref


def enabled() -> bool:
    return os.getenv("RETAIL_HANDOFF_ENABLED") == "1"


@dataclass(frozen=True)
class Offer:
    customer: str
    replay: datetime
    order: str | None
    ticket: str | None
    reason: str
    evidence: tuple[str, ...]
    token: str

    @property
    def key(self) -> str:
        return json.dumps(
            [self.customer, self.order, self.ticket, self.reason, "OPEN"], separators=(",", ":")
        )


def prepare_offer(session: RetailSession, result: dict[str, Any]) -> Offer | None:
    ctx = result.get("context") or {}
    if (
        not enabled()
        or result["action"] != "escalate"
        or not result.get("reason")
        or ctx.get("scope") != (session.customer_unique_id, session.as_of.isoformat())
    ):
        return None
    refs = tuple(ctx.get("verified_refs", ()))
    return Offer(
        session.customer_unique_id,
        session.as_of,
        ctx.get("order_id"),
        ctx.get("ticket_id"),
        normalize_reason(result["reason"]),
        refs,
        uuid.uuid4().hex,
    )


def _summary(conn: Any, session: RetailSession, offer: Offer) -> str:
    profile = get_customer_profile(conn, session)
    if isinstance(profile, UnavailableRecord) or profile.customer_unique_id != offer.customer:
        raise LookupError("Unavailable customer")
    facts = [f"Review requested: {offer.reason.replace('_', ' ')}."]
    if offer.order:
        order = get_order_details(conn, session, offer.order)
        if (
            isinstance(order, UnavailableRecord)
            or order.customer_unique_id != offer.customer
            or order.order_id != offer.order
        ):
            raise ValueError("Unavailable order")
        facts.append(
            f"Order {short_order_ref(offer.order)}: {last_recorded_milestone(order.model_dump())}."
        )
    if offer.ticket:
        ticket = get_ticket(conn, session, offer.ticket)
        if (
            isinstance(ticket, UnavailableRecord)
            or ticket.customer_unique_id != offer.customer
            or ticket.ticket_id != offer.ticket
            or (offer.order and ticket.order_id != offer.order)
        ):
            raise ValueError("Unavailable ticket")
        facts.append(f"Ticket {offer.ticket}: {ticket.visible_status or 'status unavailable'}.")
    return " ".join(facts)


def _lookup(
    conn: Any, session: RetailSession, *, key: str | None = None, reference: str | None = None
) -> dict[str, Any] | None:
    predicate = "DUPLICATE_KEY = %s AND STATUS = 'OPEN'" if key else "ESCALATION_ID = %s"
    row = fetch_one(
        conn,
        f"""
        SELECT ESCALATION_ID, CREATED_AT, REASON, SUMMARY, STATUS
        FROM SERVICING_POC_DB.RETAIL_HANDOFF.ESCALATIONS
        WHERE CUSTOMER_UNIQUE_ID = %s AND REPLAY_AT = %s::TIMESTAMP_NTZ
          AND DATA_ORIGIN = 'RUNTIME' AND {predicate}
    """,
        (session.customer_unique_id, session.as_of.isoformat(), key or reference),
    )
    if not row:
        return None
    receipt = EscalationReceipt(
        escalation_id=row["escalation_id"],
        timestamp=row["created_at"].isoformat(),
        reason=row["reason"],
        summary=row["summary"],
        next_step="Use this reference to check the simulated handoff. No order or payment was changed.",
    )
    return {**receipt.model_dump(), "status": row["status"]}


def status(conn: Any, session: RetailSession, reference: str) -> dict[str, Any] | None:
    if not enabled() or not reference:
        return None
    return _lookup(conn, session, reference=reference)


def confirm(session: RetailSession, offer: Offer, *, confirmed_token: str) -> dict[str, Any] | None:
    if (
        not enabled()
        or not confirmed_token
        or confirmed_token != offer.token
        or (session.customer_unique_id, session.as_of) != (offer.customer, offer.replay)
    ):
        return None
    # Own the transaction. Never commit unrelated work on Streamlit's shared connection.
    with closing(connect()) as conn:
        summary = _summary(conn, session, offer)
        existing = _lookup(conn, session, key=offer.key)
        if existing:
            return existing
        refs = list(dict.fromkeys(k for k in (offer.order, offer.ticket, *offer.evidence) if k))
        try:
            execute(
                conn,
                """
                INSERT INTO SERVICING_POC_DB.RETAIL_HANDOFF.ESCALATIONS
                (ESCALATION_ID,DUPLICATE_KEY,CUSTOMER_UNIQUE_ID,ORDER_ID,TICKET_ID,REASON,
                 SUMMARY,EVIDENCE_IDS,REPLAY_AT,CREATED_AT,STATUS,DATA_ORIGIN)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s::TIMESTAMP_NTZ,CURRENT_TIMESTAMP(),'OPEN','RUNTIME')
            """,
                (
                    "RH-" + uuid.uuid4().hex.upper(),
                    offer.key,
                    offer.customer,
                    offer.order,
                    offer.ticket,
                    offer.reason,
                    summary,
                    json.dumps(refs),
                    offer.replay.isoformat(),
                ),
            )
            conn.commit()
        except Exception:  # noqa: BLE001 - duplicate race or ambiguous commit; never retry blindly
            logging.getLogger(__name__).warning(
                "Handoff insert uncertain; verifying committed state"
            )
    # A second restricted session cannot see an uncommitted insert.
    with closing(connect()) as verifier:
        execute(verifier, "ALTER SESSION SET READ_LATEST_WRITES = TRUE")
        return _lookup(verifier, session, key=offer.key)
