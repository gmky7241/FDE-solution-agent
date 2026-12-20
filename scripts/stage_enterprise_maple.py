"""Write a local Maple load manifest from the verified extract.

Does not call Snowflake and does not execute benchmark-provided code.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from enterprise_maple import LOAD_SOURCES, PROCESSED_DIR, SKIP_DUPLICATE_SOURCES
from prepare_enterprise_bench import sha256_file
from validate_enterprise_bench import validate

ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = ROOT / "data" / "processed" / "enterprise_maple_load_manifest.json"


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_manifest() -> dict[str, object]:
    report = validate()
    if not report["ok"]:
        raise SystemExit("Local Maple validation failed; staging must not proceed.")

    sources = []
    for spec in LOAD_SOURCES:
        path = PROCESSED_DIR / spec["source"]
        if not path.is_file():
            raise FileNotFoundError(f"Missing source file: {path}")
        sources.append(
            {
                "source": spec["source"],
                "raw_table": spec["raw_table"],
                "expected_rows": spec["expected_rows"],
                "sha256": file_sha256(path),
                "bytes": path.stat().st_size,
            }
        )

    skipped = []
    for relative in SKIP_DUPLICATE_SOURCES:
        path = PROCESSED_DIR / relative
        skipped.append(
            {
                "source": relative,
                "sha256": sha256_file(path),
                "reason": "Byte-identical CRM duplicate; do not load as a second population.",
            }
        )

    knowledge_docs = []
    articles = json.loads(
        (PROCESSED_DIR / "maple_kb" / "articles.json").read_text(encoding="utf-8")
    )
    for article in articles:
        content_path = PROCESSED_DIR / "maple_kb" / article["content_file"]
        knowledge_docs.append(
            {
                "article_id": article["article_id"],
                "audience": article["audience"],
                "status": article["status"],
                "content_file": article["content_file"],
                "sha256": file_sha256(content_path),
                "search_candidate": article["audience"] == "public"
                and article["status"] == "published",
                "reviewed_for_search": False,
            }
        )

    transcripts = json.loads(
        (PROCESSED_DIR / "transcripts" / "transcripts.json").read_text(encoding="utf-8")
    )
    transcript_docs = []
    unreliable = set(report["unreliable_transcript_ids"])
    for record in transcripts:
        content_path = PROCESSED_DIR / "transcripts" / record["content_file"]
        transcript_docs.append(
            {
                "transcript_id": record["transcript_id"],
                "account_id": record["account_id"],
                "content_file": record["content_file"],
                "sha256": file_sha256(content_path),
                "reliable_historical_evidence": record["transcript_id"] not in unreliable,
            }
        )

    support_ops = []
    support_ops_dir = PROCESSED_DIR / "drive" / "support-ops"
    for path in sorted(support_ops_dir.rglob("*")):
        if path.is_file():
            support_ops.append(
                {
                    "source_path": str(path.relative_to(PROCESSED_DIR)),
                    "sha256": file_sha256(path),
                    "public_search_eligible": False,
                }
            )

    manifest = {
        "ok": True,
        "database": "ENTERPRISE_SERVICING_DB",
        "sources": sources,
        "skipped_duplicates": skipped,
        "knowledge_documents": knowledge_docs,
        "call_transcripts": transcript_docs,
        "drive_support_ops": support_ops,
        "quality_flags": report["quality_flags"],
        "search_ready": False,
        "snowflake_executed": False,
    }
    return manifest


def main() -> None:
    manifest = build_manifest()
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"manifest={MANIFEST_PATH}")
    sources = manifest["sources"]
    if not isinstance(sources, list):
        raise TypeError("manifest sources must be a list")
    print(f"sources={len(sources)}")
    print("snowflake_executed=False")


if __name__ == "__main__":
    main()
