"""Validate candidate-authored support fixtures and knowledge documents."""

from __future__ import annotations

import argparse
import json

import yaml
from pydantic import ValidationError

from support_knowledge import (
    fixture_validation_error,
    load_expected_outcomes,
    load_knowledge_documents,
    load_support_fixtures,
    pending_business_content,
    validate_customer_b,
    validate_expected_outcomes,
    validate_journey_completeness,
    validate_knowledge_documents,
    validate_support_fixtures,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-b", action="store_true", help="Require the complete B journey")
    args = parser.parse_args()
    failures: list[str] = []
    fixtures = None
    documents = []
    outcomes = []
    try:
        fixtures = load_support_fixtures()
        documents = load_knowledge_documents()
        outcomes = load_expected_outcomes()
        failures = (
            validate_support_fixtures(fixtures)
            + (validate_journey_completeness(fixtures) if fixtures.tickets else [])
            + validate_knowledge_documents(documents)
            + (validate_customer_b(fixtures, documents) if args.require_b else [])
            + validate_expected_outcomes(outcomes)
        )
    except (
        OSError,
        TypeError,
        ValueError,
        ValidationError,
        json.JSONDecodeError,
        yaml.YAMLError,
    ) as exc:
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
        "expected_outcome_count": len(outcomes),
    }
    print(json.dumps(report, indent=2))
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
