from __future__ import annotations

import os

import pytest

from prepare_olist_data import EXPECTED_SHA256, PROCESSED_DIR, RAW_ZIP
from validate_olist import REFERENCE_COUNTS, validate

DATA_MISSING = not RAW_ZIP.is_file() or not PROCESSED_DIR.is_dir()
REQUIRE_OLIST_DATA = os.environ.get("REQUIRE_OLIST_DATA") == "1"

if DATA_MISSING and REQUIRE_OLIST_DATA:
    pytest.fail(
        "Local Olist working copies are required for ingestion preflight",
        pytrace=False,
    )

pytestmark = pytest.mark.skipif(
    DATA_MISSING,
    reason="Local Olist working copies are required for dataset integrity tests",
)


@pytest.fixture(scope="module")
def report() -> dict:
    return validate()


def test_raw_zip_checksum_matches_reference(report: dict):
    assert report["sha256"] == EXPECTED_SHA256
    assert report["sha256_ok"] is True
    assert all(info["matches_zip_member"] for info in report["files"].values())


def test_extracted_schemas_and_reference_counts(report: dict):
    assert all(info["schema_ok"] for info in report["files"].values())
    for key, expected in REFERENCE_COUNTS.items():
        assert report["observed_profile"][key] == expected


def test_required_keys_and_joins(report: dict):
    integrity = report["referential_integrity"]
    assert integrity["orders_missing_customer"] == 0
    assert integrity["items_missing_order"] == 0
    assert integrity["items_missing_product"] == 0
    assert integrity["items_missing_seller"] == 0
    assert integrity["payments_missing_order"] == 0
    assert integrity["reviews_missing_order"] == 0
    assert report["duplicates"]["order_id"] == 0
    assert report["duplicates"]["customer_id"] == 0
    assert report["duplicates"]["order_item_key"] == 0
    assert report["customer_identity"]["distinct_customer_unique_id"] == 96096
    assert report["customer_identity"]["distinct_customer_id"] == 99441


def test_review_ids_are_not_assumed_unique(report: dict):
    duplicates = report["review_id_duplicates"]
    assert duplicates["excess_duplicate_rows"] == 814
    assert duplicates["distinct_repeated_review_ids"] == 789
    assert duplicates["excess_duplicate_rows"] != duplicates["distinct_repeated_review_ids"]


def test_delivery_and_review_aggregations(report: dict):
    delay = report["delivery_delay"]
    assert delay["ontime"] + delay["late"] == delay["usable_paired_dates"]
    assert report["review_aggregation"]["mean_score_ontime"] == 4.29
    assert report["review_aggregation"]["mean_score_late"] == 2.27
    assert (
        report["join_cardinality"]["naive_items_join_payments_rows"]
        > report["observed_profile"]["items"]
    )


def test_demo_candidate_scenarios_are_present(report: dict):
    candidates = report["demo_candidates"]
    assert set(candidates) == {
        "repeat_customer",
        "delayed_delivery",
        "multiple_items",
        "multiple_payments",
        "negative_review",
        "missing_or_incomplete",
    }
    assert candidates["repeat_customer"]
    assert candidates["delayed_delivery"]
    assert candidates["multiple_items"]
    assert candidates["multiple_payments"]
    assert candidates["negative_review"]
    assert candidates["missing_or_incomplete"]
    assert all(item["order_count"] > 1 for item in candidates["repeat_customer"])
    assert all(item["delay_days"] > 0 for item in candidates["delayed_delivery"])
    assert all(item["item_count"] > 1 for item in candidates["multiple_items"])
    assert all(item["payment_count"] > 1 for item in candidates["multiple_payments"])
    assert all(item["review_score"] <= 2 for item in candidates["negative_review"])
