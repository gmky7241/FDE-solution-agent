"""Fail closed unless local Maple validation and integrity tests succeed.

A later reviewed load must run this command first. This script does not call
Snowflake.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from validate_enterprise_bench import REPORT_PATH, validate

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    report = validate()
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"report={REPORT_PATH}")
    print(f"ok={report['ok']}")
    if not report["ok"]:
        raise SystemExit("Enterprise-Bench validation failed; ingestion must not proceed.")

    env = os.environ.copy()
    env["REQUIRE_ENTERPRISE_DATA"] = "1"
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "tests/data/test_enterprise_bench_integrity.py", "-q"],
        cwd=ROOT,
        env=env,
        check=False,
    )
    if result.returncode != 0:
        raise SystemExit(
            "Enterprise-Bench integrity tests failed or were skipped; ingestion must not proceed."
        )
    print("preflight=ok")


if __name__ == "__main__":
    main()
