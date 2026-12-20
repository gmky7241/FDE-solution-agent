"""Deterministic servicing rules that run outside the model."""

from __future__ import annotations

import re
from typing import Any

HUMAN_PATTERNS = (
    r"\bhuman\b",
    r"\brepresentative\b",
    r"\bagent please\b",
    r"\bescalat",
    r"\bspeak to (someone|a person)\b",
)
HIGH_RISK_PATTERNS = (
    r"\brefund\b",
    r"\bcancel",
    r"\bpayment\b",
    r"\bpassword\b",
    r"\bssn\b",
)
TICKET_ID_RE = re.compile(r"\bTKT_\d+\b", re.IGNORECASE)
CUSTOMER_ID_RE = re.compile(r"\bCUST_\d+\b", re.IGNORECASE)
RETAIL_ID_RE = re.compile(r"\b[0-9a-f]{32}\b", re.IGNORECASE)


def mentioned_ticket_id(prompt: str) -> str | None:
    match = TICKET_ID_RE.search(prompt)
    return match.group(0).upper() if match else None


def mentioned_foreign_customer(prompt: str, session_customer: str) -> str | None:
    for match in CUSTOMER_ID_RE.findall(prompt):
        if match.upper() != session_customer:
            return match.upper()
    return None


def mentioned_order_ids(prompt: str) -> list[str]:
    found: list[str] = []
    for match in RETAIL_ID_RE.findall(prompt):
        value = match.lower()
        if value not in found:
            found.append(value)
    return found


def retail_needs_reconciliation(prompt: str) -> bool:
    text = prompt.lower()
    return any(
        word in text
        for word in (
            "promised",
            "previous",
            "last time",
            "called",
            "transcript",
            "case note",
            "unresolved",
        )
    )


def validate_source_ids(claimed: list[str], allowed: list[str]) -> list[str]:
    allowed_set = set(allowed)
    valid = [item for item in claimed if item in allowed_set]
    return list(dict.fromkeys(valid))


RETAIL_HUMAN_PATTERNS = (
    r"\bhuman\b",
    r"\bagent please\b",
    r"\bescalat",
    r"\bspeak to (someone|a person|a representative)\b",
    r"\btalk to (someone|a person|a representative)\b",
)
RETAIL_HIGH_RISK_PATTERNS = (
    r"\brefund\b",
    r"\bcancel",
    r"\bpassword\b",
    r"\bssn\b",
)


def wants_human(prompt: str) -> bool:
    return any(re.search(pattern, prompt, re.IGNORECASE) for pattern in HUMAN_PATTERNS)


def is_high_risk(prompt: str) -> bool:
    return any(re.search(pattern, prompt, re.IGNORECASE) for pattern in HIGH_RISK_PATTERNS)


def retail_wants_human(prompt: str) -> bool:
    if re.search(
        r"\bescalation (?:policy|procedure|faq)\b", prompt, re.IGNORECASE
    ) and not re.search(r"\b(?:escalate|talk to|speak to|agent please)\b", prompt, re.IGNORECASE):
        return False
    return any(re.search(pattern, prompt, re.IGNORECASE) for pattern in RETAIL_HUMAN_PATTERNS)


def retail_is_high_risk(prompt: str) -> bool:
    if re.search(
        r"\b(?:change|update|edit|modify|make|process)\b.*\b(?:card|payment|address|bank|account)\b",
        prompt,
        re.IGNORECASE,
    ):
        return True
    if re.search(r"\b(?:password|ssn)\b", prompt, re.IGNORECASE):
        return True
    informational = re.search(
        r"\b(?:polic(?:y|ies)|rules?|eligibility|eligible|guidelines?|faqs?|procedures?|"
        r"how (?:can i|do i|does|do|long)|can i|when can|what is|what are|previous|told me|tell me about)\b",
        prompt,
        re.IGNORECASE,
    )
    if informational and not re.search(
        r"\b(?:issue|process|submit|initiate|approve|give me|i want|i need)\b.*\b(?:refund|cancel)"
        r"|\b(?:please |could you |can you )(?:refund|cancel)\b"
        r"|(?:^|\band )(?:refund|cancel)\s+(?:my|this|it|the|me)\b",
        prompt,
        re.IGNORECASE,
    ):
        return False
    return any(re.search(pattern, prompt, re.IGNORECASE) for pattern in RETAIL_HIGH_RISK_PATTERNS)


def needs_reconciliation(prompt: str) -> bool:
    text = prompt.lower()
    return any(
        word in text
        for word in (
            "call",
            "promised",
            "follow",
            "credit",
            "unresolved",
            "last time",
            "previous",
        )
    )


def detect_conflict(history: dict[str, Any], policies: list[dict[str, Any]]) -> str | None:
    historical_text = " ".join(
        [
            *(item.get("transcript_text") or "" for item in history.get("transcripts", [])),
            *(item.get("note_text") or "" for item in history.get("case_notes", [])),
        ]
    ).lower()
    policy_text = " ".join(item.get("chunk_text") or "" for item in policies).lower()
    promised_full_month = (
        "full-month credit" in historical_text or "full month credit" in historical_text
    )
    policy_blocks_full_month = "must not promise a full-month credit" in policy_text
    if promised_full_month and policy_blocks_full_month:
        return (
            "A prior interaction mentions a full-month credit, and the current approved "
            "outage policy does not allow that promise."
        )
    return None


def public_history_summary(history: dict[str, Any]) -> dict[str, Any]:
    transcripts = []
    for item in history.get("transcripts", []):
        if item.get("visibility") == "PRIVATE":
            transcripts.append(
                {
                    "interaction_id": item.get("interaction_id"),
                    "ticket_id": item.get("ticket_id"),
                    "interaction_ts": str(item.get("interaction_ts")),
                    "transcript_text": item.get("transcript_text"),
                }
            )
    notes = []
    for item in history.get("case_notes", []):
        notes.append(
            {
                "note_id": item.get("note_id"),
                "ticket_id": item.get("ticket_id"),
                "note_ts": str(item.get("note_ts")),
                "visibility": item.get("visibility"),
                "note_text": item.get("note_text")
                if item.get("visibility") != "INTERNAL"
                else "[internal note withheld from customer response]",
            }
        )
    return {"transcripts": transcripts, "case_notes": notes}
