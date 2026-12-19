"""Copy the verified Olist ZIP into data/raw and extract CSVs into data/processed.

The original Downloads archive is preserved. This script does not download data.
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import zipfile
from pathlib import Path

EXPECTED_SHA256 = "967e41e04fc306fe604e2a693f488995a8b41e5047418f8a5c8e4abd6deca784"
EXPECTED_FILES = (
    "olist_customers_dataset.csv",
    "olist_geolocation_dataset.csv",
    "olist_order_items_dataset.csv",
    "olist_order_payments_dataset.csv",
    "olist_order_reviews_dataset.csv",
    "olist_orders_dataset.csv",
    "olist_products_dataset.csv",
    "olist_sellers_dataset.csv",
    "product_category_name_translation.csv",
)

ROOT = Path(__file__).resolve().parents[1]
RAW_ZIP = ROOT / "data" / "raw" / "olist-brazilian-ecommerce.zip"
PROCESSED_DIR = ROOT / "data" / "processed" / "olist-brazilian-ecommerce"
DOWNLOADS_ZIP = Path.home() / "Downloads" / "olist-brazilian-ecommerce.zip"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def resolve_source_zip(explicit: Path | None) -> Path:
    candidates = [path for path in (explicit, RAW_ZIP, DOWNLOADS_ZIP) if path is not None]
    for path in candidates:
        if path.is_file():
            return path
    raise FileNotFoundError(
        "Verified Olist ZIP not found in data/raw or Downloads. Do not download a replacement."
    )


def prepare(source_zip: Path | None = None) -> dict[str, str]:
    source = resolve_source_zip(source_zip)
    source_hash = sha256_file(source)
    if source_hash != EXPECTED_SHA256:
        raise ValueError(
            f"ZIP checksum mismatch for {source}: {source_hash}. "
            "Compare extracted hashes before replacing the reference archive."
        )

    RAW_ZIP.parent.mkdir(parents=True, exist_ok=True)
    if source.resolve() != RAW_ZIP.resolve():
        shutil.copy2(source, RAW_ZIP)
    copied_hash = sha256_file(RAW_ZIP)
    if copied_hash != EXPECTED_SHA256:
        raise ValueError(f"Copied ZIP checksum mismatch: {copied_hash}")

    if PROCESSED_DIR.exists():
        shutil.rmtree(PROCESSED_DIR)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(RAW_ZIP) as archive:
        names = set(archive.namelist())
        missing = [name for name in EXPECTED_FILES if name not in names]
        if missing:
            raise ValueError(f"ZIP is missing expected files: {missing}")
        archive.extractall(PROCESSED_DIR)

    extracted = sorted(path.name for path in PROCESSED_DIR.glob("*.csv"))
    if extracted != sorted(EXPECTED_FILES):
        raise ValueError(f"Extracted files do not match the expected CSV set: {extracted}")

    return {
        "source_zip": str(source),
        "raw_zip": str(RAW_ZIP),
        "processed_dir": str(PROCESSED_DIR),
        "sha256": copied_hash,
        "downloads_preserved": str(DOWNLOADS_ZIP) if DOWNLOADS_ZIP.is_file() else "",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-zip", type=Path, default=None)
    args = parser.parse_args()
    result = prepare(args.source_zip)
    for key, value in result.items():
        print(f"{key}={value}")


if __name__ == "__main__":
    main()
