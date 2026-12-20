"""Profile the local Enterprise-Bench extract and write a reproducible report.

Reads ignored processed files. Does not call Snowflake, execute benchmark code,
or correct inconsistent source records.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from enterprise_maple import (
    CANARY_GUID,
    EXPECTED_SHA256,
    KNOWN_TEMPORAL_TICKETS,
    PRIORITY_FILES,
    PROCESSED_DIR,
    RAW_ZIP,
    REFERENCE_COUNTS,
    REPORT_PATH,
)
from prepare_enterprise_bench import verify_archive

TICKET_REF = re.compile(r"\bTKT-\d+\b")


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def parse_ts(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    text = value.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        try:
            parsed = datetime.fromisoformat(value[:10])
        except ValueError:
            return None
    if parsed.tzinfo is not None:
        return parsed.replace(tzinfo=None)
    return parsed


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def scan_ticket_refs(path: Path) -> list[str]:
    return sorted(set(TICKET_REF.findall(path.read_text(encoding="utf-8"))))


def validate() -> dict[str, Any]:
    archive = verify_archive(RAW_ZIP)
    missing = [rel for rel in PRIORITY_FILES if not (PROCESSED_DIR / rel).is_file()]
    kb_md = sorted((PROCESSED_DIR / "maple_kb").glob("*.md"))
    support_ops = PROCESSED_DIR / "drive" / "support-ops"
    support_ops_files = (
        sorted(
            str(path.relative_to(PROCESSED_DIR))
            for path in support_ops.rglob("*")
            if path.is_file()
        )
        if support_ops.is_dir()
        else []
    )

    crm_accounts_path = PROCESSED_DIR / "crm_json_data" / "accounts.json"
    cs_accounts_path = PROCESSED_DIR / "cs_json_data" / "accounts.json"
    crm_users_path = PROCESSED_DIR / "crm_json_data" / "users.json"
    cs_users_path = PROCESSED_DIR / "cs_json_data" / "users.json"

    accounts = load_json(crm_accounts_path)
    tickets = load_json(PROCESSED_DIR / "cs_json_data" / "tickets.json")
    conversations = load_json(PROCESSED_DIR / "cs_json_data" / "conversations.json")
    comments = load_json(PROCESSED_DIR / "cs_json_data" / "comments.json")
    users = load_json(cs_users_path)
    pm_users = load_json(PROCESSED_DIR / "pm_json_data" / "users.json")
    articles = load_json(PROCESSED_DIR / "maple_kb" / "articles.json")
    call_transcripts = load_json(PROCESSED_DIR / "transcripts" / "transcripts.json")
    calendar_transcripts = load_json(PROCESSED_DIR / "calendar_json_data" / "transcripts.json")
    events = load_json(PROCESSED_DIR / "calendar_json_data" / "events.json")
    parts = load_json(PROCESSED_DIR / "pm_json_data" / "maple_parts.json")
    issues = load_json(PROCESSED_DIR / "pm_json_data" / "issues.json")
    opportunities = load_json(PROCESSED_DIR / "crm_json_data" / "opportunities.json")

    account_ids = {row["account_id"] for row in accounts}
    ticket_by_id = {row["ticket_id"]: row for row in tickets}
    conv_by_id = {row["conversation_id"]: row for row in conversations}
    user_by_id = {row["user_id"]: row for row in users}
    pm_user_by_id = {row["user_id"]: row for row in pm_users}
    author_by_id = {**pm_user_by_id, **user_by_id}
    issue_ids = {row["issue_id"] for row in issues}
    part_ids = {row["part_id"] for row in parts}
    event_ids = {row["id"] for row in events}

    ticket_account_ids = {row["account_id"] for row in tickets}
    ticket_conversations = [row for row in conversations if row.get("parent_type") == "ticket"]
    issue_conversations = [row for row in conversations if row.get("parent_type") == "issue"]
    public_comments = [row for row in comments if row.get("visibility") == "public"]
    internal_comments = [row for row in comments if row.get("visibility") == "internal"]
    public_articles = [row for row in articles if row.get("audience") == "public"]
    internal_articles = [row for row in articles if row.get("audience") != "public"]

    observed = {
        "crm_accounts": len(accounts),
        "tickets": len(tickets),
        "distinct_accounts_with_tickets": len(ticket_account_ids),
        "ticket_related_conversations": len(ticket_conversations),
        "support_comments": len(comments),
        "public_comments": len(public_comments),
        "internal_comments": len(internal_comments),
        "knowledge_articles": len(articles),
        "public_knowledge_articles": len(public_articles),
        "account_linked_transcript_records": len(call_transcripts),
        "calendar_transcript_records": len(calendar_transcripts),
    }

    tickets_missing_account = [
        row["ticket_id"] for row in tickets if row.get("account_id") not in account_ids
    ]
    tickets_missing_conversation_id = [
        row["ticket_id"] for row in tickets if not row.get("conversation_id")
    ]
    tickets_unknown_conversation = [
        row["ticket_id"]
        for row in tickets
        if row.get("conversation_id") and row["conversation_id"] not in conv_by_id
    ]
    conversation_parent_mismatch = []
    for row in tickets:
        conv_id = row.get("conversation_id")
        if not conv_id or conv_id not in conv_by_id:
            continue
        conv = conv_by_id[conv_id]
        if conv.get("parent_type") != "ticket" or conv.get("parent_id") != row["ticket_id"]:
            conversation_parent_mismatch.append(
                {
                    "ticket_id": row["ticket_id"],
                    "conversation_id": conv_id,
                    "parent_type": conv.get("parent_type"),
                    "parent_id": conv.get("parent_id"),
                }
            )

    ticket_convs_missing_parent = [
        row["conversation_id"]
        for row in ticket_conversations
        if row.get("parent_id") not in ticket_by_id
    ]
    issue_convs_missing_parent = [
        row["conversation_id"]
        for row in issue_conversations
        if row.get("parent_id") not in issue_ids
    ]
    unknown_parent_types = sorted(
        {
            str(row.get("parent_type"))
            for row in conversations
            if row.get("parent_type") not in {"ticket", "issue"}
        }
    )

    comments_missing_conversation = [
        row["comment_id"] for row in comments if row.get("conversation_id") not in conv_by_id
    ]
    comments_unknown_crm_author = [
        row["comment_id"] for row in comments if row.get("author_id") not in user_by_id
    ]
    comments_unknown_author = [
        row["comment_id"] for row in comments if row.get("author_id") not in author_by_id
    ]
    comments_resolved_only_in_pm_users = [
        row["comment_id"]
        for row in comments
        if row.get("author_id") not in user_by_id and row.get("author_id") in pm_user_by_id
    ]

    ticket_ids_with_conversation_field = {
        row["ticket_id"] for row in tickets if row.get("conversation_id")
    }
    ticket_ids_from_conversations = {row["parent_id"] for row in ticket_conversations}
    conversations_without_ticket_field = sorted(
        ticket_ids_from_conversations - ticket_ids_with_conversation_field
    )
    ticket_fields_without_conversation_row = sorted(
        ticket_ids_with_conversation_field - ticket_ids_from_conversations
    )

    convs_by_ticket: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in ticket_conversations:
        convs_by_ticket[row["parent_id"]].append(row)
    tickets_with_multiple_conversations = {
        ticket_id: [row["conversation_id"] for row in rows]
        for ticket_id, rows in convs_by_ticket.items()
        if len(rows) > 1
    }

    comments_by_conversation: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in comments:
        comments_by_conversation[row["conversation_id"]].append(row)

    reporter_missing_user = 0
    reporter_account_mismatch = 0
    reporter_not_customer = 0
    comment_before_ticket = 0
    conversation_before_ticket = 0
    customer_comment_wrong_account = 0
    tickets_with_public_thread = 0
    tickets_with_any_comment = 0

    for ticket in tickets:
        reporter = user_by_id.get(ticket.get("reporter_id"))
        if reporter is None:
            reporter_missing_user += 1
        else:
            if reporter.get("role") == "customer" and reporter.get("account_id") != ticket.get(
                "account_id"
            ):
                reporter_account_mismatch += 1
            if reporter.get("role") != "customer":
                reporter_not_customer += 1

        ticket_created = parse_ts(ticket.get("created_at"))
        related_convs = list(convs_by_ticket.get(ticket["ticket_id"], []))
        if ticket.get("conversation_id") and ticket["conversation_id"] in conv_by_id:
            conv = conv_by_id[ticket["conversation_id"]]
            if conv not in related_convs:
                related_convs.append(conv)
        ticket_comments: list[dict[str, Any]] = []
        for conv in related_convs:
            started = parse_ts(conv.get("started_at") or conv.get("created_at"))
            if ticket_created and started and started < ticket_created:
                conversation_before_ticket += 1
            ticket_comments.extend(comments_by_conversation.get(conv["conversation_id"], []))
        if ticket_comments:
            tickets_with_any_comment += 1
        if any(comment.get("visibility") == "public" for comment in ticket_comments):
            tickets_with_public_thread += 1
        for comment in ticket_comments:
            created = parse_ts(comment.get("created_at"))
            if ticket_created and created and created < ticket_created:
                comment_before_ticket += 1
            author = author_by_id.get(comment.get("author_id"))
            if (
                author
                and author.get("role") == "customer"
                and author.get("account_id") != ticket.get("account_id")
            ):
                customer_comment_wrong_account += 1

    unknown_ticket_components = 0
    for ticket in tickets:
        for component in ticket.get("components") or []:
            if component not in part_ids:
                unknown_ticket_components += 1

    transcript_findings = []
    unreliable_transcript_ids: set[str] = set()
    for record in call_transcripts:
        content_path = PROCESSED_DIR / "transcripts" / record["content_file"]
        refs = scan_ticket_refs(content_path) if content_path.is_file() else []
        transcript_date = parse_ts(record.get("date") or record.get("created_at"))
        account_id = record.get("account_id")
        ref_findings = []
        for ticket_id in refs:
            ticket = ticket_by_id.get(ticket_id)
            finding: dict[str, Any] = {"ticket_id": ticket_id, "ticket_found": ticket is not None}
            if ticket is None:
                finding["issue"] = "missing_ticket"
                unreliable_transcript_ids.add(record["transcript_id"])
            else:
                finding["ticket_account_id"] = ticket.get("account_id")
                finding["ticket_created_at"] = ticket.get("created_at")
                finding["account_matches_transcript"] = ticket.get("account_id") == account_id
                ticket_created = parse_ts(ticket.get("created_at"))
                if transcript_date and ticket_created and transcript_date < ticket_created:
                    finding["issue"] = "transcript_before_ticket_created"
                    unreliable_transcript_ids.add(record["transcript_id"])
                elif ticket.get("account_id") != account_id:
                    finding["issue"] = "ticket_account_mismatch"
                    unreliable_transcript_ids.add(record["transcript_id"])
            ref_findings.append(finding)
        transcript_findings.append(
            {
                "transcript_id": record["transcript_id"],
                "account_id": account_id,
                "account_found": account_id in account_ids,
                "date": record.get("date"),
                "visibility": record.get("visibility"),
                "content_file": record.get("content_file"),
                "ticket_references": ref_findings,
                "reliable_historical_evidence": record["transcript_id"]
                not in unreliable_transcript_ids,
            }
        )

    calendar_event_missing = [
        row["event_id"] for row in calendar_transcripts if row.get("event_id") not in event_ids
    ]
    calendar_ticket_refs = []
    for row in calendar_transcripts:
        refs = sorted(set(TICKET_REF.findall(row.get("text") or "")))
        if refs:
            calendar_ticket_refs.append(
                {
                    "file_id": row.get("file_id"),
                    "event_id": row.get("event_id"),
                    "kind": row.get("kind"),
                    "ticket_references": refs,
                }
            )

    known_temporal = []
    for ticket_id in KNOWN_TEMPORAL_TICKETS:
        ticket = ticket_by_id.get(ticket_id)
        mentions = []
        for finding in transcript_findings:
            for ref in finding["ticket_references"]:
                if ref["ticket_id"] == ticket_id:
                    mentions.append(
                        {
                            "transcript_id": finding["transcript_id"],
                            "transcript_date": finding["date"],
                            "transcript_account_id": finding["account_id"],
                            "issue": ref.get("issue"),
                        }
                    )
        known_temporal.append(
            {
                "ticket_id": ticket_id,
                "ticket_found": ticket is not None,
                "account_id": None if ticket is None else ticket.get("account_id"),
                "created_at": None if ticket is None else ticket.get("created_at"),
                "status": None if ticket is None else ticket.get("status"),
                "conversation_id": None if ticket is None else ticket.get("conversation_id"),
                "conversation_rows": [
                    row["conversation_id"] for row in convs_by_ticket.get(ticket_id, [])
                ],
                "transcript_mentions": mentions,
                "exclude_unreliable_historical_evidence": True,
            }
        )

    # Accounts with internally consistent support histories. This is a coverage
    # screen, not a demo-customer selection and not an evaluation gold set.
    tickets_by_account: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for ticket in tickets:
        tickets_by_account[ticket["account_id"]].append(ticket)

    consistent_accounts = []
    for account_id, account_tickets in tickets_by_account.items():
        if account_id not in account_ids:
            continue
        if any(ticket["ticket_id"] in KNOWN_TEMPORAL_TICKETS for ticket in account_tickets):
            continue
        usable = []
        consistent = True
        for ticket in account_tickets:
            conv_id = ticket.get("conversation_id")
            conv_rows = convs_by_ticket.get(ticket["ticket_id"], [])
            if not conv_id and not conv_rows:
                continue
            if not conv_id and len(conv_rows) == 1:
                conv_id = conv_rows[0]["conversation_id"]
            if not conv_id or conv_id not in conv_by_id:
                consistent = False
                break
            conv = conv_by_id[conv_id]
            if conv.get("parent_type") != "ticket" or conv.get("parent_id") != ticket["ticket_id"]:
                consistent = False
                break
            ticket_created = parse_ts(ticket.get("created_at"))
            started = parse_ts(conv.get("started_at") or conv.get("created_at"))
            if ticket_created and started and started < ticket_created:
                consistent = False
                break
            thread = comments_by_conversation.get(conv_id, [])
            public_thread = [row for row in thread if row.get("visibility") == "public"]
            if not public_thread:
                continue
            reporter = user_by_id.get(ticket.get("reporter_id"))
            if (
                reporter is None
                or reporter.get("role") != "customer"
                or reporter.get("account_id") != account_id
            ):
                consistent = False
                break
            for comment in thread:
                created = parse_ts(comment.get("created_at"))
                if ticket_created and created and created < ticket_created:
                    consistent = False
                    break
                author = author_by_id.get(comment.get("author_id"))
                if (
                    author
                    and author.get("role") == "customer"
                    and author.get("account_id") != account_id
                ):
                    consistent = False
                    break
            if not consistent:
                break
            usable.append(ticket["ticket_id"])
        if consistent and usable:
            consistent_accounts.append(
                {
                    "account_id": account_id,
                    "ticket_count": len(account_tickets),
                    "tickets_with_public_thread": len(usable),
                    "sample_ticket_ids": usable[:5],
                }
            )

    consistent_accounts.sort(
        key=lambda row: (-row["tickets_with_public_thread"], row["account_id"])
    )

    account_by_id = {row["account_id"]: row for row in accounts}
    ticket_accounts_by_type = Counter(
        account_by_id[account_id]["type"]
        for account_id in ticket_account_ids
        if account_id in account_by_id
    )
    tkt_126 = ticket_by_id.get("TKT-126")
    tkt_119 = ticket_by_id.get("TKT-119")
    tkt_119_cites_tkt_126 = bool(tkt_119 and "TKT-126" in str(tkt_119.get("description") or ""))

    article_files_missing = [
        row["article_id"]
        for row in articles
        if not (PROCESSED_DIR / "maple_kb" / row["content_file"]).is_file()
    ]
    extra_kb_md = sorted(
        path.name for path in kb_md if path.name not in {row["content_file"] for row in articles}
    )

    canary_hits = 0
    canary_checked = 0
    canary_paths = [
        PROCESSED_DIR / "CANARY.md",
        *kb_md,
        PROCESSED_DIR / "transcripts" / "trn-001-quarterly-business-review.txt",
    ]
    if support_ops.is_dir():
        canary_paths.extend(sorted(support_ops.rglob("*.md")))
    for path in canary_paths:
        if path.is_file():
            canary_checked += 1
            if CANARY_GUID in path.read_text(encoding="utf-8"):
                canary_hits += 1

    duplicate_accounts = {
        "crm_sha256": file_sha256(crm_accounts_path),
        "cs_sha256": file_sha256(cs_accounts_path),
        "byte_identical": file_sha256(crm_accounts_path) == file_sha256(cs_accounts_path),
        "crm_users_sha256": file_sha256(crm_users_path),
        "cs_users_sha256": file_sha256(cs_users_path),
        "users_byte_identical": file_sha256(crm_users_path) == file_sha256(cs_users_path),
        "load_recommendation": (
            "Load CRM accounts and users once. Do not load cs_json_data copies as a second population."
        ),
    }

    counts_match = all(observed[key] == expected for key, expected in REFERENCE_COUNTS.items())
    blocking_issues = []
    if missing:
        blocking_issues.append({"missing_priority_files": missing})
    if not counts_match:
        blocking_issues.append({"reference_count_mismatch": {"observed": observed}})
    if not duplicate_accounts["byte_identical"]:
        blocking_issues.append({"accounts_not_identical": True})
    if tickets_missing_account:
        blocking_issues.append({"tickets_missing_account": len(tickets_missing_account)})

    report = {
        "ok": not blocking_issues and counts_match,
        "archive": archive,
        "sha256_ok": archive["sha256"] == EXPECTED_SHA256,
        "processed_dir": str(PROCESSED_DIR),
        "priority_files_present": not missing,
        "missing_priority_files": missing,
        "maple_kb_markdown_files": len(kb_md),
        "drive_support_ops_files": support_ops_files,
        "observed_profile": observed,
        "reference_counts": REFERENCE_COUNTS,
        "counts_match": counts_match,
        "duplicate_source_files": duplicate_accounts,
        "additional_counts": {
            "cs_accounts": len(load_json(cs_accounts_path)),
            "users": len(users),
            "customer_users": sum(1 for row in users if row.get("role") == "customer"),
            "employee_users": sum(1 for row in users if row.get("role") == "employee"),
            "agent_users": sum(1 for row in users if row.get("role") == "agent"),
            "conversations": len(conversations),
            "issue_related_conversations": len(issue_conversations),
            "internal_knowledge_articles": len(internal_articles),
            "calendar_events": len(events),
            "calendar_transcript_kind": sum(
                1 for row in calendar_transcripts if row.get("kind") == "transcript"
            ),
            "calendar_notes_kind": sum(
                1 for row in calendar_transcripts if row.get("kind") == "notes"
            ),
            "product_parts": len(parts),
            "pm_issues": len(issues),
            "crm_opportunities": len(opportunities),
            "pm_users": len(pm_users),
            "crm_customer_accounts": sum(1 for row in accounts if row.get("type") == "customer"),
            "crm_prospect_accounts": sum(1 for row in accounts if row.get("type") == "prospect"),
            "ticket_accounts_typed_customer": ticket_accounts_by_type.get("customer", 0),
            "ticket_accounts_typed_prospect": ticket_accounts_by_type.get("prospect", 0),
            "tickets_with_conversation_id": sum(1 for row in tickets if row.get("conversation_id")),
            "tickets_without_conversation_id": len(tickets_missing_conversation_id),
            "tickets_with_any_comment": tickets_with_any_comment,
            "tickets_with_public_thread": tickets_with_public_thread,
        },
        "relationship_coverage": {
            "tickets_missing_account": len(tickets_missing_account),
            "tickets_unknown_conversation_id": len(tickets_unknown_conversation),
            "ticket_conversation_parent_mismatch": len(conversation_parent_mismatch),
            "ticket_conversations_missing_parent_ticket": len(ticket_convs_missing_parent),
            "issue_conversations_missing_parent_issue": len(issue_convs_missing_parent),
            "unknown_parent_types": unknown_parent_types,
            "comments_missing_conversation": len(comments_missing_conversation),
            "comments_unknown_crm_author": len(comments_unknown_crm_author),
            "comments_resolved_only_in_pm_users": comments_resolved_only_in_pm_users,
            "comments_unknown_author": len(comments_unknown_author),
            "conversations_without_ticket_conversation_id": conversations_without_ticket_field,
            "ticket_conversation_id_without_conversation_row": ticket_fields_without_conversation_row,
            "tickets_with_multiple_conversations": len(tickets_with_multiple_conversations),
            "reporter_missing_user": reporter_missing_user,
            "reporter_not_customer": reporter_not_customer,
            "reporter_account_mismatch": reporter_account_mismatch,
            "customer_comment_wrong_account": customer_comment_wrong_account,
            "conversation_started_before_ticket": conversation_before_ticket,
            "comment_created_before_ticket": comment_before_ticket,
            "unknown_ticket_components": unknown_ticket_components,
            "calendar_transcripts_missing_event": calendar_event_missing,
            "article_content_files_missing": article_files_missing,
            "extra_maple_kb_markdown": extra_kb_md,
        },
        "comment_visibility": {
            "public": len(public_comments),
            "internal": len(internal_comments),
            "other": len(comments) - len(public_comments) - len(internal_comments),
            "internal_comment_ids": [row["comment_id"] for row in internal_comments],
            "internal_conversation_ids": sorted(
                {row["conversation_id"] for row in internal_comments}
            ),
        },
        "knowledge_publication": {
            "published": sum(1 for row in articles if row.get("status") == "published"),
            "public_audience": len(public_articles),
            "internal_articles": [
                {
                    "article_id": row["article_id"],
                    "title": row["title"],
                    "audience": row["audience"],
                    "status": row["status"],
                }
                for row in internal_articles
            ],
            "search_eligible_without_review": 0,
            "search_candidate_rule": (
                "Only published articles with audience=public may be reviewed for shared search. "
                "ART-055 is internal and ineligible."
            ),
        },
        "transcript_findings": transcript_findings,
        "calendar_ticket_references": calendar_ticket_refs,
        "known_temporal_inconsistencies": known_temporal,
        "additional_record_inconsistencies": [
            {
                "ticket_id": "TKT-119",
                "issue": "description_cites_unrelated_or_later_ticket",
                "cited_ticket_id": "TKT-126",
                "cited_ticket_found": tkt_126 is not None,
                "cited_ticket_account_id": None if tkt_126 is None else tkt_126.get("account_id"),
                "cited_ticket_created_at": None if tkt_126 is None else tkt_126.get("created_at"),
                "cited_ticket_subject": None if tkt_126 is None else tkt_126.get("subject"),
                "source_ticket_account_id": None if tkt_119 is None else tkt_119.get("account_id"),
                "source_ticket_created_at": None if tkt_119 is None else tkt_119.get("created_at"),
                "present": tkt_119_cites_tkt_126,
                "action": "Flag only. Do not rewrite the description or invent a replacement ticket link.",
            }
        ],
        "flagged_account_support_coverage": {
            account_id: {
                "ticket_count": len(tickets_by_account.get(account_id, [])),
                "tickets_with_conversation": sum(
                    1
                    for ticket in tickets_by_account.get(account_id, [])
                    if ticket.get("conversation_id") or convs_by_ticket.get(ticket["ticket_id"])
                ),
                "note": note,
            }
            for account_id, note in (
                (
                    "ACC-013",
                    "Owns TKT-119. Transcript TRN-001 is unreliable historical evidence.",
                ),
                (
                    "ACC-007",
                    "Owns TKT-128. Transcript TRN-003 is unreliable historical evidence.",
                ),
            )
        },
        "unreliable_transcript_ids": sorted(unreliable_transcript_ids),
        "consistent_support_history_accounts": {
            "count": len(consistent_accounts),
            "criteria": [
                "account exists in CRM accounts",
                "account is not ACC owner of known temporal tickets TKT-119 or TKT-128",
                "at least one ticket has a matching conversation and at least one public comment",
                "conversation parent_type/parent_id match the ticket",
                "conversation and comment timestamps are not earlier than ticket created_at",
                "reporter is a customer user on the same account",
                "customer comment authors belong to the same account",
            ],
            "top_accounts": consistent_accounts[:15],
        },
        "canary": {
            "guid": CANARY_GUID,
            "files_checked": canary_checked,
            "files_containing_guid": canary_hits,
            "training_use": "prohibited",
        },
        "blocking_issues": blocking_issues,
        "quality_flags": [
            "Do not silently correct TKT-119 or TKT-128 timestamps or transcript references.",
            "Exclude transcripts with temporal or account inconsistencies from historical evidence.",
            "Internal comments, internal KB, transcripts, contracts, and CRM commercial fields stay out of public search.",
            "cs_json_data/accounts.json and users.json duplicate CRM copies.",
            "Most tickets have no conversation_id; conversation rows are the relationship source.",
            "18 issue-conversation comments use PM user IDs absent from CRM/CS users.json.",
            "Tickets exist on both CRM customer and prospect accounts; type is not an authorization shortcut.",
            "TKT-119 cites TKT-126, which belongs to another account and was created later.",
        ],
    }
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    report = validate()
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"report={REPORT_PATH}")
    print(f"ok={report['ok']}")
    print(f"counts_match={report['counts_match']}")
    print(json.dumps(report["observed_profile"], indent=2))
    if not report["ok"]:
        raise SystemExit("Enterprise-Bench validation failed.")


if __name__ == "__main__":
    main()
