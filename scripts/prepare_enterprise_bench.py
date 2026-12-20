"""Download, checksum, and extract the pinned Enterprise-Bench data archive.

The archive is stored under ignored data/raw. Extracted files stay under ignored
data/processed. This script does not execute benchmark-provided code and does
not call Snowflake.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import urllib.request
import zipfile
from pathlib import Path

from enterprise_maple import (
    ARCHIVE_URL,
    CANARY_GUID,
    EXPECTED_SHA256,
    EXPECTED_SIZE_BYTES,
    PINNED_COMMIT,
    PROCESSED_DIR,
    RAW_ZIP,
)

ROOT = Path(__file__).resolve().parents[1]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download_archive(destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = destination.with_suffix(".zip.partial")
    urllib.request.urlretrieve(ARCHIVE_URL, tmp_path)
    tmp_path.replace(destination)


def verify_archive(path: Path) -> dict[str, object]:
    if not path.is_file():
        raise FileNotFoundError(f"Archive not found: {path}")
    size = path.stat().st_size
    digest = sha256_file(path)
    if size != EXPECTED_SIZE_BYTES:
        raise ValueError(f"Archive size mismatch: {size} != {EXPECTED_SIZE_BYTES}")
    if digest != EXPECTED_SHA256:
        raise ValueError(f"Archive checksum mismatch: {digest}")
    with zipfile.ZipFile(path) as archive:
        bad = archive.testzip()
        if bad is not None:
            raise ValueError(f"Corrupt ZIP member: {bad}")
        names = archive.namelist()
    return {
        "path": str(path),
        "size_bytes": size,
        "sha256": digest,
        "member_count": len(names),
        "pinned_commit": PINNED_COMMIT,
        "source_url": ARCHIVE_URL,
    }


def extract_archive(path: Path, destination: Path) -> dict[str, object]:
    destination.mkdir(parents=True, exist_ok=True)
    resolved_dest = destination.resolve()
    with zipfile.ZipFile(path) as archive:
        for name in archive.namelist():
            target = (destination / name).resolve()
            if not str(target).startswith(str(resolved_dest)):
                raise ValueError(f"Refusing unsafe ZIP path: {name}")
        archive.extractall(destination)
    canary = destination / "CANARY.md"
    canary_text = canary.read_text(encoding="utf-8") if canary.is_file() else ""
    extracted_files = [item for item in destination.rglob("*") if item.is_file()]
    code_files = [
        str(item.relative_to(destination))
        for item in extracted_files
        if item.suffix.lower() in {".py", ".sh", ".js", ".ts", ".ipynb"}
    ]
    return {
        "processed_dir": str(destination),
        "extracted_files": len(extracted_files),
        "extracted_bytes": sum(item.stat().st_size for item in extracted_files),
        "canary_present": CANARY_GUID in canary_text,
        "benchmark_code_files": code_files,
    }


def prepare(*, download_if_missing: bool = True) -> dict[str, object]:
    if not RAW_ZIP.is_file():
        if not download_if_missing:
            raise FileNotFoundError(f"Verified archive not found: {RAW_ZIP}")
        download_archive(RAW_ZIP)
    archive_info = verify_archive(RAW_ZIP)
    extract_info = extract_archive(RAW_ZIP, PROCESSED_DIR)
    if extract_info["benchmark_code_files"]:
        raise ValueError(
            "Archive contains executable files; refusing to continue: "
            f"{extract_info['benchmark_code_files']}"
        )
    if not extract_info["canary_present"]:
        raise ValueError("Extracted CANARY.md is missing the expected canary GUID")
    return {"archive": archive_info, "extract": extract_info}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--no-download",
        action="store_true",
        help="Fail if the verified local archive is missing instead of downloading.",
    )
    args = parser.parse_args()
    result = prepare(download_if_missing=not args.no_download)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
