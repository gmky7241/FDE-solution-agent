import csv
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
REVIEWS = (
    ROOT / "data" / "processed" / "olist-brazilian-ecommerce" / "olist_order_reviews_dataset.csv"
)

pytestmark = pytest.mark.skipif(
    not REVIEWS.is_file(),
    reason="Local Olist review CSV is required for whitespace checks",
)


def test_nonblank_review_comments_need_whitespace_trim_beyond_spaces():
    python_nonblank = 0
    ascii_whitespace_nonblank = 0
    space_only_nonblank = 0
    with REVIEWS.open(newline="", encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            message = row["review_comment_message"] or ""
            if message.strip():
                python_nonblank += 1
            if message.strip(" \t\n\r"):
                ascii_whitespace_nonblank += 1
            if message.strip(" "):
                space_only_nonblank += 1
    assert python_nonblank == 40950
    assert ascii_whitespace_nonblank == 40950
    assert space_only_nonblank == 40968
