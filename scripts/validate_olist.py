"""Validate the local Olist extract and write a reproducible report.

Reads data/processed CSVs. Does not call Snowflake.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import zipfile
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from prepare_olist_data import EXPECTED_FILES, EXPECTED_SHA256, PROCESSED_DIR, RAW_ZIP, sha256_file

ROOT = Path(__file__).resolve().parents[1]
REPORT_PATH = ROOT / "data" / "processed" / "olist_validation_report.json"

SCHEMAS = {
    "olist_customers_dataset.csv": [
        "customer_id",
        "customer_unique_id",
        "customer_zip_code_prefix",
        "customer_city",
        "customer_state",
    ],
    "olist_geolocation_dataset.csv": [
        "geolocation_zip_code_prefix",
        "geolocation_lat",
        "geolocation_lng",
        "geolocation_city",
        "geolocation_state",
    ],
    "olist_order_items_dataset.csv": [
        "order_id",
        "order_item_id",
        "product_id",
        "seller_id",
        "shipping_limit_date",
        "price",
        "freight_value",
    ],
    "olist_order_payments_dataset.csv": [
        "order_id",
        "payment_sequential",
        "payment_type",
        "payment_installments",
        "payment_value",
    ],
    "olist_order_reviews_dataset.csv": [
        "review_id",
        "order_id",
        "review_score",
        "review_comment_title",
        "review_comment_message",
        "review_creation_date",
        "review_answer_timestamp",
    ],
    "olist_orders_dataset.csv": [
        "order_id",
        "customer_id",
        "order_status",
        "order_purchase_timestamp",
        "order_approved_at",
        "order_delivered_carrier_date",
        "order_delivered_customer_date",
        "order_estimated_delivery_date",
    ],
    "olist_products_dataset.csv": [
        "product_id",
        "product_category_name",
        "product_name_lenght",
        "product_description_lenght",
        "product_photos_qty",
        "product_weight_g",
        "product_length_cm",
        "product_height_cm",
        "product_width_cm",
    ],
    "olist_sellers_dataset.csv": [
        "seller_id",
        "seller_zip_code_prefix",
        "seller_city",
        "seller_state",
    ],
    "product_category_name_translation.csv": [
        "product_category_name",
        "product_category_name_english",
    ],
}

REFERENCE_COUNTS = {
    "orders": 99441,
    "distinct_customer_unique_id": 96096,
    "items": 112650,
    "payments": 103886,
    "products": 32951,
    "reviews": 99224,
    "nonblank_review_comments": 40950,
    "delivered": 96478,
    "usable_paired_dates": 96470,
    "ontime": 89936,
    "late": 6534,
    "scored_ontime": 89443,
    "scored_late": 6381,
    "mean_score_ontime": 4.29,
    "mean_score_late": 2.27,
}


def read_csv(
    path: Path, keep_rows: bool = True
) -> tuple[list[str], list[dict[str, str]], int, dict[str, int]]:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        header = list(reader.fieldnames or [])
        rows: list[dict[str, str]] = []
        blanks = {column: 0 for column in header}
        row_count = 0
        for raw in reader:
            row = {key: (raw.get(key) or "") for key in header}
            row_count += 1
            for column in header:
                if not row[column].strip():
                    blanks[column] += 1
            if keep_rows:
                rows.append(row)
    return header, rows, row_count, blanks


def parse_dt(value: str) -> datetime | None:
    text = value.strip()
    if not text:
        return None
    return datetime.strptime(text[:19], "%Y-%m-%d %H:%M:%S")


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate(processed_dir: Path = PROCESSED_DIR, raw_zip: Path = RAW_ZIP) -> dict[str, Any]:
    discrepancies: list[str] = []
    report: dict[str, Any] = {
        "raw_zip": str(raw_zip),
        "processed_dir": str(processed_dir),
        "expected_sha256": EXPECTED_SHA256,
        "discrepancies": discrepancies,
    }

    if not raw_zip.is_file():
        raise FileNotFoundError(f"Missing raw ZIP: {raw_zip}")
    zip_hash = sha256_file(raw_zip)
    report["sha256"] = zip_hash
    report["sha256_ok"] = zip_hash == EXPECTED_SHA256
    if not report["sha256_ok"]:
        discrepancies.append(f"ZIP SHA-256 {zip_hash} does not match {EXPECTED_SHA256}")

    files: dict[str, Any] = {}
    tables: dict[str, list[dict[str, str]]] = {}
    for name in EXPECTED_FILES:
        path = processed_dir / name
        if not path.is_file():
            discrepancies.append(f"Missing extracted file {name}")
            continue
        keep_rows = name != "olist_geolocation_dataset.csv"
        header, rows, row_count, blanks = read_csv(path, keep_rows=keep_rows)
        expected_header = SCHEMAS[name]
        schema_ok = header == expected_header
        if not schema_ok:
            discrepancies.append(f"{name} schema {header} != {expected_header}")
        files[name] = {
            "rows": row_count,
            "columns": header,
            "schema_ok": schema_ok,
            "sha256": file_sha256(path),
            "blank_counts": {column: blanks.get(column, 0) for column in expected_header},
            "kept_in_memory": keep_rows,
        }
        if keep_rows:
            tables[name] = rows
    report["files"] = files

    with zipfile.ZipFile(raw_zip) as archive:
        for name in EXPECTED_FILES:
            if name not in files:
                continue
            member_hash = hashlib.sha256(archive.read(name)).hexdigest()
            files[name]["zip_member_sha256"] = member_hash
            files[name]["matches_zip_member"] = member_hash == files[name]["sha256"]
            if not files[name]["matches_zip_member"]:
                discrepancies.append(f"{name} extracted hash does not match the ZIP member")

    customers = tables.get("olist_customers_dataset.csv", [])
    orders = tables.get("olist_orders_dataset.csv", [])
    items = tables.get("olist_order_items_dataset.csv", [])
    payments = tables.get("olist_order_payments_dataset.csv", [])
    products = tables.get("olist_products_dataset.csv", [])
    reviews = tables.get("olist_order_reviews_dataset.csv", [])
    sellers = tables.get("olist_sellers_dataset.csv", [])

    customer_ids = [row["customer_id"] for row in customers]
    unique_ids = [row["customer_unique_id"] for row in customers]
    order_ids = [row["order_id"] for row in orders]
    product_ids = [row["product_id"] for row in products]
    seller_ids = [row["seller_id"] for row in sellers]
    review_ids = [row["review_id"] for row in reviews]
    review_id_counts = Counter(review_ids)
    item_keys = [(row["order_id"], row["order_item_id"]) for row in items]
    payment_keys = [(row["order_id"], row["payment_sequential"]) for row in payments]
    excess_duplicate_review_rows = len(review_ids) - len(review_id_counts)
    distinct_repeated_review_ids = sum(1 for count in review_id_counts.values() if count > 1)

    duplicates = {
        "customer_id": len(customer_ids) - len(set(customer_ids)),
        "order_id": len(order_ids) - len(set(order_ids)),
        "product_id": len(product_ids) - len(set(product_ids)),
        "seller_id": len(seller_ids) - len(set(seller_ids)),
        "review_id_excess_rows": excess_duplicate_review_rows,
        "order_item_key": len(item_keys) - len(set(item_keys)),
        "order_payment_key": len(payment_keys) - len(set(payment_keys)),
    }
    report["duplicates"] = duplicates
    report["review_id_duplicates"] = {
        "excess_duplicate_rows": excess_duplicate_review_rows,
        "distinct_repeated_review_ids": distinct_repeated_review_ids,
        "max_rows_per_review_id": max(review_id_counts.values(), default=0),
        "note": (
            "excess_duplicate_rows is len(review_ids) - distinct review_id count. "
            "distinct_repeated_review_ids counts identifiers that appear more than once."
        ),
    }
    if excess_duplicate_review_rows:
        discrepancies.append(
            "review_id is not unique: "
            f"{excess_duplicate_review_rows} excess duplicate rows across "
            f"{distinct_repeated_review_ids} repeated review_id values"
        )
    for key, count in duplicates.items():
        if key != "review_id_excess_rows" and count:
            discrepancies.append(f"Unexpected duplicate {key}: {count}")

    customer_by_id = {row["customer_id"]: row["customer_unique_id"] for row in customers}
    order_id_set = set(order_ids)
    product_id_set = set(product_ids)
    seller_id_set = set(seller_ids)
    customer_id_set = set(customer_ids)
    ordered_customer_ids = {row["customer_id"] for row in orders}
    item_order_ids = {row["order_id"] for row in items}
    payment_order_ids = {row["order_id"] for row in payments}
    review_order_ids = {row["order_id"] for row in reviews}

    integrity = {
        "orders_missing_customer": sum(
            1 for row in orders if row["customer_id"] not in customer_id_set
        ),
        "customers_without_order": sum(
            1 for row in customers if row["customer_id"] not in ordered_customer_ids
        ),
        "items_missing_order": sum(1 for row in items if row["order_id"] not in order_id_set),
        "items_missing_product": sum(1 for row in items if row["product_id"] not in product_id_set),
        "items_missing_seller": sum(1 for row in items if row["seller_id"] not in seller_id_set),
        "payments_missing_order": sum(1 for row in payments if row["order_id"] not in order_id_set),
        "reviews_missing_order": sum(1 for row in reviews if row["order_id"] not in order_id_set),
        "orders_without_items": sum(1 for row in orders if row["order_id"] not in item_order_ids),
        "orders_without_payments": sum(
            1 for row in orders if row["order_id"] not in payment_order_ids
        ),
        "orders_without_reviews": sum(
            1 for row in orders if row["order_id"] not in review_order_ids
        ),
    }
    report["referential_integrity"] = integrity
    for key in (
        "orders_missing_customer",
        "items_missing_order",
        "items_missing_product",
        "items_missing_seller",
        "payments_missing_order",
        "reviews_missing_order",
    ):
        if integrity[key]:
            discrepancies.append(f"{key}={integrity[key]}")

    orders_per_unique = Counter(unique_ids)
    customer_ids_per_unique = defaultdict(set)
    for row in customers:
        customer_ids_per_unique[row["customer_unique_id"]].add(row["customer_id"])
    report["customer_identity"] = {
        "customer_rows": len(customers),
        "distinct_customer_id": len(set(customer_ids)),
        "distinct_customer_unique_id": len(set(unique_ids)),
        "repeat_customers": sum(1 for count in orders_per_unique.values() if count > 1),
        "max_customer_ids_per_unique_id": max(
            (len(value) for value in customer_ids_per_unique.values()), default=0
        ),
        "note": "customer_id is order-scoped; customer_unique_id is the session customer key",
    }

    items_per_order = Counter(row["order_id"] for row in items)
    payments_per_order = Counter(row["order_id"] for row in payments)
    reviews_per_order = Counter(row["order_id"] for row in reviews)
    naive_item_payment_rows = sum(
        items_per_order[order_id] * payments_per_order[order_id] for order_id in order_id_set
    )
    report["join_cardinality"] = {
        "max_items_per_order": max(items_per_order.values(), default=0),
        "max_payments_per_order": max(payments_per_order.values(), default=0),
        "max_reviews_per_order": max(reviews_per_order.values(), default=0),
        "orders_with_multiple_items": sum(1 for count in items_per_order.values() if count > 1),
        "orders_with_multiple_payments": sum(
            1 for count in payments_per_order.values() if count > 1
        ),
        "orders_with_multiple_reviews": sum(1 for count in reviews_per_order.values() if count > 1),
        "naive_items_join_payments_rows": naive_item_payment_rows,
        "note": "Aggregate payments and reviews separately before joining to items",
    }

    status_counts = Counter(row["order_status"] for row in orders)
    delivered = [row for row in orders if row["order_status"] == "delivered"]
    usable = ontime = late = 0
    delay_days: list[int] = []
    delivered_missing_customer_date = 0
    delivered_missing_estimate = 0
    timestamp_inversions = 0
    replay_complete = 0
    for row in delivered:
        delivered_at = parse_dt(row["order_delivered_customer_date"])
        estimated_at = parse_dt(row["order_estimated_delivery_date"])
        purchased_at = parse_dt(row["order_purchase_timestamp"])
        approved_at = parse_dt(row["order_approved_at"])
        carrier_at = parse_dt(row["order_delivered_carrier_date"])
        if delivered_at is None:
            delivered_missing_customer_date += 1
        if estimated_at is None:
            delivered_missing_estimate += 1
        if delivered_at and estimated_at:
            usable += 1
            delta = (delivered_at.date() - estimated_at.date()).days
            delay_days.append(delta)
            if delivered_at.date() <= estimated_at.date():
                ontime += 1
            else:
                late += 1
        stamps = [purchased_at, approved_at, carrier_at, delivered_at]
        known = [stamp for stamp in stamps if stamp is not None]
        if known != sorted(known):
            timestamp_inversions += 1
        if all(stamps) and estimated_at:
            replay_complete += 1

    scores_by_order: dict[str, list[float]] = defaultdict(list)
    negative_reviews = 0
    for row in reviews:
        try:
            score = float(row["review_score"])
        except ValueError:
            continue
        scores_by_order[row["order_id"]].append(score)
        if score <= 2:
            negative_reviews += 1

    scored_ontime = scored_late = 0
    sum_ontime = sum_late = 0.0
    for row in delivered:
        delivered_at = parse_dt(row["order_delivered_customer_date"])
        estimated_at = parse_dt(row["order_estimated_delivery_date"])
        if not (delivered_at and estimated_at and row["order_id"] in scores_by_order):
            continue
        average = sum(scores_by_order[row["order_id"]]) / len(scores_by_order[row["order_id"]])
        if delivered_at.date() <= estimated_at.date():
            scored_ontime += 1
            sum_ontime += average
        else:
            scored_late += 1
            sum_late += average

    observed = {
        "orders": len(orders),
        "distinct_customer_unique_id": len(set(unique_ids)),
        "items": len(items),
        "payments": len(payments),
        "products": len(products),
        "reviews": len(reviews),
        "nonblank_review_comments": sum(
            1 for row in reviews if row["review_comment_message"].strip()
        ),
        "delivered": len(delivered),
        "usable_paired_dates": usable,
        "ontime": ontime,
        "late": late,
        "scored_ontime": scored_ontime,
        "scored_late": scored_late,
        "mean_score_ontime": round(sum_ontime / scored_ontime, 2) if scored_ontime else None,
        "mean_score_late": round(sum_late / scored_late, 2) if scored_late else None,
    }
    report["observed_profile"] = observed
    report["reference_profile"] = REFERENCE_COUNTS
    for key, expected in REFERENCE_COUNTS.items():
        if observed.get(key) != expected:
            discrepancies.append(f"{key}: observed {observed.get(key)} != reference {expected}")

    report["delivery_delay"] = {
        "usable_paired_dates": usable,
        "ontime": ontime,
        "late": late,
        "max_delay_days": max(delay_days, default=None),
        "min_delay_days": min(delay_days, default=None),
        "delivered_missing_customer_date": delivered_missing_customer_date,
        "delivered_missing_estimate": delivered_missing_estimate,
    }
    report["review_aggregation"] = {
        "review_rows": len(reviews),
        "orders_with_reviews": len(scores_by_order),
        "negative_review_rows_score_le_2": negative_reviews,
        "excess_duplicate_review_rows": excess_duplicate_review_rows,
        "distinct_repeated_review_ids": distinct_repeated_review_ids,
        "mean_score_ontime": observed["mean_score_ontime"],
        "mean_score_late": observed["mean_score_late"],
    }
    incomplete_products = files.get("olist_products_dataset.csv", {}).get("blank_counts", {})
    report["replay_suitability"] = {
        "delivered_with_all_milestone_timestamps": replay_complete,
        "delivered_timestamp_inversions": timestamp_inversions,
        "orders_missing_approval": files.get("olist_orders_dataset.csv", {})
        .get("blank_counts", {})
        .get("order_approved_at", 0),
        "status_counts": dict(status_counts),
        "products_missing_category": incomplete_products.get("product_category_name", 0),
        "notes": [
            "Use milestone timestamps, not final order_status alone, for historical replay.",
            "A delivered status can leak the future if the as-of time is before delivery.",
            "Missing timestamps should return unknown rather than inferred progress.",
        ],
    }
    report["status_counts"] = dict(status_counts)
    report["demo_candidates"] = find_demo_candidates(
        customers,
        orders,
        items,
        payments,
        products,
        reviews,
        customer_by_id,
        items_per_order,
        payments_per_order,
        orders_per_unique,
    )
    # Known review_id duplicates are reported. Missing child rows are counted, not treated as load blockers.
    blocking = [
        item
        for item in discrepancies
        if not item.startswith("review_id is not unique") and "observed" not in item
    ]
    report["blocking_discrepancies"] = blocking
    report["ok"] = (
        report["sha256_ok"]
        and not blocking
        and all(observed.get(key) == expected for key, expected in REFERENCE_COUNTS.items())
    )
    return report


def find_demo_candidates(
    customers: list[dict[str, str]],
    orders: list[dict[str, str]],
    items: list[dict[str, str]],
    payments: list[dict[str, str]],
    products: list[dict[str, str]],
    reviews: list[dict[str, str]],
    customer_by_id: dict[str, str],
    items_per_order: Counter[str],
    payments_per_order: Counter[str],
    orders_per_unique: Counter[str],
) -> dict[str, list[dict[str, Any]]]:
    orders_by_id = {row["order_id"]: row for row in orders}
    reviews_by_order: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in reviews:
        reviews_by_order[row["order_id"]].append(row)
    products_by_id = {row["product_id"]: row for row in products}
    items_by_order: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in items:
        items_by_order[row["order_id"]].append(row)
    payments_by_order: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in payments:
        payments_by_order[row["order_id"]].append(row)

    unique_orders: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in orders:
        unique_id = customer_by_id.get(row["customer_id"])
        if unique_id:
            unique_orders[unique_id].append(row)

    def owner(order: dict[str, str]) -> str:
        return customer_by_id[order["customer_id"]]

    def review_scores(order_id: str) -> list[int]:
        scores: list[int] = []
        for review in reviews_by_order.get(order_id, []):
            try:
                scores.append(int(float(review["review_score"])))
            except ValueError:
                continue
        return scores

    def repeat_record(unique_id: str, count: int) -> dict[str, Any]:
        customer_orders = sorted(
            unique_orders[unique_id], key=lambda row: row["order_purchase_timestamp"]
        )
        return {
            "customer_unique_id": unique_id,
            "order_count": count,
            "customer_ids": [row["customer_id"] for row in customer_orders],
            "order_ids": [row["order_id"] for row in customer_orders],
            "statuses": [row["order_status"] for row in customer_orders],
            "purchase_timestamps": [row["order_purchase_timestamp"] for row in customer_orders],
        }

    repeat_customers = []
    seen_repeat: set[str] = set()
    for unique_id, count in orders_per_unique.most_common():
        if count < 2:
            break
        repeat_customers.append(repeat_record(unique_id, count))
        seen_repeat.add(unique_id)
        if len(repeat_customers) == 2:
            break
    for unique_id, count in sorted(orders_per_unique.items(), key=lambda item: item[0]):
        if unique_id in seen_repeat or not (3 <= count <= 5):
            continue
        statuses = {row["order_status"] for row in unique_orders[unique_id]}
        if statuses == {"delivered"}:
            repeat_customers.append(repeat_record(unique_id, count))
            break

    delayed = []
    for row in orders:
        if row["order_status"] != "delivered":
            continue
        delivered_at = parse_dt(row["order_delivered_customer_date"])
        estimated_at = parse_dt(row["order_estimated_delivery_date"])
        if not (delivered_at and estimated_at and delivered_at.date() > estimated_at.date()):
            continue
        delayed.append(
            {
                "customer_unique_id": owner(row),
                "order_id": row["order_id"],
                "estimated_delivery_date": row["order_estimated_delivery_date"],
                "delivered_customer_date": row["order_delivered_customer_date"],
                "delay_days": (delivered_at.date() - estimated_at.date()).days,
                "purchase_timestamp": row["order_purchase_timestamp"],
                "review_scores": review_scores(row["order_id"]),
            }
        )
    delayed.sort(key=lambda item: item["delay_days"], reverse=True)
    delayed_candidates = delayed[:1]
    moderate_delay = next(
        (item for item in delayed if 7 <= item["delay_days"] <= 21 and item["review_scores"]),
        None,
    )
    if moderate_delay:
        delayed_candidates.append(moderate_delay)
    severe_negative = next(
        (item for item in delayed if item["delay_days"] >= 14 and 1 in item["review_scores"]),
        None,
    )
    if severe_negative and severe_negative not in delayed_candidates:
        delayed_candidates.append(severe_negative)

    def item_record(order_id: str, count: int) -> dict[str, Any]:
        order = orders_by_id[order_id]
        product_ids = [item["product_id"] for item in items_by_order[order_id]]
        return {
            "customer_unique_id": owner(order),
            "order_id": order_id,
            "item_count": count,
            "distinct_product_count": len(set(product_ids)),
            "product_ids": product_ids,
            "status": order["order_status"],
        }

    multi_item = []
    for order_id, count in items_per_order.most_common():
        if count < 2:
            break
        multi_item.append(item_record(order_id, count))
        break
    for order_id, count in sorted(items_per_order.items()):
        if not (3 <= count <= 5):
            continue
        record = item_record(order_id, count)
        if record["distinct_product_count"] >= 2 and record["status"] == "delivered":
            multi_item.append(record)
            break

    def payment_record(order_id: str, count: int) -> dict[str, Any]:
        order = orders_by_id[order_id]
        order_payments = payments_by_order[order_id]
        types = [row["payment_type"] for row in order_payments]
        return {
            "customer_unique_id": owner(order),
            "order_id": order_id,
            "payment_count": count,
            "payment_types": types,
            "distinct_payment_types": sorted(set(types)),
            "payment_values": [row["payment_value"] for row in order_payments],
            "payment_installments": [row["payment_installments"] for row in order_payments],
        }

    multi_payment = []
    for order_id, count in payments_per_order.most_common():
        if count < 2:
            break
        multi_payment.append(payment_record(order_id, count))
        break
    for order_id, count in sorted(payments_per_order.items()):
        if not (2 <= count <= 4):
            continue
        record = payment_record(order_id, count)
        if len(record["distinct_payment_types"]) >= 2:
            multi_payment.append(record)
            break

    negative = []
    scored_reviews = []
    for row in reviews:
        try:
            score = int(float(row["review_score"]))
        except ValueError:
            continue
        if score > 2:
            continue
        order = orders_by_id.get(row["order_id"])
        if not order:
            continue
        scored_reviews.append((score, not bool(row["review_comment_message"].strip()), row, order))
    scored_reviews.sort(key=lambda item: (item[3]["order_status"] != "delivered", item[0], item[1]))
    for score, _, row, order in scored_reviews[:3]:
        negative.append(
            {
                "customer_unique_id": owner(order),
                "order_id": row["order_id"],
                "review_id": row["review_id"],
                "review_score": score,
                "has_comment": bool(row["review_comment_message"].strip()),
                "order_status": order["order_status"],
            }
        )

    incomplete = []
    for row in orders:
        missing = [
            field
            for field in (
                "order_approved_at",
                "order_delivered_carrier_date",
                "order_delivered_customer_date",
            )
            if not row[field].strip()
        ]
        if row["order_status"] == "delivered" and "order_delivered_customer_date" in missing:
            incomplete.append(
                {
                    "customer_unique_id": owner(row),
                    "order_id": row["order_id"],
                    "order_status": row["order_status"],
                    "missing_fields": missing,
                    "reason": "delivered status without customer delivery timestamp",
                }
            )
            break

    for row in orders:
        if not row["order_approved_at"].strip():
            incomplete.append(
                {
                    "customer_unique_id": owner(row),
                    "order_id": row["order_id"],
                    "order_status": row["order_status"],
                    "missing_fields": ["order_approved_at"],
                    "reason": "order approval timestamp is blank",
                }
            )
            break

    missing_category_products = [
        row["product_id"] for row in products if not row["product_category_name"].strip()
    ]
    if missing_category_products:
        product_id = missing_category_products[0]
        linked_item = next((item for item in items if item["product_id"] == product_id), None)
        if linked_item:
            order = orders_by_id[linked_item["order_id"]]
            incomplete.append(
                {
                    "customer_unique_id": owner(order),
                    "order_id": order["order_id"],
                    "product_id": product_id,
                    "reason": "product category is blank",
                    "product_has_weight": bool(
                        products_by_id[product_id]["product_weight_g"].strip()
                    ),
                }
            )

    return {
        "repeat_customer": repeat_customers,
        "delayed_delivery": delayed_candidates,
        "multiple_items": multi_item,
        "multiple_payments": multi_payment,
        "negative_review": negative,
        "missing_or_incomplete": incomplete[:5],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--processed-dir", type=Path, default=PROCESSED_DIR)
    parser.add_argument("--raw-zip", type=Path, default=RAW_ZIP)
    parser.add_argument("--report", type=Path, default=REPORT_PATH)
    args = parser.parse_args()
    report = validate(args.processed_dir, args.raw_zip)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"report={args.report}")
    print(f"sha256_ok={report['sha256_ok']}")
    print(f"ok={report['ok']}")
    print(f"discrepancies={len(report['discrepancies'])}")
    for item in report["discrepancies"]:
        print(f"discrepancy: {item}")
    if not report["ok"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
