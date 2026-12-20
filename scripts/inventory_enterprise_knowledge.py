"""Inventory published Maple knowledge articles from the verified local extract.

Does not mark articles reviewed and does not create a Cortex Search service.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
KB_DIR = ROOT / "data" / "processed" / "enterprise-bench" / "maple_kb"
ARTICLES_JSON = KB_DIR / "articles.json"
REPORT_PATH = ROOT / "data" / "processed" / "enterprise_knowledge_inventory.json"
DOC_PATH = ROOT / "docs" / "enterprise_knowledge_inventory.md"

SENSITIVE_PATTERNS = (
    ("internal_audience_marker", re.compile(r"\binternal\b", re.IGNORECASE)),
    (
        "enterprise_pricing",
        re.compile(r"enterprise pricing|custom pricing|volume-tier", re.IGNORECASE),
    ),
    ("arr_or_mrr", re.compile(r"\bARR\b|\bMRR\b")),
    ("contract_or_msa", re.compile(r"\bMSA\b|\bcontract\b", re.IGNORECASE)),
    ("account_reference", re.compile(r"\bACC-\d+\b")),
    ("ticket_reference", re.compile(r"\bTKT-\d+\b")),
    ("api_secret", re.compile(r"secret key|api key|private key", re.IGNORECASE)),
)
TOPIC_PATTERNS = (
    ("checkout", re.compile(r"checkout|payment form|elements", re.IGNORECASE)),
    ("refunds", re.compile(r"refund", re.IGNORECASE)),
    ("payouts", re.compile(r"payout|settlement", re.IGNORECASE)),
    ("subscriptions", re.compile(r"subscription|billing|proration|invoice", re.IGNORECASE)),
    ("disputes", re.compile(r"dispute|chargeback", re.IGNORECASE)),
    ("webhooks", re.compile(r"webhook", re.IGNORECASE)),
    ("security", re.compile(r"pci|3d secure|fraud|api key", re.IGNORECASE)),
    ("dashboard", re.compile(r"dashboard|portal", re.IGNORECASE)),
)


def topics_for(text: str) -> list[str]:
    return [name for name, pattern in TOPIC_PATTERNS if pattern.search(text)]


def sensitive_for(text: str) -> list[str]:
    return [name for name, pattern in SENSITIVE_PATTERNS if pattern.search(text)]


def category_for(title: str, filename: str) -> str:
    blob = f"{title} {filename}".lower()
    mapping = (
        ("checkout", "checkout"),
        ("refund", "refunds"),
        ("payout", "payouts"),
        ("subscription", "subscriptions"),
        ("billing", "subscriptions"),
        ("invoice", "subscriptions"),
        ("dispute", "disputes"),
        ("chargeback", "disputes"),
        ("webhook", "integrations"),
        ("api", "integrations"),
        ("sdk", "integrations"),
        ("dashboard", "dashboard"),
        ("portal", "dashboard"),
        ("pci", "security"),
        ("fraud", "security"),
        ("3d secure", "security"),
    )
    for needle, category in mapping:
        if needle in blob:
            return category
    return "platform"


def main() -> None:
    articles = json.loads(ARTICLES_JSON.read_text(encoding="utf-8"))
    inventory = []
    public_lengths: list[int] = []
    heading_counts: list[int] = []
    for article in articles:
        path = KB_DIR / article["content_file"]
        text = path.read_text(encoding="utf-8")
        headings = len(re.findall(r"^#{1,3} ", text, flags=re.MULTILINE))
        length = len(text)
        audience = article["audience"]
        status = article["status"]
        public_eligible = (
            audience == "public" and status == "published" and article["article_id"] != "ART-055"
        )
        if public_eligible:
            public_lengths.append(length)
            heading_counts.append(headings)
        inventory.append(
            {
                "article_id": article["article_id"],
                "title": article["title"],
                "product_category": category_for(article["title"], article["content_file"]),
                "source_filename": article["content_file"],
                "audience": audience,
                "publication_status": status,
                "relevant_servicing_topics": topics_for(f"{article['title']}\n{text}"),
                "potential_internal_or_sensitive_information": sensitive_for(text),
                "character_length": length,
                "heading_count": headings,
                "eligibility_for_public_search": public_eligible,
                "reviewed_for_search": False,
            }
        )

    public_rows = [row for row in inventory if row["eligibility_for_public_search"]]
    recommendation = {
        "public_article_count": len(public_rows),
        "excluded_article_ids": ["ART-055"],
        "min_characters": min(public_lengths) if public_lengths else 0,
        "median_characters": int(median(public_lengths)) if public_lengths else 0,
        "max_characters": max(public_lengths) if public_lengths else 0,
        "median_headings": int(median(heading_counts)) if heading_counts else 0,
        "strategy": (
            "Keep one retrieval document per published public article. "
            "Split only articles longer than 4000 characters on markdown headings. "
            "Strip mermaid image blobs and the benchmark canary comment before indexing. "
            "Do not mark REVIEWED_FOR_SEARCH or create the Search service until this inventory is approved."
        ),
    }
    payload = {"ok": True, "recommendation": recommendation, "articles": inventory}
    REPORT_PATH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    lines = [
        "# Maple public knowledge inventory",
        "",
        "Status: inventory prepared from the verified local extract. Articles are not marked reviewed. Cortex Search is not activated.",
        "",
        "ART-055 is internal and excluded from public search. Private customer data is excluded.",
        "",
        "## Chunking recommendation",
        "",
        f"- Public articles reviewed: {recommendation['public_article_count']}",
        f"- Character length min/median/max: {recommendation['min_characters']} / {recommendation['median_characters']} / {recommendation['max_characters']}",
        f"- Median heading count: {recommendation['median_headings']}",
        f"- Strategy: {recommendation['strategy']}",
        "",
        "## Articles",
        "",
        "| Article ID | Title | Product category | Source filename | Audience | Publication status | Servicing topics | Potential internal or sensitive information | Public search eligibility |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for row in inventory:
        topics = ", ".join(row["relevant_servicing_topics"]) or "none detected"
        sensitive = ", ".join(row["potential_internal_or_sensitive_information"]) or "none detected"
        eligible = "eligible after review" if row["eligibility_for_public_search"] else "excluded"
        lines.append(
            "| {article_id} | {title} | {product_category} | {source_filename} | {audience} | "
            "{publication_status} | {topics} | {sensitive} | {eligible} |".format(
                topics=topics,
                sensitive=sensitive,
                eligible=eligible,
                **row,
            )
        )
    lines.extend(
        [
            "",
            "## Search setup",
            "",
            "Prepared SQL is in `sql/enterprise/11_search_setup.sql`. Do not execute the Cortex Search service creation until this inventory is approved.",
            "",
        ]
    )
    DOC_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {REPORT_PATH}")
    print(f"wrote {DOC_PATH}")
    print(
        "public={public} min={min_characters} median={median_characters} max={max_characters}".format(
            public=recommendation["public_article_count"],
            **recommendation,
        )
    )


if __name__ == "__main__":
    main()
