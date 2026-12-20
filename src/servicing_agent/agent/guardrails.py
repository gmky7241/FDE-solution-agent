"""Deterministic servicing rules that run outside the model."""

from __future__ import annotations


def validate_source_ids(claimed: list[str], allowed: list[str]) -> list[str]:
    allowed_set = set(allowed)
    valid = [item for item in claimed if item in allowed_set]
    return list(dict.fromkeys(valid))
