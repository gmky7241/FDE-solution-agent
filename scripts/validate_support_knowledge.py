"""Validate candidate-authored support fixtures and knowledge documents."""

from __future__ import annotations

import json

from pydantic import ValidationError

from support_knowledge import (
    fixture_validation_error,
    load_knowledge_documents,
    load_support_fixtures,
    pending_business_content,
    validate_knowledge_documents,
    validate_support_fixtures,
)


def main() -> None:
    failures: list[str] = []
    fixtures = None
    documents = []
    try:
        fixtures = load_support_fixtures()
        documents = load_knowledge_documents()
        failures = validate_support_fixtures(fixtures) + validate_knowledge_documents(documents)
    except (OSError, ValueError, ValidationError, json.JSONDecodeError) as exc:
        failures.append(
            fixture_validation_error(exc) if isinstance(exc, ValidationError) else str(exc)
        )
    pending = (
        pending_business_content()
        if not failures
        else {
            "support_fixtures_pending": True,
            "knowledge_documents_pending": True,
            "evaluation_expectations_pending": True,
        }
    )
    report = {
        "ok": not failures,
        "failures": failures,
        "pending": pending,
        "ticket_count": 0 if fixtures is None else len(fixtures.tickets),
        "knowledge_document_count": len(documents),
    }
    print(json.dumps(report, indent=2))
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
