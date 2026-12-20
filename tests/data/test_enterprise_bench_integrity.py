from __future__ import annotations

import os

import pytest

from enterprise_maple import EXPECTED_SHA256, PROCESSED_DIR, RAW_ZIP, REFERENCE_COUNTS
from validate_enterprise_bench import validate

DATA_MISSING = not RAW_ZIP.is_file() or not PROCESSED_DIR.is_dir()
REQUIRE_ENTERPRISE_DATA = os.environ.get("REQUIRE_ENTERPRISE_DATA") == "1"

if DATA_MISSING and REQUIRE_ENTERPRISE_DATA:
    pytest.fail(
        "Local Enterprise-Bench working copies are required for ingestion preflight",
        pytrace=False,
    )

pytestmark = pytest.mark.skipif(
    DATA_MISSING,
    reason="Local Enterprise-Bench working copies are required for dataset integrity tests",
)


@pytest.fixture(scope="module")
def report() -> dict:
    return validate()


def test_archive_checksum_matches_pinned_reference(report: dict):
    assert report["sha256_ok"] is True
    assert report["archive"]["sha256"] == EXPECTED_SHA256


def test_reference_counts_match(report: dict):
    for key, expected in REFERENCE_COUNTS.items():
        assert report["observed_profile"][key] == expected


def test_support_accounts_are_crm_duplicates(report: dict):
    assert report["duplicate_source_files"]["byte_identical"] is True
    assert report["duplicate_source_files"]["users_byte_identical"] is True


def test_known_temporal_inconsistencies_are_flagged_not_corrected(report: dict):
    flagged = {row["ticket_id"]: row for row in report["known_temporal_inconsistencies"]}
    assert flagged["TKT-119"]["created_at"] == "2026-03-03T07:30:00Z"
    assert flagged["TKT-128"]["created_at"] == "2026-04-15T09:00:00Z"
    assert report["unreliable_transcript_ids"] == ["TRN-001", "TRN-003"]


def test_internal_knowledge_is_not_search_ready(report: dict):
    assert report["knowledge_publication"]["internal_articles"][0]["article_id"] == "ART-055"
    assert report["knowledge_publication"]["search_eligible_without_review"] == 0
